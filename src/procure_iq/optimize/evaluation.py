"""Post-publication proxy outcome audit for one cutoff; never used to select allocations."""
from decimal import Decimal
import json
from pathlib import Path

from procure_iq.data.simulator.storage import json_digest
from procure_iq.features.contracts import LabelRow
from procure_iq.features.storage import verify_features
from procure_iq.opportunity.scoring import floor_units, scenario_profit
from procure_iq.pipelines.plan import verify_plan
from procure_iq.simulate.contracts import cents, decimal
from procure_iq.simulate.market import read_rows


def evaluate_plan(output: Path, features: Path, report: Path) -> dict:
    """Compare locked plan and greedy to the same observable synthetic outcome proxies."""
    if report.exists():
        raise FileExistsError(f"output already exists: {report}")
    verified = verify_plan(output)
    manifest = json.loads((output/"plan_manifest.json").read_text(encoding="utf-8"))
    f = verify_features(features)
    if f["feature_set_id"] != manifest["feature_set_id"]:
        raise ValueError("plan/evaluation feature-set lineage mismatch")
    plans = json.loads((output/"plans.json").read_text(encoding="utf-8"))
    snapshots = {p["observation"]["row_id"]: p["observation"] for p in
                 json.loads((output/"snapshot.json").read_text(encoding="utf-8"))}
    labels = {}
    for row in read_rows(features/"labels.csv.gz"):
        if row["row_id"] not in snapshots:
            continue
        if row["split"] != "test" or row["row_id"] in labels:
            raise ValueError("duplicate/non-test evaluation label")
        y = LabelRow.model_validate(row | {
            "future_weighted_market_quote": row["future_weighted_market_quote"] or None})
        o = snapshots[y.row_id]
        if (y.product_id != o["product_id"] or str(y.service_date) != o["service_date"]
                or y.observed_at.isoformat().replace("+00:00","Z") != o["observed_at"].replace("+00:00","Z")):
            raise ValueError("evaluation label identity mismatch")
        labels[y.row_id] = y
    if set(labels) != set(snapshots):
        raise ValueError("incomplete snapshot label cohort")
    economics = manifest["economics"]
    share, multiplier, commission, discount = (decimal(economics[k]) for k in (
        "addressable_share","sale_quote_multiplier","commission_rate","prebuy_discount",
    ))
    rate = decimal(manifest["config"]["optimize"]["annual_cost_of_capital"])

    def outcome(positions, estimated):
        profit, capital, purchased, sold = Decimal(0), Decimal(0), 0, 0
        for pos in positions:
            o, y = snapshots[pos["row_id"]], labels[pos["row_id"]]
            units = pos["units"]
            unit_cost = cents(decimal(o["supplier_quote"])*(1-discount))
            financed = unit_cost+cents(unit_cost*rate*o["lead_days"]/365)
            salvage = cents(unit_cost*decimal(o["salvage_share"]))
            demand = floor_units(decimal(y.remaining_net_confirmed)*share)
            quote = decimal(y.future_weighted_market_quote) if y.future_weighted_market_quote is not None else decimal(o["market_quote"])
            result = scenario_profit(units,demand,cents(quote*multiplier),financed,salvage,
                                     commission,Decimal(1))
            profit += result.incremental_profit
            capital += financed*units
            purchased += units
            sold += result.sold_units
        if capital != decimal(estimated["capital_used"]):
            raise ValueError("settlement capital reconciliation mismatch")
        return {"positions":len(positions),"units":purchased,"sold_units":sold,
                "proxy_incremental_profit":str(profit),"committed_capital":str(capital),
                "forecast_incremental_profit":estimated["expected_incremental_profit"],
                "sell_through":str(Decimal(sold)/purchased) if purchased else None,
                "absolute_forecast_error":str(abs(profit-decimal(estimated["expected_incremental_profit"])))}

    result = {"status":"completed","schema_version":1,"provenance":"synthetic_not_tbo",
              "plan_id":verified["plan_id"],"feature_set_id":f["feature_set_id"],
              "observed_at":manifest["observed_at"],
              "alternatives":[{"budget":p["budget"],"optimized":outcome(p["positions"],p["portfolio"]),
                               "greedy":outcome(p["greedy_positions"],p["greedy"])}
                              for p in plans],
              "limitations":["single-cutoff synthetic proxy outcome, not realized transactions",
                             "budgets are alternatives; never sum their profit",
                             "not a rolling backtest, no inference about model calibration or stop-loss frequency"]}
    result["evaluation_id"] = json_digest(result)
    report.parent.mkdir(parents=True,exist_ok=True)
    with report.open("x",encoding="utf-8") as handle:
        json.dump(result,handle,indent=2,sort_keys=True,allow_nan=False)
        handle.write("\n")
    return result
