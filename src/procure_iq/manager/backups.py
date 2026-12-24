"""Verified portable snapshots of the simulated manager ledger.

SQLite's online backup API copies committed state including WAL contents.
No HTTP backup/restore endpoint; credentials and event DB are not copied.
"""
from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import sqlite3
import tempfile
import time

from .ledger import Ledger

TABLES = {"lots","journal","buying_plans","buying_approvals"}
TRIGGERS = {f"{table}_no_{action}" for table in ("journal","buying_plans","buying_approvals")
            for action in ("update","delete")}


def inspect_backup(path: Path):
    """Check SQLite structure and journal against a read-only snapshot."""
    path=Path(path).resolve()
    if not path.is_file():
        raise ValueError("Ledger backup does not exist.")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=8)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("PRAGMA user_version").fetchone()[0]!=1:
            raise ValueError("Unsupported ledger backup schema.")
        if [r[0] for r in db.execute("PRAGMA integrity_check")]!=["ok"]:
            raise ValueError("SQLite integrity check failed.")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Ledger foreign key check failed.")
        objects={(r[0],r[1]) for r in db.execute("SELECT name,type FROM sqlite_master")}
        if not ({(n,"table") for n in TABLES}|{(n,"trigger") for n in TRIGGERS})<=objects:
            raise ValueError("Required ledger tables or append-only triggers are missing.")
        return Ledger(path).verify_journal(snapshot=db)


def snapshot_ledger(source: Path, destination: Path):
    """Publish a verified standalone file without replacing existing files."""
    source,dest=Path(source).resolve(),Path(destination).absolute()
    if dest.exists() or dest.is_symlink() or source==dest.resolve():
        raise ValueError("Backup destination already exists; choose a new filename.")
    if not source.is_file():
        raise ValueError("Ledger does not exist; initialize the application first.")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".snapshot-",dir=dest.parent) as tmp:
        candidate=Path(tmp)/"ledger.sqlite3"
        deadline=time.monotonic()+30
        def progress(_status,_remaining,_total):
            if time.monotonic()>deadline:
                raise TimeoutError("Ledger snapshot timed out; retry at low activity.")
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=8)) as src, closing(sqlite3.connect(candidate)) as target:
            src.backup(target,pages=128,progress=progress,sleep=.05)
            target.execute("PRAGMA journal_mode=DELETE")
        verified=inspect_backup(candidate)
        os.chmod(candidate,0o600)
        h=sha256()
        with candidate.open("rb+") as f:
            for chunk in iter(lambda:f.read(1<<20),b""):h.update(chunk)
            os.fsync(f.fileno())
        # A hard link publishes complete bytes, atomically failing if destination
        # appeared in the meantime. Same-volume staging avoids cross-device moves.
        try:os.link(candidate,dest)
        except FileExistsError:raise ValueError("Backup destination already exists.") from None
        return verified|{"status":"backup_verified","sha256":h.hexdigest(),"bytes":dest.stat().st_size,
                         "credentials_included":False,"provider_cache_included":False}
