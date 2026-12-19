"""Local SQLite backup using the database engine, with verification and no overwrite."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile

from procure_iq.agents.live_feed.store import open_db, verify_history


def backup(source: Path, destination: Path):
    if not source.is_file():
        raise FileNotFoundError("live feed database not created")
    if destination.exists() or source.resolve() == destination.resolve():
        raise FileExistsError("backup destination already exists; choose a new file")
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".backup-", suffix=".sqlite3", dir=destination.parent)
    os.close(fd)
    temp = Path(name)
    try:
        with closing(open_db(source,read_only=True)) as src, closing(sqlite3.connect(temp)) as dst:
            src.backup(dst)
        receipt = verify_history(temp)
        if destination.exists():
            raise FileExistsError("backup destination already exists")
        os.replace(temp,destination)
        return receipt | {"status":"backup_verified","path":str(destination)}
    finally:
        temp.unlink(missing_ok=True)
