"""Configuration validation, dataset generation, local calibration and offline replay."""

import argparse
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import sys

import yaml

from .config import load_config


def emit(payload: dict) -> None:
    print(json.dumps(payload, indent=2))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="procure-iq")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate-config", help="validate configuration and policy")
    validate.add_argument("--config", default="configs/default.yaml")
    validate.add_argument("--risk-profile")
    world = commands.add_parser("generate-world", help="generate validated synthetic history")
    world.add_argument("--config", default="configs/default.yaml")
    world.add_argument("--simulator", default="configs/simulator.yaml")
    world.add_argument("--out", type=Path, default=Path("data/synthetic/world-v1"))
    world.add_argument("--days", type=int, help="optional shorter smoke-test history")
    world.add_argument("--calibration", type=Path)
    verify = commands.add_parser("verify-world", help="verify dataset manifest and file hashes")
    verify.add_argument("dataset", type=Path)
    priors = commands.add_parser("calibrate", help="summarize licensed local benchmark CSVs")
    priors.add_argument("--simulator", default="configs/simulator.yaml")
    priors.add_argument("--hotel", type=Path)
    priors.add_argument("--flight", type=Path)
    priors.add_argument("--license-reviewed", action="store_true")
    priors.add_argument("--out", type=Path, required=True)
    replay = commands.add_parser("replay-preview", help="inspect ordered observed market events")
    replay.add_argument("dataset", type=Path)
    replay.add_argument("--since", type=datetime.fromisoformat)
    replay.add_argument("--until", type=datetime.fromisoformat)
    replay.add_argument("--limit", type=int, default=5)
    backtest = commands.add_parser("backtest", help="run walk-forward baseline comparison")
    backtest.add_argument("--config", default="configs/default.yaml")
    backtest.add_argument("--settings", default="configs/backtest.yaml")
    backtest.add_argument("--dataset", type=Path, default=Path("data/synthetic/world-v1"))
    backtest.add_argument("--out", type=Path, default=Path("data/processed/backtests/baseline-v1"))
    backtest.add_argument("--eval-days", type=int)
    backtest.add_argument("--risk-profile", type=Path)
    verify_bt = commands.add_parser("verify-backtest", help="verify backtest evidence hashes")
    verify_bt.add_argument("output", type=Path)
    features = commands.add_parser("build-features", help="build point-in-time feature and label tables")
    features.add_argument("--config", default="configs/default.yaml")
    features.add_argument("--settings", default="configs/features.yaml")
    features.add_argument("--dataset", type=Path, default=Path("data/synthetic/world-v1"))
    features.add_argument("--out", type=Path, default=Path("data/processed/features-v1"))
    features.add_argument("--days", type=int, help="output last N service dates for preview")
    verify_ft = commands.add_parser("verify-features", help="verify feature artifact hashes")
    verify_ft.add_argument("output", type=Path)
    verify_ft.add_argument("--deep", action="store_true", help="stream and audit paired rows and splits")
    preview_ft = commands.add_parser("preview-features", help="show observed feature rows only")
    preview_ft.add_argument("output", type=Path)
    preview_ft.add_argument("--limit", type=int, default=2)
    train = commands.add_parser("train-forecasts", help="fit, select, calibrate and evaluate offline")
    train.add_argument("--config", default="configs/default.yaml")
    train.add_argument("--settings", default="configs/forecast.yaml")
    train.add_argument("--features", type=Path, default=Path("data/processed/features-v1"))
    train.add_argument("--out", type=Path, default=Path("data/models/forecast-v1"))
    verify_fc = commands.add_parser("verify-forecasts", help="verify forecast artifact hashes")
    verify_fc.add_argument("output", type=Path)
    preview_fc = commands.add_parser("forecast-preview", help="preview saved held-out predictions")
    preview_fc.add_argument("output", type=Path)
    preview_fc.add_argument("--limit", type=int, default=2)
    rank = commands.add_parser("rank-opportunities", help="screen held-out forecasts by cutoff")
    rank.add_argument("--config", default="configs/default.yaml")
    rank.add_argument("--settings", default="configs/opportunity.yaml")
    rank.add_argument("--economics", default="configs/backtest.yaml")
    rank.add_argument("--risk-profile", type=Path)
    rank.add_argument("--dataset", type=Path, default=Path("data/synthetic/world-v1"))
    rank.add_argument("--features", type=Path, default=Path("data/processed/features-v1"))
    rank.add_argument("--forecasts", type=Path, default=Path("data/models/forecast-v1"))
    rank.add_argument("--out", type=Path, default=Path("data/processed/opportunities/ranking-v1"))
    verify_rank = commands.add_parser("verify-ranking", help="verify ranking hashes and counts")
    verify_rank.add_argument("output", type=Path)
    preview_rank = commands.add_parser("ranking-preview", help="preview one UTC cutoff's ranks")
    preview_rank.add_argument("output", type=Path)
    preview_rank.add_argument("--as-of", type=date.fromisoformat)
    preview_rank.add_argument("--limit", type=int, default=5)
    evaluate_rank = commands.add_parser("evaluate-ranking", help="isolated synthetic outcome audit")
    evaluate_rank.add_argument("--ranking", type=Path, default=Path("data/processed/opportunities/ranking-v1"))
    evaluate_rank.add_argument("--features", type=Path, default=Path("data/processed/features-v1"))
    evaluate_rank.add_argument("--out", type=Path, default=Path("data/processed/opportunities/evaluation-v1"))
    for name, help_text, destination in (
        ("optimize-portfolio", "allocate a single cutoff under budget and CVaR limits", "plan-v1"),
        ("budget-sweep", "compare independent allocations at multiple budgets", "sweep-v1"),
    ):
        plan = commands.add_parser(name, help=help_text)
        plan.add_argument("--config", default="configs/default.yaml")
        plan.add_argument("--settings", default="configs/optimizer.yaml")
        plan.add_argument("--screening", default="configs/opportunity.yaml")
        plan.add_argument("--economics", default="configs/backtest.yaml")
        plan.add_argument("--risk-profile", type=Path)
        plan.add_argument("--ranking", type=Path, default=Path("data/processed/opportunities/ranking-v1"))
        plan.add_argument("--as-of", type=date.fromisoformat)
        plan.add_argument("--budget", type=Decimal)
        plan.add_argument("--out", type=Path, default=Path(f"data/processed/plans/{destination}"))
    verify_plan = commands.add_parser("verify-plan", help="reconcile portfolio accounting and artifact hashes")
    verify_plan.add_argument("output", type=Path)
    plan_preview = commands.add_parser("plan-preview", help="show a recorded portfolio")
    plan_preview.add_argument("output", type=Path)
    plan_preview.add_argument("--budget", type=Decimal)
    eval_plan = commands.add_parser("evaluate-plan", help="audit locked plan using synthetic future proxies")
    eval_plan.add_argument("--plan", type=Path, default=Path("data/processed/plans/plan-v1"))
    eval_plan.add_argument("--features", type=Path, default=Path("data/processed/features-v1"))
    eval_plan.add_argument("--out", type=Path, default=Path("data/processed/plans/evaluation-v1.json"))
    playbook = commands.add_parser("generate-playbook", help="export a verified portfolio as review-only JSON, CSV and PDF")
    playbook.add_argument("--plan", type=Path, default=Path("data/processed/plans/plan-v1"))
    playbook.add_argument("--settings", default="configs/playbook.yaml")
    playbook.add_argument("--budget", type=Decimal)
    playbook.add_argument("--out", type=Path, default=Path("data/processed/playbooks/playbook-v1"))
    verify_pb = commands.add_parser("verify-playbook", help="verify playbook files and reconcile against the original source plan")
    verify_pb.add_argument("output", type=Path)
    verify_pb.add_argument("--plan", type=Path, default=Path("data/processed/plans/plan-v1"))
    live = commands.add_parser("live-replay", help="simulate a chronologically rolling inventory book")
    live.add_argument("--config", default="configs/default.yaml")
    live.add_argument("--risk-profile", type=Path)
    live.add_argument("--budget", type=Decimal)
    live.add_argument("--settings", default="configs/replay.yaml")
    live.add_argument("--optimizer", default="configs/optimizer.yaml")
    live.add_argument("--screening", default="configs/opportunity.yaml")
    live.add_argument("--economics", default="configs/backtest.yaml")
    live.add_argument("--ranking", type=Path, default=Path("data/processed/opportunities/ranking-v1"))
    live.add_argument("--features", type=Path, default=Path("data/processed/features-v1"))
    live.add_argument("--start", type=date.fromisoformat)
    live.add_argument("--days", type=int, help="limit decision days; still settle all selected inventory")
    live.add_argument("--policy", choices=("milp", "greedy", "no_prebuy"), default="milp")
    live.add_argument("--out", type=Path, default=Path("data/processed/replays/replay-v1"))
    check_live = commands.add_parser("verify-replay", help="verify replay hashes and reconstruct the decision ledger")
    check_live.add_argument("output", type=Path)
    check_live.add_argument("--ranking", type=Path, default=Path("data/processed/opportunities/ranking-v1"))
    check_live.add_argument("--features", type=Path, default=Path("data/processed/features-v1"))
    scout = commands.add_parser("scout-events", help="publish point-in-time event watchlists")
    scout.add_argument("--dataset", type=Path, default=Path("data/synthetic/world-v1"))
    scout.add_argument("--ranking", type=Path, default=Path("data/processed/opportunities/ranking-v1"))
    scout.add_argument("--out", type=Path, default=Path("data/processed/events/scout-v1"))
    scout.add_argument("--settings", type=Path, default=Path("configs/event_scout.yaml"))
    scout.add_argument("--notices", type=Path, help="optional operator-supplied JSON notice array")
    for name in ("verify-event-scout", "event-preview"):
        event = commands.add_parser(name)
        event.add_argument("output", type=Path, nargs="?", default=Path("data/processed/events/scout-v1"))
        event.add_argument("--dataset", type=Path, default=Path("data/synthetic/world-v1"))
        event.add_argument("--ranking", type=Path, default=Path("data/processed/opportunities/ranking-v1"))
        if name == "event-preview":
            event.add_argument("--as-of", type=date.fromisoformat)
    fetch = commands.add_parser("fetch-live-events", help="poll selected real-world event/weather APIs")
    fetch.add_argument("--city", action="append", help="repeat to restrict configured markets")
    fetch.add_argument("--providers", nargs="+", choices=("weather","predicthq"),
                       default=["weather","predicthq"])
    fetch.add_argument("--weather-mode", choices=("demo","commercial"),
                       help="demo is non-commercial only; commercial needs API key")
    fetch.add_argument("--settings", type=Path, default=Path("configs/live_events.yaml"))
    fetch.add_argument("--interval-minutes", type=int, help="repeat in foreground, 15..1440 minutes")
    serve = commands.add_parser("serve-live", help="start local dashboard and automatic provider worker")
    markets = serve.add_mutually_exclusive_group()
    markets.add_argument("--city", action="append", help="repeat to select markets; default Bengaluru")
    markets.add_argument("--all-cities", action="store_true", help="poll all configured markets; check quota")
    serve.add_argument("--providers", nargs="+", choices=("weather", "predicthq"),
                       default=["weather", "predicthq"])
    serve.add_argument("--weather-mode", choices=("demo", "commercial"),
                       help="required when weather is selected; demo is non-commercial only")
    serve.add_argument("--settings", type=Path, default=Path("configs/live_events.yaml"))
    serve.add_argument("--interval-minutes", type=int, default=60)
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--secure", action="store_true", help="require generated viewer/planner credentials")
    access = commands.add_parser("init-access", help="create private generated pilot credentials")
    access.add_argument("--directory", type=Path, default=Path(".private"))
    status = commands.add_parser("live-feed-status", help="read current stored provider snapshots, no network")
    status.add_argument("--city", default="")
    status.add_argument("--provider", choices=("all","weather","predicthq"), default="all")
    status.add_argument("--settings", type=Path, default=Path("configs/live_events.yaml"))
    status.add_argument("--limit", type=int, default=20)
    vf = commands.add_parser("verify-live-feed", help="audit local SQLite ingestion history and record digests")
    vf.add_argument("--path", type=Path, default=Path("data/processed/events/live_feed.sqlite3"))
    bf = commands.add_parser("backup-live-feed", help="create and verify a new local SQLite backup")
    bf.add_argument("--out", type=Path, required=True)
    explain = commands.add_parser("build-explanations", help="offline grouped Shapley artifact")
    explain.add_argument("--ranking", type=Path, default=Path("data/processed/opportunities/ranking-v1"))
    explain.add_argument("--features", type=Path, default=Path("data/processed/features-v1"))
    explain.add_argument("--forecasts", type=Path, default=Path("data/models/forecast-v1"))
    explain.add_argument("--out", type=Path, default=Path("data/processed/explanations/explanations-v1.json"))
    explain.add_argument("--as-of", type=date.fromisoformat)
    explain.add_argument("--row-id", action="append", help="repeat for 1..32 held-out rows")
    explain.add_argument("--trust-local-artifact", action="store_true")
    explain.add_argument("--replace", action="store_true")
    ev = commands.add_parser("verify-explanations", help="verify explanation artifact and ranking lineage")
    ev.add_argument("output", type=Path, nargs="?", default=Path("data/processed/explanations/explanations-v1.json"))
    ev.add_argument("--ranking", type=Path, default=Path("data/processed/opportunities/ranking-v1"))
    ev.add_argument("--features", type=Path, default=Path("data/processed/features-v1"))
    ev.add_argument("--forecasts", type=Path, default=Path("data/models/forecast-v1"))
    ev.add_argument("--deep", action="store_true", help="recompute model contributions offline")
    ev.add_argument("--trust-local-artifact", action="store_true")
    xp = commands.add_parser("explain-opportunity", help="inspect decision gates, sensitivities and saved attribution")
    xp.add_argument("--row-id", required=True)
    pp = commands.add_parser("explain-plan", help="inspect verified portfolio constraints")
    pp.add_argument("--run-id", default="default")
    args = parser.parse_args(argv)
    try:
        if args.command == "validate-config":
            config = load_config(args.config, args.risk_profile)
            emit({
                "status": "valid", "phase": config.project.phase,
                "currency": config.budget.currency, "budget": str(config.budget.amount),
                "stop_loss_target": str(config.stop_loss_amount),
                "config_hash": config.fingerprint,
                "note": "Configuration validated; optimizer, playbook and historical replay use verified artifacts; check API readiness at /api/v1/status.",
            })
        elif args.command == "generate-world":
            from procure_iq.data.simulator.settings import load_simulator_settings
            from procure_iq.data.simulator.storage import generate_world
            from procure_iq.data.sources.priors import Calibration

            config = load_config(args.config)
            settings = load_simulator_settings(args.simulator)
            calibration = Calibration.model_validate_json(
                args.calibration.read_text(encoding="utf-8")
            ) if args.calibration else None
            result = generate_world(
                config, settings, args.out, limit_days=args.days, calibration=calibration,
            )
            emit({
                "status": "generated", "dataset_id": result["dataset_id"],
                "path": str(args.out), "service_days": result["service_days"],
                "catalog_products": result["catalog_products"], "quality": result["quality"],
            })
        elif args.command == "verify-world":
            from procure_iq.data.simulator.storage import verify_world

            emit(verify_world(args.dataset))
        elif args.command == "calibrate":
            from procure_iq.data.simulator.settings import load_simulator_settings
            from procure_iq.data.sources.priors import calibrate

            results = calibrate(
                load_simulator_settings(args.simulator), args.hotel, args.flight,
                license_reviewed=args.license_reviewed,
            )
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("x", encoding="utf-8") as handle:
                handle.write(results.model_dump_json(indent=2))
            emit({"status": "summarized", "path": str(args.out), **results.model_dump(mode="json")})
        elif args.command == "backtest":
            from procure_iq.pipelines.backtest import run_backtest
            from procure_iq.simulate.settings import BacktestSettings, load_backtest_settings

            config = load_config(args.config, args.risk_profile)
            settings = load_backtest_settings(args.settings)
            if args.eval_days is not None:
                settings = BacktestSettings.model_validate(
                    settings.model_dump() | {"evaluation_days": args.eval_days}
                )
            result = run_backtest(args.dataset, args.out, config, settings)
            emit({
                "status": result["status"], "run_id": result["run_id"],
                "path": str(args.out), "currency": result["currency"],
                "candidate_count": result["candidate_count"],
                "evaluation_start": result["evaluation_start"],
                "evaluation_end_inclusive": result["evaluation_end_inclusive"],
                "stop_loss_enforced": False, "metrics": result["metrics"],
            })
        elif args.command == "verify-backtest":
            from procure_iq.pipelines.backtest import verify_backtest

            emit(verify_backtest(args.output))
        elif args.command == "build-features":
            from procure_iq.features.settings import load_feature_settings
            from procure_iq.features.storage import build_features

            result = build_features(
                args.dataset, args.out, load_config(args.config),
                load_feature_settings(args.settings), limit_days=args.days,
            )
            emit({
                "status": result["status"], "feature_set_id": result["feature_set_id"],
                "path": str(args.out), "rows": result["rows"],
                "feature_count": result["feature_count"],
                "counts_by_split": result["counts_by_split"],
                "counts_by_lead": result["counts_by_lead"],
                "prior_year_available_rows": result["prior_year_available_rows"],
                "known_event_rows": result["known_event_rows"],
            })
        elif args.command == "verify-features":
            from procure_iq.features.storage import verify_features

            emit(verify_features(args.output, deep=args.deep))
        elif args.command == "preview-features":
            from itertools import islice
            from procure_iq.features.storage import verify_features
            from procure_iq.simulate.market import read_rows

            if args.limit <= 0:
                raise ValueError("limit must be positive")
            verify_features(args.output)
            for row in islice(read_rows(args.output / "features.csv.gz"), args.limit):
                print(json.dumps(row))
        elif args.command == "train-forecasts":
            from procure_iq.forecast.settings import load_forecast_settings
            from procure_iq.pipelines.train import train_forecasts

            result = train_forecasts(
                args.features, args.out, load_config(args.config),
                load_forecast_settings(args.settings),
                progress=lambda message: print(message, file=sys.stderr, flush=True),
            )
            emit({k: result[k] for k in (
                "status", "forecast_id", "feature_set_id", "selected_models", "counts",
                "test_prediction_rows",
            )} | {"path": str(args.out)})
        elif args.command == "verify-forecasts":
            from procure_iq.pipelines.train import verify_forecasts

            emit(verify_forecasts(args.output))
        elif args.command == "forecast-preview":
            from itertools import islice
            from procure_iq.pipelines.train import verify_forecasts
            from procure_iq.simulate.market import read_rows

            if args.limit <= 0:
                raise ValueError("limit must be positive")
            verify_forecasts(args.output)
            for row in islice(read_rows(args.output / "test_predictions.csv.gz"), args.limit):
                print(json.dumps(row))
        elif args.command == "rank-opportunities":
            from procure_iq.opportunity.settings import load_opportunity_settings
            from procure_iq.pipelines.rank import rank_opportunities
            from procure_iq.simulate.settings import load_backtest_settings

            result = rank_opportunities(
                args.dataset,args.features,args.forecasts,args.out,
                load_config(args.config,args.risk_profile),
                load_opportunity_settings(args.settings),load_backtest_settings(args.economics),
            )
            emit({k:result[k] for k in (
                "status","ranking_id","forecast_id","currency","candidate_count","qualified_count",
                "screened_out_count","qualified_count_by_type","snapshot_count",
                "snapshots_with_qualified","first_cutoff","last_cutoff",
            )} | {"path":str(args.out),"portfolio_allocated":False})
        elif args.command == "verify-ranking":
            from procure_iq.pipelines.rank import verify_ranking

            emit(verify_ranking(args.output))
        elif args.command == "ranking-preview":
            from procure_iq.pipelines.rank import preview_ranking

            rows = preview_ranking(args.output,args.limit,args.as_of)
            if not rows:
                emit({"status":"no_qualified_opportunities","as_of":str(args.as_of)})
            for row in rows:
                print(json.dumps({k:row[k] for k in (
                    "observed_at","rank","row_id","product_type","city","supplier","service_date",
                    "lead_days","evaluated_units","max_units","financed_unit_cost","sale_p50",
                    "addressable_p50","expected_incremental_profit","expected_incremental_roi",
                    "loss_weight","worst_grid_incremental_profit","risk_adjusted_roi",
                    "cancellation_share","known_event_count","pace_vs_prior_year_ratio","decision",
                )}))
        elif args.command == "evaluate-ranking":
            from procure_iq.opportunity.evaluation import evaluate_ranking

            emit(evaluate_ranking(args.ranking,args.features,args.out))
        elif args.command in ("optimize-portfolio", "budget-sweep"):
            from procure_iq.opportunity.settings import load_opportunity_settings
            from procure_iq.optimize.budget_sweep import with_budget
            from procure_iq.optimize.settings import load_optimizer_settings
            from procure_iq.pipelines.plan import run_plan, preview_plan
            from procure_iq.simulate.settings import load_backtest_settings

            config = load_config(args.config, args.risk_profile)
            if args.budget is not None:
                config = with_budget(config, args.budget)
            manifest = run_plan(
                args.ranking, args.out, config, load_opportunity_settings(args.screening),
                load_backtest_settings(args.economics), load_optimizer_settings(args.settings),
                as_of=args.as_of, budget_sweep=args.command == "budget-sweep",
                progress=lambda msg: print(msg, file=sys.stderr, flush=True),
            )
            plan = preview_plan(args.out)
            emit({k: manifest[k] for k in (
                "status", "plan_id", "ranking_id", "observed_at", "snapshot_rows", "scenario_count",
                "plan_count", "live_stop_loss_enforced",
            )} | {"path": str(args.out), "budget": plan["budget"], "solver_status": plan["solver_status"],
                 "portfolio": plan["portfolio"], "greedy": plan["greedy"]})
        elif args.command == "verify-plan":
            from procure_iq.pipelines.plan import verify_plan

            emit(verify_plan(args.output))
        elif args.command == "plan-preview":
            from procure_iq.pipelines.plan import preview_plan

            emit(preview_plan(args.output, args.budget))
        elif args.command == "evaluate-plan":
            from procure_iq.optimize.evaluation import evaluate_plan

            emit(evaluate_plan(args.plan, args.features, args.out))
        elif args.command == "generate-playbook":
            from procure_iq.playbook.settings import load_playbook_settings
            from procure_iq.playbook.storage import publish_playbook

            result = publish_playbook(args.plan,args.out,load_playbook_settings(args.settings),budget=args.budget)
            emit({k:result[k] for k in ("status","playbook_id","plan_id","budget","currency",
                                       "positions","hotel_alternatives","execution_authorized")}
                 | {"path":str(args.out),"json":str(args.out/"playbook.json"),
                    "pdf":str(args.out/"playbook.pdf")})
        elif args.command == "verify-playbook":
            from procure_iq.playbook.storage import verify_playbook

            emit(verify_playbook(args.output,args.plan))
        elif args.command == "live-replay":
            from procure_iq.opportunity.settings import load_opportunity_settings
            from procure_iq.optimize.budget_sweep import with_budget
            from procure_iq.optimize.settings import load_optimizer_settings
            from procure_iq.pipelines.replay import run_live_replay
            from procure_iq.simulate.replay_settings import load_replay_settings
            from procure_iq.simulate.settings import load_backtest_settings

            config = load_config(args.config, args.risk_profile)
            if args.budget is not None:
                config = with_budget(config, args.budget)
            manifest = run_live_replay(
                args.ranking, args.features, args.out, config,
                load_opportunity_settings(args.screening), load_backtest_settings(args.economics),
                load_optimizer_settings(args.optimizer), load_replay_settings(args.settings),
                start=args.start, days=args.days, policy=args.policy,
                progress=lambda message: print(message, file=sys.stderr, flush=True),
            )
            emit({"status":manifest["status"], "replay_id":manifest["replay_id"],
                  "path":str(args.out), **manifest["summary"]})
        elif args.command == "verify-replay":
            from procure_iq.pipelines.replay import verify_replay

            emit(verify_replay(args.output, args.ranking, args.features))
        elif args.command == "build-explanations":
            from procure_iq.explain.artifact import calculate, publish

            if args.out.exists() and not args.replace:
                raise ValueError("explanation file already exists; choose --out or explicitly --replace")
            if args.as_of is not None and args.row_id:
                raise ValueError("choose --as-of or --row-id, not both")
            doc = calculate(args.ranking, args.features, args.forecasts, requested=args.row_id or (),
                            as_of=args.as_of, trust=args.trust_local_artifact)
            publish(args.out, doc, args.replace)
            emit({"status":"completed", "explanation_id":doc["explanation_id"],
                  "rows":len(doc["rows"]), "row_ids":[r["row_id"] for r in doc["rows"]],
                  "path":str(args.out), "execution_authorized":False})
        elif args.command == "verify-explanations":
            from procure_iq.explain.artifact import ranking_rows, verify_payload, calculate

            manifest, rows = ranking_rows(args.ranking)
            ident, entries = verify_payload(args.output, manifest, rows)
            if args.deep:
                recomputed = calculate(args.ranking, args.features, args.forecasts,
                                       requested=list(entries), trust=args.trust_local_artifact)
                if recomputed["explanation_id"] != ident:
                    raise ValueError("independent explanation recomputation differs")
            emit({"status":"verified", "explanation_id":ident, "rows":len(entries),
                  "deep_verified":args.deep, "execution_authorized":False})
        elif args.command in ("explain-opportunity", "explain-plan"):
            from procure_iq.api.service import ArtifactService, ServiceError

            svc = ArtifactService(Path("."))
            try:
                result = (svc.opportunity_explanation(args.row_id) if args.command == "explain-opportunity"
                          else svc.plan(args.run_id).explanation)
                emit(result.model_dump(mode="json"))
            except ServiceError as exc:
                raise ValueError(exc.message) from exc
        elif args.command == "init-access":
            from procure_iq.api.access import init_access
            if not args.directory.resolve().is_relative_to(Path(".private").resolve()):
                raise ValueError("credential directory must be inside the ignored .private directory")
            emit(init_access(args.directory))
        elif args.command == "serve-live":
            from procure_iq.agents.live_feed.contracts import load_settings
            from procure_iq.agents.live_feed.launcher import launch

            settings = load_settings(args.settings)
            cities = list(settings.cities) if args.all_cities else (args.city or ["Bengaluru"])
            if (len(set(cities)) != len(cities) or any(c not in settings.cities for c in cities)
                    or len(set(args.providers)) != len(args.providers)):
                raise ValueError("select unique configured cities and providers")
            if "weather" in args.providers and not args.weather_mode:
                raise ValueError("select --weather-mode demo (non-commercial) or commercial")
            if not 15 <= args.interval_minutes <= 1440 or not 1 <= args.port <= 65535:
                raise ValueError("poll interval must be 15..1440 minutes; port must be 1..65535")
            if args.secure:
                from procure_iq.api.access import Access
                import os
                Access("required",Path(os.getenv("PROCURE_IQ_ACCESS_FILE",".private/access.json")))
                return launch(cities,args.providers,args.weather_mode,args.interval_minutes,
                              args.port,args.settings,secure=True)
            return launch(cities, args.providers, args.weather_mode, args.interval_minutes,
                          args.port, args.settings)
        elif args.command in ("verify-live-feed","backup-live-feed"):
            import sqlite3
            from procure_iq.agents.live_feed.store import DB_RELATIVE, verify_history
            from procure_iq.agents.live_feed.backup import backup

            try:
                emit(verify_history(args.path) if args.command=="verify-live-feed"
                     else backup(DB_RELATIVE,args.out))
            except sqlite3.Error as exc:
                raise ValueError("live feed database integrity failure") from exc
        elif args.command in ("fetch-live-events","live-feed-status"):
            import time
            import sqlite3
            from procure_iq.agents.live_feed.contracts import load_settings
            from procure_iq.agents.live_feed.ingest import poll
            from procure_iq.agents.live_feed.store import DB_RELATIVE, latest

            settings = load_settings(args.settings)
            try:
                if args.command == "live-feed-status":
                    emit(latest(DB_RELATIVE,settings,city=args.city,provider=args.provider,
                                limit=args.limit).model_dump(mode="json"))
                else:
                    if args.interval_minutes is not None and not 15<=args.interval_minutes<=1440:
                        raise ValueError("poll interval must be 15..1440 minutes")
                    while True:
                        batches=poll(DB_RELATIVE,settings,args.city or list(settings.cities),
                                     args.providers,args.weather_mode)
                        complete=all(b["status"]=="ok" for b in batches)
                        emit({"status":"completed" if complete else "incomplete",
                              "batches":batches,"forecasts_modified":False,"execution_authorized":False})
                        if args.interval_minutes is None:
                            return 0 if complete else 2
                        time.sleep(args.interval_minutes*60)
            except sqlite3.Error as exc:
                raise ValueError("live feed database unavailable or invalid") from exc
            except KeyboardInterrupt:
                return 0
        elif args.command == "scout-events":
            from procure_iq.agents.event_scout.contracts import load_settings
            from procure_iq.agents.event_scout.storage import publish

            result = publish(args.dataset, args.ranking, args.out, load_settings(args.settings), args.notices)
            emit({k:result[k] for k in ("status","scout_id","ranking_id","dataset_id",
                                        "execution_authorized","forecasts_modified","summary")}
                 | {"path":str(args.out)})
        elif args.command == "verify-event-scout":
            from procure_iq.agents.event_scout.storage import verify

            emit(verify(args.output,args.dataset,args.ranking)[0])
        elif args.command == "event-preview":
            from procure_iq.agents.event_scout.storage import preview

            emit(preview(args.output,args.dataset,args.ranking,args.as_of))
        elif args.command == "replay-preview":
            from procure_iq.data.simulator.stream import replay_stream

            for row in replay_stream(
                args.dataset, since=args.since, until=args.until, limit=args.limit,
            ):
                print(json.dumps(row))
    except (OSError, ValueError, KeyError, InvalidOperation, yaml.YAMLError) as exc:
        print(f"Command rejected: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
