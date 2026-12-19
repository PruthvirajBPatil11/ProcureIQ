"""Portable wrapper around the shared dataset pipeline."""
import sys

from procure_iq.core.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["generate-world", *sys.argv[1:]]))
