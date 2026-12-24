"""Atomic, INR-only simulated inventory ledger with immutable journal.

No supplier/sales execution. Money stored as integer paise; cash is journal-derived.
"""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from threading import Lock
from uuid import uuid4

IST = timezone(timedelta(hours=5, minutes=30))
MAX_PAISE = 100_000_000_000  # INR 100 crore per opening budget/transaction
MAX_UNITS = 100_000
CITIES = ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Kolkata", "Pune",
          "Goa", "Jaipur", "Ahmedabad", "Kochi", "Lucknow", "Chandigarh", "Indore",
          "Bhubaneswar")
MONEY = re.compile(r"^(?:0|[1-9][0-9]{0,9})(?:\.[0-9]{1,2})?$")
REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
SCHEMA = """
CREATE TABLE IF NOT EXISTS lots (
  id TEXT PRIMARY KEY, reference TEXT NOT NULL UNIQUE COLLATE NOCASE,
  product_type TEXT NOT NULL CHECK(product_type IN ('hotel','flight')),
  city TEXT NOT NULL, origin TEXT, supplier TEXT NOT NULL, product TEXT NOT NULL,
  service_date TEXT NOT NULL, units INTEGER NOT NULL CHECK(units>0),
  sold INTEGER NOT NULL DEFAULT 0 CHECK(sold>=0),
  expired INTEGER NOT NULL DEFAULT 0 CHECK(expired>=0),
  unit_cost INTEGER NOT NULL CHECK(unit_cost>0), ask INTEGER NOT NULL CHECK(ask>0),
  created_at TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1 CHECK(version>=1),
  CHECK(sold+expired<=units)
);
CREATE TABLE IF NOT EXISTS journal (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  request_id TEXT NOT NULL UNIQUE, fingerprint TEXT NOT NULL,
  at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  lot_id TEXT REFERENCES lots(id), detail TEXT NOT NULL,
  cash_delta INTEGER NOT NULL, realized_delta INTEGER NOT NULL,
  receipt TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS journal_no_update BEFORE UPDATE ON journal
BEGIN SELECT RAISE(ABORT,'immutable journal'); END;
CREATE TRIGGER IF NOT EXISTS journal_no_delete BEFORE DELETE ON journal
BEGIN SELECT RAISE(ABORT,'immutable journal'); END;
CREATE TABLE IF NOT EXISTS buying_plans (
  id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, request_hash TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS buying_approvals (
  plan_id TEXT PRIMARY KEY REFERENCES buying_plans(id), request_id TEXT UNIQUE NOT NULL, receipt TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS buying_plans_no_update BEFORE UPDATE ON buying_plans
BEGIN SELECT RAISE(ABORT,'immutable plan'); END;
CREATE TRIGGER IF NOT EXISTS buying_plans_no_delete BEFORE DELETE ON buying_plans
BEGIN SELECT RAISE(ABORT,'immutable plan'); END;
CREATE TRIGGER IF NOT EXISTS buying_approvals_no_update BEFORE UPDATE ON buying_approvals
BEGIN SELECT RAISE(ABORT,'immutable approval'); END;
CREATE TRIGGER IF NOT EXISTS buying_approvals_no_delete BEFORE DELETE ON buying_approvals
BEGIN SELECT RAISE(ABORT,'immutable approval'); END;
CREATE INDEX IF NOT EXISTS journal_lot ON journal(lot_id);
CREATE INDEX IF NOT EXISTS lots_service ON lots(service_date);
"""


class LedgerError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message
        super().__init__(message)


def money(value, *, zero=False):
    if not isinstance(value, str) or not MONEY.fullmatch(value):
        raise LedgerError(422, "Enter an INR amount with at most two decimal places.")
    whole, _, fractional = value.partition(".")
    amount = int(whole)*100 + int((fractional+"00")[:2])
    if not (0 if zero else 1) <= amount <= MAX_PAISE:
        raise LedgerError(422, "INR amount is outside the permitted range.")
    return amount


def as_rupees(paise):
    sign = "-" if paise < 0 else ""
    paise = abs(paise)
    return f"{sign}{paise//100}.{paise%100:02d}"


def positive_units(value):
    if type(value) is not int or not 1 <= value <= MAX_UNITS:
        raise LedgerError(422, "Quantity must be a positive whole number within limit.")
    return value


def clean_text(value, label, max_length=120):
    if not isinstance(value, str):
        raise LedgerError(422, f"{label} is required.")
    value = value.strip()
    if not value or len(value)>max_length or any(ord(ch)<32 for ch in value):
        raise LedgerError(422, f"Invalid {label}.")
    return value


