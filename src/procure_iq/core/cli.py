"""Configuration validation, dataset generation, local calibration and offline replay."""

import argparse
from collections.abc import Sequence
from datetime import datetime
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
    args = parser.parse_args(argv)
    try:
        if args.command == "validate-config":
            config = load_config(args.config, args.risk_profile)
            emit({
                "status": "valid", "phase": config.project.phase,
                "currency": config.budget.currency, "budget": str(config.budget.amount),
                "stop_loss_target": str(config.stop_loss_amount),
                "config_hash": config.fingerprint,
                "note": "Configuration validated; models and optimizer are not implemented yet.",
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
        elif args.command == "replay-preview":
            from procure_iq.data.simulator.stream import replay_stream

            for row in replay_stream(
                args.dataset, since=args.since, until=args.until, limit=args.limit,
            ):
                print(json.dumps(row))
    except (OSError, ValueError, KeyError, yaml.YAMLError) as exc:
        print(f"Command rejected: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
