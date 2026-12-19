"""Deterministic, atomically published scout reports; semantic source reconstruction."""
from collections import Counter
import json
from pathlib import Path
import shutil
import tempfile

from procure_iq.agents.event_scout.contracts import ScoutSettings
from procure_iq.agents.event_scout.scout import (
    build_snapshot, groups_from_ranking, load_notices, parse_notices, read_events,
)
from procure_iq.data.simulator.storage import json_digest, verify_world
from procure_iq.data.sources.priors import hash_file
from procure_iq.pipelines.rank import verify_ranking

ARTIFACTS = ("watchlist.json", "notices.json")
WORLD_FILES = ("events.csv.gz", "catalog.csv.gz", "supplier_terms.csv.gz",
               "market_observations.csv.gz", "booking_records.csv.gz", "oracle_outcomes.csv.gz")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, allow_nan=False)+"\n", encoding="utf-8")


def load_sources(world, ranking):
    w = read_json(world/"manifest.json")
    if set(w["files"]) != set(WORLD_FILES):
        raise ValueError("unexpected world file set")
    verify_world(world)
    verify_ranking(ranking)
    r = read_json(ranking/"ranking_manifest.json")
    if (w["provenance"] != "synthetic_not_tbo" or r["provenance"] != "synthetic_not_tbo"
            or w["dataset_id"] != r["dataset_id"] or w["currency"] != r["currency"]
            or r["source_split"] != "test"):
        raise ValueError("event scout source lineage or scope mismatch")
    events, cities = read_events(world, w)
    groups = groups_from_ranking(ranking)
    if len(groups) != r["snapshot_count"] or sum(map(len,groups.values())) != r["candidate_count"]:
        raise ValueError("event scout ranking count mismatch")
    return w,r,events,cities,groups


def reconstruct(r,events,groups,notices,settings):
    snapshots = {}
    priorities = Counter()
    distinct = set()
    affected = qualified = 0
    for day, rows in sorted(groups.items()):
        snapshot = build_snapshot(day, rows, events, notices, settings, r["currency"])
        snapshots[day.isoformat()] = snapshot.model_dump(mode="json")
        priorities.update(e.priority for e in snapshot.events)
        distinct.update(e.event_id for e in snapshot.events)
        affected += snapshot.unique_affected_rows
        qualified += snapshot.unique_qualified_rows
    summary = dict(snapshot_count=len(snapshots), candidate_rows=r["candidate_count"],
                   distinct_visible_events=len(distinct), event_cutoff_signals=sum(priorities.values()),
                   signals_by_priority=dict(priorities), affected_candidate_rows=affected,
                   affected_qualified_rows=qualified,
                   cutoffs_with_events=sum(bool(v["events"]) for v in snapshots.values()))
    return snapshots, summary


def metadata(w,r,settings,summary,files):
    return dict(status="completed", schema_version=1, provenance="synthetic_with_optional_unverified_notices",
                dataset_id=w["dataset_id"], ranking_id=r["ranking_id"], currency=r["currency"],
                settings=settings.model_dump(mode="json"), summary=summary, files=files,
                execution_authorized=False, forecasts_modified=False)


def file_meta(path):
    return {name:{"bytes":(path/name).stat().st_size,"sha256":hash_file(path/name)}
            for name in ARTIFACTS}


def publish(world: Path, ranking: Path, output: Path, settings: ScoutSettings, notices_path=None):
    if output.exists():
        raise FileExistsError("event scout output already exists; choose a new directory")
    w,r,events,cities,groups = load_sources(world,ranking)
    notices = load_notices(notices_path,cities)
    snapshots, summary = reconstruct(r,events,groups,notices,settings)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".scout-", dir=output.parent))
    try:
        write_json(temp/"notices.json",[n.model_dump(mode="json") for n in notices])
        write_json(temp/"watchlist.json", snapshots)
        manifest = metadata(w,r,settings,summary,file_meta(temp))
        manifest["scout_id"] = json_digest(manifest)
        write_json(temp/"scout_manifest.json",manifest)
        temp.rename(output)
        return manifest
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True)
        raise


def verify(output: Path,world: Path,ranking: Path):
    manifest = read_json(output/"scout_manifest.json")
    identity = manifest.pop("scout_id")
    if json_digest(manifest) != identity or manifest["files"] != file_meta(output):
        raise ValueError("event scout integrity mismatch")
    w,r,events,cities,groups = load_sources(world,ranking)
    settings = ScoutSettings.model_validate(manifest["settings"])
    notices = parse_notices(read_json(output/"notices.json"),cities)
    snapshots,summary = reconstruct(r,events,groups,notices,settings)
    if (metadata(w,r,settings,summary,file_meta(output)) != manifest
            or read_json(output/"watchlist.json") != snapshots):
        raise ValueError("event scout semantic reconciliation failed")
    return {"status":"verified","scout_id":identity,"dataset_id":w["dataset_id"],
            "ranking_id":r["ranking_id"],"semantic_reconciled":True,**summary}, snapshots


def preview(output,world,ranking,as_of=None):
    receipt,snapshots = verify(output,world,ranking)
    day = str(as_of) if as_of else min(snapshots)
    if day not in snapshots:
        raise ValueError("choose an available ranking cutoff")
    return {"scout_id":receipt["scout_id"],"ranking_id":receipt["ranking_id"],
            "dataset_id":receipt["dataset_id"],"execution_authorized":False,
            "forecasts_modified":False,**snapshots[day]}
