from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from contextlib import closing
import tempfile
import unittest

from procure_iq.agents.live_feed.backup import backup
from procure_iq.agents.live_feed.store import append_batch, verify_history


class LiveBackupTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source=Path(folder.name)/"live.sqlite3"
        self.dest=Path(folder.name)/"backup.sqlite3"
        append_batch(self.source,"weather","Bengaluru",datetime.now(timezone.utc),"skipped",
                     error="fixture no provider request",weather_mode="demo")

    def test_backup_verified_and_source_unchanged(self):
        before=self.source.read_bytes()
        receipt=backup(self.source,self.dest)
        self.assertEqual(receipt["status"],"backup_verified")
        self.assertEqual(verify_history(self.source),verify_history(self.dest))
        self.assertEqual(self.source.read_bytes(),before)

    def test_no_overwrite_or_source_replacement(self):
        backup(self.source,self.dest)
        for target in (self.dest,self.source):
            with self.assertRaises(FileExistsError):
                backup(self.source,target)

    def test_corrupt_source_does_not_publish(self):
        with closing(sqlite3.connect(self.source)) as conn, conn:
            conn.execute("UPDATE batches SET digest='tampered'")
        with self.assertRaises(ValueError):
            backup(self.source,self.dest)
        self.assertFalse(self.dest.exists())
