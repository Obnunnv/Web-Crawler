import sqlite3
import tempfile
import unittest
from pathlib import Path
from bassoon.identity import Identity
from bassoon.service import CrawlService
from bassoon.storage import Store
from bassoon.workspace import Workspace


class MigrationTests(unittest.TestCase):
    def test_legacy_crawls_remain_private_until_explicit_adoption(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "old.sqlite")
            db = sqlite3.connect(path)
            db.executescript("""
                CREATE TABLE crawls(id TEXT PRIMARY KEY, config TEXT, status TEXT, created REAL, updated REAL);
                CREATE TABLE frontier(state TEXT, token TEXT, lease REAL);
                CREATE TABLE pages(id INTEGER PRIMARY KEY, crawl TEXT, url TEXT, fingerprint TEXT, fetched REAL);
                CREATE TABLE observations(url TEXT PRIMARY KEY, fingerprint TEXT);
                INSERT INTO crawls VALUES('old','{}','completed',1,1);
                INSERT INTO pages VALUES(1,'old','https://example.com/','abc',1);
                INSERT INTO observations VALUES('https://example.com/','abc');
                PRAGMA user_version=1;
            """)
            db.close()
            store = Store(path)
            identity = Identity(store)
            admin = identity.bootstrap("admin", "a long test password")
            service = CrawlService(store)
            ws = Workspace(service, identity)
            self.assertEqual(ws.list(admin["id"]), [])
            self.assertEqual(identity.adopt_legacy(admin["id"], admin["id"]), 1)
            self.assertEqual(ws.get(admin["id"], "old")["owner_id"], admin["id"])
            store.close()


