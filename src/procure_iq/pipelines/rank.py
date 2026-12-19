"""Offline ranking of Phase 4 held-out forecasts; no settlement outcomes enter scoring."""
from collections import Counter, defaultdict
import csv
from dataclasses import fields
from datetime import date, datetime
from decimal import Decimal
import gzip
import io
import json
from pathlib import Path
import shutil
import tempfile

from procure_iq.core.config import AppConfig
from procure_iq.data.contracts import ContractTerms, InventoryItem
from procure_iq.data.simulator.storage import json_digest, verify_world
from procure_iq.data.sources.priors import hash_file
from procure_iq.features.storage import verify_features
from procure_iq.opportunity.contracts import ForecastPoint, ObservedOpportunity
from procure_iq.opportunity.ranking import rank_snapshot
from procure_iq.opportunity.scoring import Score, score_opportunity
from procure_iq.opportunity.settings import OpportunitySettings
from procure_iq.pipelines.train import verify_forecasts
from procure_iq.simulate.market import read_rows
from procure_iq.simulate.settings import BacktestSettings

ARTIFACTS = ("opportunities.csv.gz", "daily_summary.csv")
FIELDS = (
    *ObservedOpportunity.model_fields,
    *(k for k in ForecastPoint.model_fields if k not in ObservedOpportunity.model_fields),
    *(f.name for f in fields(Score)),
    "mode","rank","qualified","decision","provenance",
)
OBS_FIELDS = (
    "row_id","product_id","service_date","observed_at","currency","product_type","lead_days",
    "city","route","rate_plan","departure_hour","capacity","confirmed","remaining_capacity",
    "market_quote","supplier_quote","known_event_count","current_searches","current_bookings",
    "pace_vs_prior_year_ratio","comparison_available",
)
DAILY_FIELDS = (
    "observed_at","candidates","qualified","screened_out","qualified_hotels","qualified_flights",
    "highest_ranked_row_id","highest_ranked_score",
)


