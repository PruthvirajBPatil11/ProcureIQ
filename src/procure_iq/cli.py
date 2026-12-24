"""Local operational commands; no legacy forecasting, ranking or replay CLI."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time

from procure_iq.manager.ledger import Ledger, LedgerError
from procure_iq.manager.backups import snapshot_ledger, inspect_backup
from procure_iq.agents.live_feed.contracts import load_settings
from procure_iq.agents.live_feed.credentials import provider_credentials
from procure_iq.agents.live_feed.ingest import poll
from procure_iq.agents.live_feed.store import DB_RELATIVE

ROOT = Path(os.getenv("PROCURE_IQ_ROOT", ".")).resolve()

def state_directory(root):
    return Path(os.environ.get("PROCURE_IQ_STATE_DIR",str(root/"data"/"manager"))).resolve()


def import_ledger(source, destination):
    """Copy through SQLite backup and verify before atomic installation. No overwrite."""
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_file() or source == destination:
        raise ValueError("Supply a separate verified V2 SQLite backup.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Starting the API creates an empty ledger. Refuse to overwrite any journal history.
    if destination.exists() and Ledger(destination).verify_journal()["journal_entries"]:
        raise ValueError("Destination already contains transactions; refusing to overwrite.")
    # CLI documented as offline only, with app stopped; no concurrent import writes.
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        copied=Path(tmp)/"import.sqlite3"
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as src, closing(sqlite3.connect(copied)) as target:
            if src.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                raise ValueError("Source integrity check failed.")
            tables={r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"lots","journal","buying_plans","buying_approvals"} <= tables:
                raise ValueError("Source is not a manager ledger.")
            src.backup(target)
        check=inspect_backup(copied)
        # Ensure the backup is consolidated and no sidecar state remains.
        with closing(sqlite3.connect(copied)) as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute("PRAGMA journal_mode=DELETE")
        for suffix in ("-wal","-shm"):
            if Path(str(destination)+suffix).exists():
                raise ValueError("Destination appears active; stop the API before importing.")
        os.replace(copied,destination)
        return check


def main():
    parser=argparse.ArgumentParser(description="ProcureIQ manager operations")
    subs=parser.add_subparsers(dest="action",required=True)
    subs.add_parser("credentials", help="Show the local planner login")
    subs.add_parser("verify", help="Verify the manager journal")
    backup=subs.add_parser("backup-ledger",help="Verified online SQLite snapshot; no credentials")
    backup.add_argument("destination",type=Path)
    check=subs.add_parser("verify-backup",help="Verify a standalone snapshot without writing to it")
    check.add_argument("source",type=Path)
    imp=subs.add_parser("import-ledger",help="Offline import of verified V2 ledger into empty state")
    imp.add_argument("source",type=Path)
    fetch=subs.add_parser("events",help="Collect PredictHQ events for all 15 markets")
    fetch.add_argument("--once",action="store_true")
    args=parser.parse_args()
    state=state_directory(ROOT)
    if args.action=="credentials":
        data=json.loads((state/"access"/"credentials.json").read_text())
        print("Username: planner\nPassword: "+data["planner"])
    elif args.action=="verify":
        print(json.dumps(Ledger(state/"ledger.sqlite3").verify_journal(),indent=2))
    elif args.action=="backup-ledger":
        print(json.dumps(snapshot_ledger(state/"ledger.sqlite3",args.destination),indent=2))
    elif args.action=="verify-backup":
        print(json.dumps(inspect_backup(args.source),indent=2))
    elif args.action=="import-ledger":
        print(json.dumps(import_ledger(args.source,state/"ledger.sqlite3"),indent=2))
    else:
        settings=load_settings(ROOT/"configs"/"live_events.yaml")
        path=Path(os.getenv("PROCURE_IQ_EVENTS_DB",str(ROOT/DB_RELATIVE)))
        credentials=provider_credentials()
        if not credentials.get("PREDICTHQ_TOKEN","").strip():
            print("PredictHQ token not set. Calendar and seasonality remain available. Add token and recreate worker.",flush=True)
            if args.once:return
            while True:time.sleep(3600)
        while True:
            try:
                results=poll(path,settings,list(settings.cities),environ=credentials)
                print(json.dumps({"batches":results,"execution_authorized":False},ensure_ascii=False),flush=True)
            except (OSError,ValueError,sqlite3.Error):
                print("Event collection failed; existing snapshots remain available.",flush=True)
            if args.once:return
            time.sleep(6*60*60)


if __name__=="__main__":
    main()
