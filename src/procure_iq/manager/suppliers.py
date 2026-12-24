"""Read-only, explicitly mock supplier quote interface.

A real supplier adapter needs authorized contract credentials, normalization and
independent acceptance tests. This demo has no reservation/purchase method.
"""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from typing import Protocol
from .ledger import canonical, stamp, MAX_PAISE

VERSION = "mock-supplier-v1"
VALID_MINUTES = 30


@dataclass(frozen=True)
class Quote:
    provider: str
    version: str
    quote_id: str
    product_key: str
    supplier: str
    service_date: str
    currency: str
    unit_cost_paise: int
    available_units: int
    minimum_units: int
    lot_step: int
    issued_at: str
    expires_at: str
    provenance: str


class SupplierAdapter(Protocol):
    """Read-only normalized quote. None means no quote; never execute a booking."""
    version: str
    def quote(self, offer: dict, as_of: datetime) -> Quote | None: ...


def _hash(value):
    return sha256(canonical(value).encode()).hexdigest()


class MockSupplier:
    version = VERSION

    def quote(self, offer, as_of):
        utc=as_of.astimezone(timezone.utc)
        issued=utc.replace(minute=utc.minute//VALID_MINUTES*VALID_MINUTES,second=0,microsecond=0)
        # Stable per product and quote window, independent of request budget.
        token=_hash([VERSION,offer["key"],stamp(issued)])
        seed=int(token[:12],16)
        price_pct=97+seed%7
        units=5*(1+(seed//7)%6)
        minimum=5 if (seed//42)%4 else 10
        fields=dict(provider="mock",version=VERSION,product_key=offer["key"],
            supplier=offer["supplier"],service_date=offer["service_date"],currency="INR",
            unit_cost_paise=(offer["unit_cost_paise"]*price_pct+99)//100,
            available_units=units,minimum_units=minimum,lot_step=5,
            issued_at=stamp(issued),expires_at=stamp(issued+timedelta(minutes=VALID_MINUTES)),
            provenance="simulated_quote_not_supplier_inventory")
        return Quote(quote_id=_hash(fields),**fields)


def verified_quote(adapter, offer, as_of):
    """Guard the simulation against malformed, wrong-scope and expired quotes."""
    quote=adapter.quote(offer,as_of)
    if quote is None:return None
    if not isinstance(quote,Quote):raise ValueError("Invalid quote contract")
    q=asdict(quote)
    if (adapter.version!=VERSION or quote.provider!="mock" or quote.version!=VERSION or
        quote.provenance!="simulated_quote_not_supplier_inventory" or
        (quote.product_key,quote.supplier,quote.service_date,quote.currency)!=
        (offer["key"],offer["supplier"],offer["service_date"],"INR")):
        raise ValueError("Invalid quote scope or provenance")
    if (any(type(v) is not int for v in (quote.unit_cost_paise,quote.available_units,quote.minimum_units,quote.lot_step))
        or not 0<quote.unit_cost_paise<=MAX_PAISE or not 0<=quote.available_units<=100_000
        or not 0<quote.minimum_units<=100_000 or not 0<quote.lot_step<=100_000):
        raise ValueError("Invalid quote amounts")
    issued,expires=(datetime.fromisoformat(q[k]) for k in ("issued_at","expires_at"))
    if (issued.tzinfo is None or expires.tzinfo is None or as_of.tzinfo is None
        or not issued<=as_of<expires or not timedelta(0)<expires-issued<=timedelta(minutes=VALID_MINUTES)):
        raise ValueError("Quote expired or invalid")
    if quote.quote_id!=_hash({k:v for k,v in q.items() if k!="quote_id"}):
        raise ValueError("Quote checksum mismatch")
    return q


def feasible(q,units):
    return (q["minimum_units"]<=units<=q["available_units"] and
            (units-q["minimum_units"])%q["lot_step"]==0)


def active(q,now):
    return datetime.fromisoformat(q["issued_at"])<=now<datetime.fromisoformat(q["expires_at"])
