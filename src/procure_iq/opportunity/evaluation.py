"""After-the-fact isolated synthetic candidate evaluation; never imported into scoring."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
import shutil
import tempfile

from procure_iq.data.simulator.storage import json_digest
from procure_iq.features.contracts import LabelRow
from procure_iq.features.storage import verify_features
from procure_iq.opportunity.scoring import floor_units, scenario_profit
from procure_iq.pipelines.rank import verify_ranking
from procure_iq.simulate.contracts import cents, decimal
from procure_iq.simulate.market import read_rows


def case_metrics(cases: list[tuple[Decimal, Decimal, Decimal]]) -> dict:
    """Per-candidate averages only; repeated product/dates preclude portfolio aggregation."""
    if not cases:
        return {"rows":0,"mean_realized_incremental_profit":None,"positive_fraction":None,
                "realized_loss_fraction":None,"mean_grid_loss_weight":None,"profit_mae":None}
    n = len(cases)
    return {
        "rows":n,
        "mean_realized_incremental_profit":float(sum(y for y,_,_ in cases)/n),
        "positive_fraction":sum(y>0 for y,_,_ in cases)/n,
        "realized_loss_fraction":sum(y<0 for y,_,_ in cases)/n,
        "mean_grid_loss_weight":float(sum(w for _,_,w in cases)/n),
        "profit_mae":float(sum(abs(y-pred) for y,pred,_ in cases)/n),
    }


def evaluate_ranking(ranking: Path, features: Path, output: Path) -> dict:
    """Evaluate only after ranks/thresholds are frozen; no learning or rank modification."""
    if output.exists():
        raise FileExistsError(f"output already exists: {output}; choose a new directory")
    verified = verify_ranking(ranking)
    f = verify_features(features)
    manifest = json.loads((ranking/"ranking_manifest.json").read_text(encoding="utf-8"))
    if manifest["feature_set_id"]!=f["feature_set_id"]:
        raise ValueError("ranking/evaluation feature-set lineage mismatch")
    settings = manifest["economics"]
    share, multiplier, commission = (decimal(settings[k]) for k in (
        "addressable_share","sale_quote_multiplier","commission_rate",
    ))
    labels = {}
    for row in read_rows(features/"labels.csv.gz"):
        if row["split"]!="test":
            continue
        if row["row_id"] in labels:
            raise ValueError("duplicate evaluation label")
        raw = dict(row)
        raw["future_weighted_market_quote"] = raw["future_weighted_market_quote"] or None
        labels[row["row_id"]] = LabelRow.model_validate(raw)
    reviewed, rejected = [], []
    simple_candidates = defaultdict(list)
    median_candidates = defaultdict(list)
    top = {}
    skipped = 0
    for row in read_rows(ranking/"opportunities.csv.gz"):
        y = labels.pop(row["row_id"],None)
        cutoff = datetime.fromisoformat(row["observed_at"])
        if y is None or y.product_id!=row["product_id"] or y.service_date.isoformat()!=(
            row["service_date"]
        ) or y.observed_at!=cutoff:
            raise ValueError("ranking evaluation row identity mismatch")
        lot = int(row["evaluated_units"])
        if not lot:
            skipped += 1
            continue
        demand = floor_units(decimal(y.remaining_net_confirmed)*share)
        # Match Phase 2 settlement fallback; quote is not paid price.
        quote = decimal(y.future_weighted_market_quote) if (
            y.future_weighted_market_quote is not None
        ) else decimal(row["market_quote"])
        if quote<=0:
            raise ValueError("invalid evaluation price label")
        sale = cents(quote*multiplier)
        financed = decimal(row["financed_unit_cost"])
        actual = scenario_profit(lot,demand,sale,financed,decimal(row["salvage_per_unit"]),
                                 commission,Decimal(1)).incremental_profit
        case = (actual,decimal(row["expected_incremental_profit"]),decimal(row["loss_weight"]))
        if row["qualified"]=="True":
            reviewed.append(case)
            if row["rank"]=="1":
                top[cutoff] = case
        else:
            rejected.append(case)
        # Fixed price-only heuristic: indicative current quote net unit margin over financed cost.
        # Same cutoff, all feasible minimum lots; no realized labels enter this comparison key.
        current_sale = cents(decimal(row["market_quote"])*multiplier)
        margin = (current_sale-cents(current_sale*commission)-financed)/financed
        simple_candidates[cutoff].append((margin,row["row_id"],case))
        # Stronger diagnostic: same forecasts, median scenario only, no loss/ROI gates.
        median_profit = scenario_profit(
            lot,int(row["addressable_p50"]),decimal(row["sale_p50"]),financed,
            decimal(row["salvage_per_unit"]),commission,Decimal(1),
        ).incremental_profit
        median_candidates[cutoff].append((median_profit/(lot*financed),row["row_id"],case))
    if labels or len(reviewed)+len(rejected)+skipped!=verified["candidate_count"]:
        raise ValueError("evaluation cohort mismatch")
    baseline = [
        min(simple_candidates[t],key=lambda row:(-row[0],row[1]))[2]
        for t in sorted(top)
    ]
    median_baseline = [
        min(median_candidates[t],key=lambda row:(-row[0],row[1]))[2]
        for t in sorted(top)
    ]
    report = {
        "status":"completed","schema_version":1,"provenance":"synthetic_not_tbo",
        "ranking_id":verified["ranking_id"],"feature_set_id":f["feature_set_id"],
        "infeasible_rows_not_evaluated":skipped,
        "qualified":case_metrics(reviewed),"screened_out_feasible":case_metrics(rejected),
        "top_rank_per_qualified_snapshot":case_metrics(list(top.values())),
        "current_quote_margin_top_per_same_snapshot":case_metrics(baseline),
        "median_forecast_roi_top_per_same_snapshot":case_metrics(median_baseline),
        "limitations":[
            "isolated minimum-lot counterfactuals from observable proxy labels, not real trades",
            "paired top-one comparison only on cutoffs with a qualified candidate",
            "lead checkpoints and product/service-dates recur; no aggregate realized portfolio P&L",
            "scenario loss weight is not a calibrated probability; no threshold tuning on these results",
        ],
    }
    report["evaluation_id"] = json_digest(report)
    output.parent.mkdir(parents=True,exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".rank-eval-",dir=output.parent))
    try:
        (temp/"evaluation.json").write_text(
            json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+"\n",encoding="utf-8",
        )
        temp.rename(output)
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True)
        raise
    return report