def load_inputs(world: Path, features: Path, forecasts: Path, currency: str):
    """Audit all artifact hashes, then expose only eligible observable rows and static terms."""
    verify_world(world)
    verify_features(features)
    verify_forecasts(forecasts)
    w = json.loads((world/"manifest.json").read_text(encoding="utf-8"))
    f = json.loads((features/"feature_manifest.json").read_text(encoding="utf-8"))
    p = json.loads((forecasts/"forecast_manifest.json").read_text(encoding="utf-8"))
    if not {"catalog.csv.gz","supplier_terms.csv.gz"}.issubset(w["files"]):
        raise ValueError("missing hashed catalog or supplier terms")
    if any(m["provenance"]!="synthetic_not_tbo" or m["currency"]!=currency for m in (w,f,p)):
        raise ValueError("source provenance or currency mismatch")
    if f["dataset_id"] != w["dataset_id"] or p["dataset_id"] != w["dataset_id"] or (
        p["feature_set_id"] != f["feature_set_id"]
    ):
        raise ValueError("forecast, feature and world artifact lineage mismatch")
    if f["preview_only"] or p["quantiles"] != [0.1,0.5,0.9] or (
        f["split_boundaries"] != p["split_boundaries"]
    ):
        raise ValueError("ranking requires full features and compatible held-out quantiles")
    if f["counts_by_split"]["test"] != p["test_prediction_rows"]:
        raise ValueError("test cohort count mismatch")
    catalog = {}
    for row in read_rows(world/"catalog.csv.gz"):
        item = InventoryItem.model_validate({k:(v or None) for k,v in row.items()})
        if item.product_id in catalog or item.currency!=currency:
            raise ValueError("duplicate catalog item or currency mismatch")
        catalog[item.product_id] = item
    terms = {}
    for row in read_rows(world/"supplier_terms.csv.gz"):
        term = ContractTerms.model_validate(row)
        if term.mode != "pre_buy":
            continue
        if term.product_id in terms or term.advance_payment_share != 1 or term.release_days != 0:
            raise ValueError("duplicate or unsupported pre-buy supplier terms")
        terms[term.product_id] = term
    if len(catalog)!=w["catalog_products"] or set(catalog)!=set(terms):
        raise ValueError("catalog/pre-buy terms coverage mismatch")
    predictions = {}
    test_start = datetime.fromisoformat(p["split_boundaries"]["test_start"])
    test_end = datetime.fromisoformat(p["split_boundaries"]["end_exclusive"])
    for row in read_rows(forecasts/"test_predictions.csv.gz"):
        fc = ForecastPoint.model_validate(row)
        if fc.row_id in predictions or not test_start<=fc.observed_at<test_end or (
            fc.service_date>=test_end.date() or fc.currency!=currency
        ):
            raise ValueError("duplicate or non-test prediction")
        predictions[fc.row_id] = fc
    if len(predictions)!=p["test_prediction_rows"]:
        raise ValueError("forecast row count mismatch")
    pairs = []
    for row in read_rows(features/"features.csv.gz"):
        if row["split"]!="test":
            continue
        if row["row_id"] not in predictions:
            raise ValueError("missing or duplicated held-out forecast row")
        fc = predictions.pop(row["row_id"])
        item = catalog.get(row["product_id"])
        term = terms.get(row["product_id"])
        if item is None or term is None or row["provenance"]!="synthetic":
            raise ValueError("unknown product or unsupported observation provenance")
        if (row["product_type"]!=item.product_type.value or row["city"]!=item.city or
            row["currency"]!=item.currency or int(row["capacity"])!=item.capacity or
            (row["rate_plan"] or None)!=item.rate_plan or (row["route"] or None)!=item.route or
            (int(row["departure_hour"]) if row["departure_hour"] else None)!=item.departure_hour):
            raise ValueError("catalog and observed product mismatch")
        raw = {k:row[k] for k in OBS_FIELDS}
        for k in ("route","rate_plan","departure_hour","pace_vs_prior_year_ratio"):
            raw[k] = raw[k] or None
        obs = ObservedOpportunity.model_validate(raw | {
            "supplier":item.supplier,"contract_min_lot":term.min_lot,
            "salvage_share":term.salvage_share,
        })
        pairs.append((obs,fc))
    if predictions or len(pairs)!=p["test_prediction_rows"] or not pairs:
        raise ValueError("incomplete joined held-out cohort")
    return w,f,p,pairs