def stamp(now):
    return now.astimezone(timezone.utc).isoformat(timespec="seconds")


def canonical(payload):
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",",":"))


class Ledger:
    def __init__(self, path: Path, clock=None):
        self.path = Path(path)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = Lock()
        self._initialized = False

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=8, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=8000")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _ensure_schema(self):
        with self._lock:
            if self._initialized:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            db = self._connect()
            try:
                db.execute("PRAGMA journal_mode=WAL")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version not in (0, 1):
                    raise LedgerError(409, "Unsupported ledger schema version.")
                db.executescript("BEGIN IMMEDIATE;\n"+SCHEMA+"\nPRAGMA user_version=1;\nCOMMIT;")
            finally:
                db.close()
            self._initialized = True

    @contextmanager
    def transaction(self, write=False):
        self._ensure_schema()
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _today(self):
        return self.clock().astimezone(IST).date()

    @staticmethod
    def _cash(db):
        row = db.execute("""SELECT COALESCE(SUM(cash_delta),0) AS cash,
            COALESCE(SUM(realized_delta),0) AS realized,
            COALESCE(SUM(CASE WHEN action='initialize' THEN cash_delta ELSE 0 END),0) AS opening,
            COALESCE(SUM(CASE WHEN action='settle_sale' THEN cash_delta ELSE 0 END),0) AS receipts
            FROM journal""").fetchone()
        return dict(row)

    @staticmethod
    def _lots(db):
        return [dict(row) for row in db.execute("SELECT * FROM lots ORDER BY service_date, id")]

    @staticmethod
    def _reconcile(db):
        cash = Ledger._cash(db)
        outstanding = db.execute("""SELECT COALESCE(SUM((units-sold-expired)*unit_cost),0)
                                    FROM lots""").fetchone()[0]
        if cash["cash"] < 0 or cash["cash"]+outstanding != cash["opening"]+cash["realized"]:
            raise LedgerError(409, "Ledger reconciliation failed; no mutation was accepted.")
        return cash, outstanding

    def _lot(self, db, lot_id, version):
        row = db.execute("SELECT * FROM lots WHERE id=?", (lot_id,)).fetchone()
        if row is None:
            raise LedgerError(404, "Inventory lot not found.")
        if type(version) is not int or version != row["version"]:
            raise LedgerError(409, "Inventory changed. Refresh and review before retrying.")
        return row

    def execute(self, action, payload, actor, request_id):
        if actor not in ("planner","local"):
            raise LedgerError(403, "Planner role required.")
        if not isinstance(request_id,str) or not REQUEST_ID.fullmatch(request_id):
            raise LedgerError(422, "A valid request ID is required.")
        fingerprint = sha256(canonical({"action":action,"actor":actor,"payload":payload}).encode()).hexdigest()
        with self.transaction(write=True) as db:
            previous = db.execute("SELECT fingerprint,receipt FROM journal WHERE request_id=?",
                                  (request_id,)).fetchone()
            if previous:
                if previous["fingerprint"] != fingerprint:
                    raise LedgerError(409, "Request ID was already used for a different operation.")
                return json.loads(previous["receipt"]) | {"replayed":True}
            if db.execute("SELECT COUNT(*) FROM journal").fetchone()[0] >= 20_000:
                raise LedgerError(409, "Local pilot journal limit reached; archive/migrate before further operations.")
            cash, _ = self._reconcile(db)
            now = stamp(self.clock())
            today = self._today()
            lot_id, delta, realized, detail = None, 0, 0, {}
            if action == "initialize":
                if cash["opening"] != 0:
                    raise LedgerError(409, "Opening budget is already set.")
                delta = money(payload["budget"])
                detail = {"opening_budget_paise":delta}
            elif cash["opening"] == 0:
                raise LedgerError(409, "Set the opening budget first.")
            elif action == "purchase":
                # Manual simulation only; never represent as a verified optimized plan.
                product_type = payload["product_type"]
                city, origin = payload["city"], payload.get("origin") or None
                if city not in CITIES or product_type not in ("hotel","flight"):
                    raise LedgerError(422, "Unknown market or inventory type.")
                if (product_type=="flight" and (origin not in CITIES or origin==city)) or (product_type=="hotel" and origin):
                    raise LedgerError(422, "A flight needs distinct origin and destination; hotels have no origin.")
                try:
                    service_date = date.fromisoformat(payload["service_date"])
                except (TypeError, ValueError):
                    raise LedgerError(422, "Invalid travel date.") from None
                if not today <= service_date <= today+timedelta(days=730):
                    raise LedgerError(422, "Travel date must be today or within the next two years.")
                reference = clean_text(payload["reference"],"purchase reference",80)
                supplier = clean_text(payload["supplier"],"supplier")
                product = clean_text(payload["product"],"inventory description",180)
                units = positive_units(payload["units"])
                cost, ask = money(payload["unit_cost"]), money(payload["ask"])
                total = units*cost
                if total > cash["cash"] or total > MAX_PAISE:
                    raise LedgerError(409, "Purchase exceeds available cash or transaction limit.")
                if db.execute("SELECT 1 FROM lots WHERE reference=? COLLATE NOCASE",(reference,)).fetchone():
                    raise LedgerError(409, "Purchase reference is already recorded.")
                lot_id = uuid4().hex
                db.execute("""INSERT INTO lots(id,reference,product_type,city,origin,supplier,product,
                    service_date,units,unit_cost,ask,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (lot_id,reference,product_type,city,origin,supplier,product,service_date.isoformat(),
                     units,cost,ask,now))
                delta = -total
                detail = {"reference":reference,"product_type":product_type,"city":city,"origin":origin,
                          "supplier":supplier,"product":product,"service_date":service_date.isoformat(),
                          "units":units,"unit_cost_paise":cost,"ask_paise":ask,
                          "provenance":"manual_simulated_purchase"}
            elif action in ("price_adjustment","settle_sale","expire"):
                lot_id = payload["lot_id"]
                lot = self._lot(db,lot_id,payload["version"])
                remaining = lot["units"]-lot["sold"]-lot["expired"]
                if remaining == 0:
                    raise LedgerError(409, "This lot has no unsold inventory.")
                service_date = date.fromisoformat(lot["service_date"])
                reason = clean_text(payload["reason"], "reason",180)
                detail = {"reference":lot["reference"],"product":lot["product"],"reason":reason,
                          "previous_version":lot["version"]}
                if action == "price_adjustment":
                    if service_date < today:
                        raise LedgerError(409, "Travel date has passed; price adjustments are closed.")
                    ask = money(payload["ask"])
                    if ask == lot["ask"]:
                        raise LedgerError(409, "New price is unchanged.")
                    db.execute("UPDATE lots SET ask=?,version=version+1 WHERE id=?",(ask,lot_id))
                    detail |= {"old_ask_paise":lot["ask"],"new_ask_paise":ask}
                elif action == "settle_sale":
                    # Recording settled proceeds does not sell inventory; sale evidence is manual.
                    quantity = positive_units(payload["units"])
                    if quantity > remaining:
                        raise LedgerError(409, "Settlement exceeds unsold units.")
                    revenue = money(payload["unit_revenue"],zero=True)*quantity
                    fees = money(payload["fees"],zero=True)
                    if revenue > MAX_PAISE or fees > revenue:
                        raise LedgerError(422, "Settlement amount or fees are invalid.")
                    delta = revenue-fees
                    realized = delta-quantity*lot["unit_cost"]
                    db.execute("UPDATE lots SET sold=sold+?,version=version+1 WHERE id=?",(quantity,lot_id))
                    detail |= {"units":quantity,"gross_revenue_paise":revenue,"fees_paise":fees,
                               "net_receipt_paise":delta,"cost_basis_paise":quantity*lot["unit_cost"]}
                else:
                    if service_date >= today:
                        raise LedgerError(409, "Unsold inventory can expire only after the travel date.")
                    realized = -remaining*lot["unit_cost"]
                    db.execute("UPDATE lots SET expired=expired+?,version=version+1 WHERE id=?",
                               (remaining,lot_id))
                    detail |= {"units":remaining,"cost_basis_paise":-realized}
            else:
                raise LedgerError(422, "Unknown ledger operation.")

            if cash["cash"]+delta > MAX_PAISE:
                raise LedgerError(409, "Cash balance would exceed ledger limit.")
            receipt = {"action":action,"lot_id":lot_id,"request_id":request_id,
                       "currency":"INR","cash_delta_paise":delta,"realized_delta_paise":realized,
                       "available_cash_paise":cash["cash"]+delta,"execution_authorized":False}
            db.execute("""INSERT INTO journal(request_id,fingerprint,at,actor,action,lot_id,detail,
                       cash_delta,realized_delta,receipt) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                       (request_id,fingerprint,now,actor,action,lot_id,canonical(detail),
                        delta,realized,canonical(receipt)))
            self._reconcile(db)
            return receipt | {"replayed":False}

    def verify_journal(self, snapshot=None):
        """Replay the append-only journal; optionally use an existing transaction snapshot."""
        with (self.transaction() if snapshot is None else nullcontext(snapshot)) as db:
            totals, outstanding = self._reconcile(db)
            reconstructed = {}
            cash = realized = 0
            opening = 0
            count = 0
            for row in db.execute("SELECT * FROM journal ORDER BY seq"):
                count += 1
                detail = json.loads(row["detail"])
                expected_cash = expected_realized = 0
                act, lot_id = row["action"], row["lot_id"]
                if act == "initialize":
                    if opening or lot_id is not None:
                        raise LedgerError(409,"Invalid opening-budget history.")
                    opening = expected_cash = detail["opening_budget_paise"]
                elif act == "purchase":
                    if lot_id in reconstructed or not opening:
                        raise LedgerError(409,"Invalid purchase history.")
                    reconstructed[lot_id] = {"units":detail["units"],"sold":0,"expired":0,
                        "unit_cost":detail["unit_cost_paise"],"ask":detail["ask_paise"],"version":1,
                        **{k:detail[k] for k in ("reference","product_type","city","origin","supplier","product","service_date")},
                        "created_at":row["at"]}
                    expected_cash = -detail["units"]*detail["unit_cost_paise"]
                elif act in ("price_adjustment","settle_sale","expire"):
                    lot = reconstructed.get(lot_id)
                    if lot is None or lot["version"]!=detail["previous_version"]:
                        raise LedgerError(409,"Invalid lot version history.")
                    if act == "price_adjustment":
                        if lot["ask"]!=detail["old_ask_paise"]:
                            raise LedgerError(409,"Invalid asking-price history.")
                        lot["ask"]=detail["new_ask_paise"]
                    elif act=="settle_sale":
                        lot["sold"]+=detail["units"]
                        expected_cash = detail["gross_revenue_paise"]-detail["fees_paise"]
                        expected_realized = expected_cash-detail["units"]*lot["unit_cost"]
                        if detail["net_receipt_paise"]!=expected_cash or detail["cost_basis_paise"]!=detail["units"]*lot["unit_cost"]:
                            raise LedgerError(409,"Invalid sale settlement history.")
                    else:
                        if detail["units"]!=lot["units"]-lot["sold"]-lot["expired"]:
                            raise LedgerError(409,"Invalid expiry history.")
                        lot["expired"]+=detail["units"]
                        expected_realized = -detail["units"]*lot["unit_cost"]
                    if lot["sold"]+lot["expired"]>lot["units"]:
                        raise LedgerError(409,"Invalid unit history.")
                    lot["version"]+=1
                else:
                    raise LedgerError(409,"Unknown journal action.")
                if expected_cash!=row["cash_delta"] or expected_realized!=row["realized_delta"]:
                    raise LedgerError(409,"Journal amount mismatch.")
                cash+=expected_cash
                realized+=expected_realized
                if cash<0:
                    raise LedgerError(409,"Historical cash overspend detected.")
            current={r["id"]:{k:v for k,v in r.items() if k!="id"} for r in self._lots(db)}
            if (reconstructed!=current or cash!=totals["cash"] or realized!=totals["realized"]
                    or opening!=totals["opening"]):
                raise LedgerError(409,"Journal replay does not match inventory.")
            approved_lots=set()
            for approval in db.execute("SELECT * FROM buying_approvals"):
                try:
                    plan=json.loads(db.execute("SELECT payload FROM buying_plans WHERE id=?",
                        (approval["plan_id"],)).fetchone()[0])
                    expected_hash=plan.pop("plan_hash")
                    receipt=json.loads(approval["receipt"])
                    if (sha256(canonical(plan).encode()).hexdigest()!=expected_hash or
                            receipt["plan_hash"]!=expected_hash or receipt["plan_id"]!=approval["plan_id"] or
                            plan["plan_id"]!=approval["plan_id"] or len(receipt["lot_ids"])!=len(plan["positions"])):
                        raise ValueError()
                    if "portfolio_risk" in plan and receipt.get("portfolio_risk_hash")!=sha256(canonical(plan["portfolio_risk"]).encode()).hexdigest():raise ValueError()
                    sum_cost=0
                    for lot_id,position in zip(receipt["lot_ids"],plan["positions"],strict=True):
                        if lot_id in approved_lots:raise ValueError()
                        entry=db.execute("SELECT detail,cash_delta FROM journal WHERE lot_id=? AND action='purchase'",(lot_id,)).fetchone()
                        detail=json.loads(entry["detail"])
                        if detail["plan_id"]!=approval["plan_id"] or detail["plan_hash"]!=expected_hash or detail["provenance"]!="optimized_simulated_purchase":raise ValueError()
                        if any(detail[k]!=position[k] for k in ("product_type","city","origin","supplier","product","service_date","units","unit_cost_paise","ask_paise")):raise ValueError()
                        if position.get("supplier_quote") and (detail.get("supplier_quote")!=position["supplier_quote"] or detail.get("purchase_strategy_version")!=position["purchase_strategy"]["version"]):raise ValueError()
                        sum_cost-=entry["cash_delta"];approved_lots.add(lot_id)
                    if sum_cost!=receipt["capital_paise"] or sum_cost!=plan["metrics"]["capital_paise"]:raise ValueError()
                except (KeyError,TypeError,ValueError,IndexError):
                    raise LedgerError(409,"Optimized purchase approval linkage failed.") from None
            journal_planned={r["lot_id"] for r in db.execute("SELECT lot_id,detail FROM journal WHERE action='purchase'")
                             if json.loads(r["detail"]).get("provenance")=="optimized_simulated_purchase"}
            if journal_planned!=approved_lots:raise LedgerError(409,"Optimized purchase approval linkage failed.")
            return {"status":"verified","journal_entries":count,"lots":len(current),"cash_paise":cash,
                    "outstanding_cost_paise":outstanding,"realized_net_paise":realized,
                    "currency":"INR","execution_authorized":False}

    def summary(self):
        with self.transaction() as db:
            totals, outstanding = self._reconcile(db)
            today = self._today()
            lots = self._lots(db)
            by_type = {}
            for p in ("hotel","flight"):
                rows = [r for r in lots if r["product_type"]==p]
                by_type[p] = {"purchased_units":sum(r["units"] for r in rows),
                              "unsold_units":sum(r["units"]-r["sold"]-r["expired"] for r in rows),
                              "settled_units":sum(r["sold"] for r in rows),
                              "expired_units":sum(r["expired"] for r in rows),
                              "outstanding_paise":sum((r["units"]-r["sold"]-r["expired"])*r["unit_cost"] for r in rows)}
            return {"currency":"INR","mode":"simulation","initialized":totals["opening"]>0,
                    "as_of_ist":today.isoformat(),"opening_budget_paise":totals["opening"],
                    "available_cash_paise":totals["cash"],"invested_total_paise":sum(r["units"]*r["unit_cost"] for r in lots),
                    "outstanding_cost_paise":outstanding,"settled_receipts_paise":totals["receipts"],
                    "realized_net_paise":totals["realized"],"by_type":by_type,
                    "active_lots":sum(r["units"]>r["sold"]+r["expired"] for r in lots),
                    "expiry_review_lots":sum(r["units"]>r["sold"]+r["expired"] and
                        date.fromisoformat(r["service_date"])<=today+timedelta(days=7) for r in lots),
                    "reconciled":True,"execution_authorized":False}

    def inventory(self, limit=100, offset=0, status="all", product_type="all"):
        with self.transaction() as db:
            self._reconcile(db)
            today = self._today()
            where, args = [], []
            if status == "active":
                where.append("units>sold+expired")
            elif status == "closed":
                where.append("units=sold+expired")
            if product_type != "all":
                where.append("product_type=?")
                args.append(product_type)
            clause = (" WHERE "+" AND ".join(where)) if where else ""
            total = db.execute("SELECT COUNT(*) FROM lots"+clause,args).fetchone()[0]
            records=[]
            for row in db.execute("SELECT * FROM lots"+clause+" ORDER BY service_date,id LIMIT ? OFFSET ?",
                                  [*args,limit,offset]):
                r=dict(row); remaining=r["units"]-r["sold"]-r["expired"]
                r |= {"remaining":remaining,"outstanding_paise":remaining*r["unit_cost"],
                      "state":("closed" if not remaining else "expiry_review" if r["service_date"]<today.isoformat() else "active")}
                r["unit_cost_paise"]=r.pop("unit_cost")
                r["ask_paise"]=r.pop("ask")
                records.append(r)
            return {"total":total,"offset":offset,"limit":limit,"records":records}

    def audit(self, limit=50, offset=0, action="all"):
        with self.transaction() as db:
            self._reconcile(db)
            clause,args = ("",[]) if action=="all" else (" WHERE action=?",[action])
            total=db.execute("SELECT COUNT(*) FROM journal"+clause,args).fetchone()[0]
            rows=[]
            for row in db.execute("SELECT seq,at,actor,action,lot_id,detail,cash_delta,realized_delta FROM journal"+
                                  clause+" ORDER BY seq DESC LIMIT ? OFFSET ?",[*args,limit,offset]):
                r=dict(row); r["detail"]=json.loads(r["detail"])
                rows.append(r)
            return {"total":total,"offset":offset,"limit":limit,"records":rows}
