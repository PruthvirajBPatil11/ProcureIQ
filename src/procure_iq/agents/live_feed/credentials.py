"""Read only provider credentials from the project-root .env; no code evaluation."""

from collections.abc import Mapping
import os
from pathlib import Path


KEYS = ("PREDICTHQ_TOKEN", "OPEN_METEO_API_KEY")
MAX_FILE_BYTES = 65536


def provider_credentials(path: Path = Path(".env"), environ: Mapping[str, str] | None = None):
    """Process environment takes precedence, including deliberately empty values.

    Read a small UTF-8/UTF-8-BOM file of KEY=value lines without changing os.environ.
    Only provider keys are recognized. No substitution, shell syntax or inline comments.
    """
    environment = os.environ if environ is None else environ
    result = {key: environment[key] for key in KEYS if key in environment}
    if len(result) == len(KEYS):
        return result
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
    except FileNotFoundError:
        return result
    except OSError:
        raise ValueError("Unable to read local provider .env") from None
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("Local provider .env exceeds size limit")
    try:
        lines = raw.decode("utf-8-sig").splitlines()
    except UnicodeError:
        raise ValueError("Local provider .env must be UTF-8") from None
    seen = set()
    for line in lines:
        key, sep, value = line.strip().partition("=")
        key = key.strip()
        if not sep or key not in KEYS or key in environment:
            continue
        if key in seen:
            raise ValueError("Duplicate provider credential in local .env")
        seen.add(key)
        value = value.strip()
        if value.startswith(('"', "'")):
            if len(value) < 2 or value[-1] != value[0]:
                raise ValueError("Unmatched quote in local provider .env")
            value = value[1:-1]
        result[key] = value
    return result
