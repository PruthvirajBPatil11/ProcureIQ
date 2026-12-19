"""Local pilot credentials: generated high-entropy keys, no default passwords."""

import base64
import binascii
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile

ROLES = ("viewer", "planner")
TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")
HASH = re.compile(r"^[a-f0-9]{64}$")


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def write_file(path, payload, mode):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")


def init_access(directory: Path):
    """Create separate private one-time credential and verifier files; never print keys."""
    if directory.exists():
        raise FileExistsError("access directory already exists; use a new directory for rotation")
    directory.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".access-", dir=directory.parent))
    try:
        keys = {role: secrets.token_urlsafe(32) for role in ROLES}
        write_file(tmp/"credentials.json", keys, 0o600)
        # High-entropy verifiers are not usable HTTP credentials. Make the digest
        # file readable by a nonroot container when explicitly mounted.
        write_file(tmp/"access.json", {"schema_version": 1,
                   "sha256": {role:digest(key) for role,key in keys.items()}}, 0o644)
        tmp.rename(directory)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)
    return {"status":"created", "roles":list(ROLES), "credentials_file":str(directory/"credentials.json"),
            "verifier_file":str(directory/"access.json"), "execution_authorized":False}


class Access:
    def __init__(self, mode, path=None):
        if mode not in ("local","required"):
            raise ValueError("invalid API access mode; choose local or required")
        self.mode = mode
        self.hashes = {}
        if mode == "required":
            try:
                with Path(path).open("rb") as handle:
                    raw = handle.read(8193)
                if len(raw) > 8192:
                    raise ValueError
                doc = json.loads(raw)
                if (set(doc) != {"schema_version","sha256"} or doc["schema_version"] != 1
                        or set(doc["sha256"]) != set(ROLES)
                        or any(not isinstance(v,str) or not HASH.fullmatch(v) for v in doc["sha256"].values())
                        or len(set(doc["sha256"].values())) != len(ROLES)):
                    raise ValueError
                self.hashes = doc["sha256"]
            except (OSError, ValueError, TypeError, KeyError):
                raise ValueError("required API credential verifier missing or invalid; run init-access") from None

    def authenticate(self, header):
        if self.mode == "local":
            return "local"
        if not header or len(header)>256:
            return None
        try:
            scheme, encoded = header.split(" ",1)
            if scheme.lower() != "basic":
                return None
            user, key = base64.b64decode(encoded, validate=True).decode("ascii").split(":",1)
            if not TOKEN.fullmatch(key):
                return None
            expected = self.hashes.get(user, "0"*64)
            matched = hmac.compare_digest(digest(key),expected)
            return user if matched and user in ROLES else None
        except (ValueError, UnicodeError, binascii.Error):
            return None
