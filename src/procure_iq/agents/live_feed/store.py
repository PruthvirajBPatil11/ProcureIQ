"""Append-only local SQLite batches, atomic persistence and read-side reconciliation."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

from procure_iq.agents.live_feed.contracts import BatchStatus, IST, LiveView, Signal, StoredSignal

DB_RELATIVE = Path("data/processed/events/live_feed.sqlite3")
PROVIDERS = ("weather","predicthq")
SCHEMA = """
CREATE TABLE IF NOT EXISTS batches (
  id INTEGER PRIMARY KEY, provider TEXT NOT NULL, city TEXT NOT NULL,
  fetched_at TEXT NOT NULL, status TEXT NOT NULL, weather_mode TEXT,
  error TEXT, rejected INTEGER NOT NULL, count INTEGER NOT NULL, digest TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS batch_scope ON batches(provider,city,id);
CREATE TABLE IF NOT EXISTS records (
  batch_id INTEGER NOT NULL REFERENCES batches(id),
  source_id TEXT NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL,
  first_seen TEXT NOT NULL, PRIMARY KEY(batch_id,source_id)
);
CREATE INDEX IF NOT EXISTS record_source ON records(source_id,batch_id);
PRAGMA user_version=1;
"""


def utc_text(t):
    if t.utcoffset()!=timedelta(0):
        raise ValueError("retrieval timestamp must be UTC")
    return t.isoformat(timespec="microseconds")


def compact(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)


def digest(value):
    return hashlib.sha256(compact(value).encode("utf-8")).hexdigest()


def open_db(path, read_only=False):
    if read_only:
        conn=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)
    else:
        path.parent.mkdir(parents=True,exist_ok=True)
        conn=sqlite3.connect(path,timeout=5)
    conn.row_factory=sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        v=conn.execute("PRAGMA user_version").fetchone()[0]
        if not read_only and v==0:
            conn.executescript(SCHEMA)
        elif v!=1:
            raise ValueError("unsupported live feed schema version")
    except BaseException:
        conn.close()
        raise
    return conn


def append_batch(path,provider,city,at,status,records=(),*,error=None,rejected=0,weather_mode=None):
    stamp=utc_text(at)
    if status not in ("ok","partial","failed","skipped") or provider not in PROVIDERS:
        raise ValueError("invalid batch status or provider")
    if status in ("failed","skipped") and records:
        raise ValueError("failed batch cannot publish records")
    if provider=="weather" and weather_mode not in (None,"demo","commercial"):
        raise ValueError("invalid weather mode")
    if len({r.source_id for r in records})!=len(records) or any(
            r.city!=city or r.provider!=provider for r in records):
        raise ValueError("batch record scope or duplicate mismatch")
    # Serialize each successful snapshot and audit metadata together in one transaction.
    with closing(open_db(path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        payloads=[]
        for r in sorted(records,key=lambda r:r.source_id):
            prior=conn.execute("""SELECT MIN(b.fetched_at) FROM records r JOIN batches b ON b.id=r.batch_id
                                   WHERE b.provider=? AND b.city=? AND r.source_id=?""",
                               (provider,city,r.source_id)).fetchone()[0]
            first=min(prior,stamp) if prior else stamp
            body=r.model_dump(mode="json")
            payloads.append((r.source_id,compact(body),digest(body),first))
        meta=dict(provider=provider,city=city,fetched_at=stamp,status=status,weather_mode=weather_mode,
                  error=error,rejected=rejected,count=len(records))
        checksum=digest({"batch":meta,"records":[[r[0],r[2],r[3]] for r in payloads]})
        cursor=conn.execute("""INSERT INTO batches(provider,city,fetched_at,status,weather_mode,error,rejected,count,digest)
                               VALUES(?,?,?,?,?,?,?,?,?)""",
                            (provider,city,stamp,status,weather_mode,error,rejected,len(records),checksum))
        conn.executemany("INSERT INTO records(batch_id,source_id,payload,digest,first_seen) VALUES(?,?,?,?,?)",
                         [(cursor.lastrowid,*r) for r in payloads])
    return meta | {"batch_id":cursor.lastrowid}


def read_batch(conn,batch):
    rows=conn.execute("SELECT * FROM records WHERE batch_id=? ORDER BY source_id",(batch["id"],)).fetchall()
    meta={k:batch[k] for k in ("provider","city","fetched_at","status","weather_mode","error","rejected","count")}
    if len(rows)!=batch["count"] or digest({"batch":meta,"records":[
        [r["source_id"],r["digest"],r["first_seen"]] for r in rows]})!=batch["digest"]:
        raise ValueError("live feed batch digest mismatch")
    records=[]
    at=datetime.fromisoformat(batch["fetched_at"])
    utc_text(at)
    for row in rows:
        raw=json.loads(row["payload"])
        r=Signal.model_validate(raw)
        first=datetime.fromisoformat(row["first_seen"])
        if (digest(raw)!=row["digest"] or r.source_id!=row["source_id"]
                or r.provider!=batch["provider"] or r.city!=batch["city"]
                or utc_text(first)>utc_text(at)):
            raise ValueError("live feed row digest or lineage mismatch")
        records.append((r,first))
    return records


def latest(path,settings,now=None,city="",provider="all",offset=0,limit=50,*,internal=False):
    now=now or datetime.now(timezone.utc)
    utc_text(now)
    if city and city not in settings.cities:
        raise ValueError("unknown live feed city")
    if provider not in ("all",*PROVIDERS) or not 1<=limit<=(10000 if internal else 100) or not 0<=offset<=10000:
        raise ValueError("invalid feed pagination or provider")
    scopes=[(p,c) for c in settings.cities if not city or c==city
            for p in PROVIDERS if provider=="all" or p==provider]
    output=[]
    statuses=[]
    db_exists=path.is_file()
    if not db_exists:
        statuses=[BatchStatus(provider=p,city=c) for p,c in scopes]
    else:
        with closing(open_db(path,read_only=True)) as conn:
            conn.execute("BEGIN")  # one consistent reader snapshot during concurrent ingest
            for p,c in scopes:
                last=conn.execute("SELECT * FROM batches WHERE provider=? AND city=? ORDER BY id DESC LIMIT 1",(p,c)).fetchone()
                batch=conn.execute("""SELECT * FROM batches WHERE provider=? AND city=? AND status IN ('ok','partial')
                                      ORDER BY id DESC LIMIT 1""",(p,c)).fetchone()
                if last is not None:
                    read_batch(conn,last)
                if batch is None:
                    statuses.append(BatchStatus(provider=p,city=c,
                        last_attempt_at=last["fetched_at"] if last else None,
                        last_attempt_status=last["status"] if last else "never",
                        last_error=last["error"] if last else None))
                    continue
                at=datetime.fromisoformat(batch["fetched_at"])
                threshold=settings.weather_stale_hours if p=="weather" else settings.event_stale_hours
                stale=(at>now or now-at>timedelta(hours=threshold) or last["id"]!=batch["id"])
                records=read_batch(conn,batch)
                statuses.append(BatchStatus(provider=p,city=c,last_attempt_at=last["fetched_at"],
                    last_attempt_status=last["status"],last_error=last["error"],
                    snapshot_at=at,snapshot_status=batch["status"],snapshot_records=batch["count"],
                    stale=stale,rejected_records=batch["rejected"],weather_mode=batch["weather_mode"]))
                for record,first in records:
                    # A latest poll is not a historical backfill. Expired records are
                    # retained in SQLite but omitted from this current upcoming view.
                    if record.ends>=now.astimezone(IST).date():
                        output.append(StoredSignal(**record.model_dump(),retrieved_at=at,
                            first_seen_at=first,stale=stale,batch_status=batch["status"]))
    output.sort(key=lambda r:(r.stale,r.priority=="monitor",r.starts,r.city,r.provider,r.source_id))
    state=("not_initialized" if not db_exists else
           "available" if any(s.snapshot_at is not None for s in statuses) else "no_successful_snapshot")
    return LiveView(status=state,generated_at=now,providers=statuses,cities=list(settings.cities),
                    total=len(output),offset=offset,limit=limit,records=output[offset:offset+limit])


def verify_history(path: Path):
    """Audit all batches, hashes, row counts and earliest locally recorded first-seen times."""
    if not path.is_file():
        raise FileNotFoundError("live feed database not created")
    seen={}
    records=batches=0
    statuses={}
    with closing(open_db(path,read_only=True)) as conn:
        conn.execute("BEGIN")
        if conn.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or conn.execute(
                "PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("SQLite integrity or foreign-key check failed")
        for batch in conn.execute("SELECT * FROM batches ORDER BY id"):
            rows=read_batch(conn,batch)
            at=datetime.fromisoformat(batch["fetched_at"])
            if batch["status"] not in ("ok","partial","failed","skipped") or (
                    batch["status"] in ("failed","skipped") and rows):
                raise ValueError("invalid saved batch status")
            for signal,first in rows:
                key=(signal.provider,signal.city,signal.source_id)
                expected=min(seen.get(key,at),at)
                if first!=expected:
                    raise ValueError("live feed first-seen history mismatch")
                seen[key]=expected
            batches+=1
            records+=len(rows)
            statuses[batch["status"]]=statuses.get(batch["status"],0)+1
    return {"status":"verified","batches":batches,"stored_observations":records,
            "distinct_scoped_source_ids":len(seen),"batch_status_counts":statuses,
            "execution_authorized":False,"forecasts_modified":False}