def rank_opportunities(world: Path, features: Path, forecasts: Path, output: Path,
                       config: AppConfig, settings: OpportunitySettings,
                       economics: BacktestSettings) -> dict:
    if output.exists():
        raise FileExistsError(f"output already exists: {output}; choose a new directory")
    w,f,p,pairs = load_inputs(world,features,forecasts,config.budget.currency)
    groups = defaultdict(list)
    for obs,fc in pairs:
        groups[obs.observed_at].append((obs,fc,score_opportunity(obs,fc,config,economics,settings)))
    output.parent.mkdir(parents=True,exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".rank-",dir=output.parent))
    counts = Counter()
    reasons = Counter()
    types = Counter()
    qualified_types = Counter()
    qualified_snapshots = 0
    try:
        with (temp/"opportunities.csv.gz").open("wb") as raw:
            with gzip.GzipFile(fileobj=raw,mode="wb",mtime=0,filename="") as zipped:
                with io.TextIOWrapper(zipped,encoding="utf-8",newline="") as stream, (
                    (temp/"daily_summary.csv").open("w",encoding="utf-8",newline="")
                ) as daily:
                    writer = csv.DictWriter(stream,fieldnames=FIELDS,lineterminator="\n")
                    summary = csv.DictWriter(daily,fieldnames=DAILY_FIELDS,lineterminator="\n")
                    writer.writeheader()
                    summary.writeheader()
                    for cutoff in sorted(groups):
                        ranked = rank_snapshot(groups[cutoff])
                        accepted = [r for r in ranked if r.rank is not None]
                        if accepted:
                            qualified_snapshots += 1
                        by_type = Counter(r.observation.product_type for r in accepted)
                        summary.writerow({
                            "observed_at":cutoff.isoformat().replace("+00:00","Z"),
                            "candidates":len(ranked),"qualified":len(accepted),
                            "screened_out":len(ranked)-len(accepted),
                            "qualified_hotels":by_type["hotel"],"qualified_flights":by_type["flight"],
                            "highest_ranked_row_id":accepted[0].observation.row_id if accepted else "",
                            "highest_ranked_score":accepted[0].score.risk_adjusted_roi if accepted else "",
                        })
                        for r in ranked:
                            types[r.observation.product_type] += 1
                            counts["candidates"] += 1
                            if r.rank is not None:
                                qualified_types[r.observation.product_type] += 1
                                counts["qualified"] += 1
                            else:
                                counts["screened_out"] += 1
                                reasons.update(r.score.reasons)
                            writer.writerow(r.record())
        manifest = {
            "status":"completed","schema_version":1,"provenance":"synthetic_not_tbo",
            "dataset_id":w["dataset_id"],"feature_set_id":f["feature_set_id"],
            "forecast_id":p["forecast_id"],"config_hash":config.fingerprint,
            "source_split":"test","split_boundaries":p["split_boundaries"],
            "risk_profile":config.risk.model_dump(mode="json"),
            "ranking_settings":settings.model_dump(mode="json"),
            "economics":{k:getattr(economics,k) for k in (
                "addressable_share","sale_quote_multiplier","commission_rate","prebuy_discount",
            )},
            "annual_cost_of_capital":config.optimize.annual_cost_of_capital,
            "budget":str(config.budget.amount),"currency":config.budget.currency,
            "max_city_share":config.optimize.max_city_share,"horizon_days":config.data.horizon_days,
            "decision_scope":"independent_utc_cutoff_snapshots",
            "candidate_count":counts["candidates"],"qualified_count":counts["qualified"],
            "screened_out_count":counts["screened_out"],
            "candidate_count_by_type":dict(types),"qualified_count_by_type":dict(qualified_types),
            "screened_out_reasons":dict(reasons),"snapshot_count":len(groups),
            "snapshots_with_qualified":qualified_snapshots,
            "first_cutoff":min(groups).isoformat(),"last_cutoff":max(groups).isoformat(),
            "files":{name:{"bytes":(temp/name).stat().st_size,"sha256":hash_file(temp/name)}
                     for name in ARTIFACTS},
            "limitations":[
                "minimum-lot illustrative scenario estimates, not recommended purchase quantities",
                "three-by-three independently weighted quantile grid; loss weight not calibrated",
                "pointwise budget/city cap only; no allocation or portfolio/stop-loss enforcement",
                "repeated product/service-date at different cutoffs are alternatives, not totals",
                "static synthetic terms, accepted demand and conditional quote proxies only",
                "no settlement outcomes read by the ranking pipeline; evaluation is separate",
                "cancellation used as independent screen; not deducted again from net demand",
            ],
        }
        manifest["ranking_id"] = json_digest(manifest)
        (temp/"ranking_manifest.json").write_text(
            json.dumps(manifest,indent=2,sort_keys=True,allow_nan=False)+"\n",encoding="utf-8",
        )
        temp.rename(output)
        return manifest
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True)
        raise


