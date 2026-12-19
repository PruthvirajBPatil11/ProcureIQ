
"""Phase 0's configuration validation entrypoint."""

import argparse
import json
import sys
from collections.abc import Sequence

from pydantic import ValidationError
import yaml

from .config import load_config


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="procure-iq")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate-config", help="validate configuration and policy")
    validate.add_argument("--config", default="configs/default.yaml")
    validate.add_argument("--risk-profile")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config, args.risk_profile)
    except (OSError, ValueError, ValidationError, yaml.YAMLError) as exc:
        print(f"Configuration rejected: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({
        "status": "valid",
        "phase": config.project.phase,
        "currency": config.budget.currency,
        "budget": str(config.budget.amount),
        "stop_loss_target": str(config.stop_loss_amount),
        "config_hash": config.fingerprint,
        "note": "Configuration validated; models and optimizer are not implemented yet.",
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
