"""Read-only H6 shipped reference, kept separate from manager live accounting."""
from hashlib import sha256
import json
from pathlib import Path

from .ledger import LedgerError

HORIZONS=("yearly","quarterly","monthly","weekly")
MODES=("buy_none","seasonal_greedy","simulation","history_ml")
FIELDS=("contribution_paise","stress_fixed_trades_contribution_paise","sold_units","expired_units")

def reference(root: Path):
    try:
        descriptor=json.loads((root/"manifest.json").read_bytes())
        raw=(root/"reference.json").read_bytes()
        if len(raw)>32768 or sha256(raw).hexdigest()!=descriptor["sha256"]:raise ValueError()
        doc=json.loads(raw)
        if (doc["schema_version"]!=1 or doc["commercial_validated"] is not False or
            doc["execution_authorized"] is not False or doc["provenance"]!="held_out_synthetic_H6_reference_not_TBO" or
            set(doc["horizons"])!=set(HORIZONS) or type(doc["budget_paise"]) is not int or doc["budget_paise"]<=0 or
            type(doc["cohorts"]) is not int or doc["cohorts"]<=0):raise ValueError()
        for modes in doc["horizons"].values():
            if set(modes)!=set(MODES):raise ValueError()
            for values in modes.values():
                if set(values)!=set(FIELDS) or any(type(v) is not int for v in values.values()):raise ValueError()
                if min(values["sold_units"],values["expired_units"])<0:raise ValueError()
        return {"status":"reference_only",**doc}
    except (OSError,ValueError,KeyError,TypeError):
        raise LedgerError(503,"Historical validation reference unavailable or failed verification.") from None
