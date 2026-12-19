"""Convenience entry point for the same validated CLI pipeline."""
import sys

from procure_iq.core.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["generate-playbook", *sys.argv[1:]]))