def verify_ranking(output: Path) -> dict:
    manifest = json.loads((output/"ranking_manifest.json").read_text(encoding="utf-8"))
    ident = manifest.pop("ranking_id")
    if json_digest(manifest)!=ident or set(manifest["files"])!=set(ARTIFACTS):
        raise ValueError("ranking manifest fingerprint or file set mismatch")
    for name,info in manifest["files"].items():
        path = output/name
        if path.stat().st_size!=info["bytes"] or hash_file(path)!=info["sha256"]:
            raise ValueError(f"ranking artifact integrity mismatch: {name}")
    counts = Counter()
    snapshot_counts = defaultdict(Counter)
    seen = set()
    prev_cutoff = None
    expected_rank = 1
    rejected = False
    previous_key = None
    top_by_cutoff = {}
    for row in read_rows(output/"opportunities.csv.gz"):
        if set(row)!=set(FIELDS) or row["row_id"] in seen:
            raise ValueError("ranking output schema or duplicate key")
        seen.add(row["row_id"])
        cutoff = datetime.fromisoformat(row["observed_at"])
        if prev_cutoff is None or cutoff!=prev_cutoff:
            if prev_cutoff is not None and cutoff<prev_cutoff:
                raise ValueError("ranking cutoff order mismatch")
            expected_rank,rejected,prev_cutoff = 1,False,cutoff
            previous_key = None
        counts["candidates"] += 1
        snapshot_counts[cutoff]["candidates"] += 1
        if row["qualified"]=="True":
            if rejected or int(row["rank"])!=expected_rank or row["reasons"] or (
                row["decision"]!="review"
            ):
                raise ValueError("invalid qualified rank")
            key = (-Decimal(row["risk_adjusted_roi"]),-Decimal(row["expected_incremental_profit"]),
                   row["row_id"])
            if previous_key is not None and key<previous_key:
                raise ValueError("ranking sort order mismatch")
            previous_key = key
            if expected_rank==1:
                top_by_cutoff[cutoff] = (row["row_id"],row["risk_adjusted_roi"])
            expected_rank += 1
            counts["qualified"] += 1
            snapshot_counts[cutoff]["qualified"] += 1
            snapshot_counts[cutoff][row["product_type"]] += 1
        elif row["qualified"]=="False" and not row["rank"] and row["reasons"] and (
            row["decision"]=="screened_out"
        ):
            rejected = True
            counts["screened_out"] += 1
        else:
            raise ValueError("invalid ranking disposition")
    if any(counts[k]!=manifest[m] for k,m in (("candidates","candidate_count"),
               ("qualified","qualified_count"),("screened_out","screened_out_count"))):
        raise ValueError("ranking count mismatch")
    with (output/"daily_summary.csv").open(encoding="utf-8",newline="") as handle:
        summaries = list(csv.DictReader(handle))
    if len(summaries)!=manifest["snapshot_count"] or len(summaries)!=len(snapshot_counts):
        raise ValueError("ranking snapshot count mismatch")
    for row in summaries:
        cutoff = datetime.fromisoformat(row["observed_at"])
        counts_at = snapshot_counts.pop(cutoff,None)
        top = top_by_cutoff.get(cutoff,("",""))
        if (row["highest_ranked_row_id"],row["highest_ranked_score"]) != top:
            raise ValueError("ranking snapshot top candidate mismatch")
        if counts_at is None or int(row["candidates"])!=counts_at["candidates"] or (
            int(row["qualified"])!=counts_at["qualified"] or
            int(row["qualified_hotels"])!=counts_at["hotel"] or
            int(row["qualified_flights"])!=counts_at["flight"] or
            int(row["screened_out"])!=counts_at["candidates"]-counts_at["qualified"]
        ):
            raise ValueError("ranking snapshot reconciliation mismatch")
    return {"status":"verified","ranking_id":ident,"files":len(ARTIFACTS),
            "candidate_count":counts["candidates"],"qualified_count":counts["qualified"],
            "snapshot_count":manifest["snapshot_count"]}


def preview_ranking(output: Path, limit: int, as_of: date | None = None) -> list[dict]:
    if limit<=0:
        raise ValueError("limit must be positive")
    verify_ranking(output)
    rows = []
    snapshot = None
    for row in read_rows(output/"opportunities.csv.gz"):
        if row["qualified"]!="True":
            continue
        cutoff = datetime.fromisoformat(row["observed_at"])
        if as_of is not None and cutoff.date()!=as_of:
            continue
        if snapshot is None:
            snapshot = cutoff
        if cutoff!=snapshot:
            break
        rows.append(row)
        if len(rows)>=limit:
            break
    return rows
