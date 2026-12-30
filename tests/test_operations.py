import tempfile
import unittest
from pathlib import Path
from bassoon.identity import Identity, Denied
from bassoon.service import CrawlService
from bassoon.storage import Store
from bassoon.workspace import Workspace


class OperationsTests(unittest.TestCase):
    def test_operational_events_are_admin_only_and_contain_no_crawl_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            identity = Identity(store)
            admin = identity.bootstrap("admin", "correct horse battery staple")
            user = identity.create_user(admin["id"], "alice", "correct horse battery staple")
            service = CrawlService(store)
            ws = Workspace(service, identity)
            with self.assertRaises(Denied):
                ws.operations(user["id"])
            events = ws.operations(admin["id"])
            self.assertEqual(events[0]["event"], "service.started")
            self.assertNotIn("password", str(events))
            service.close()
            store.close()

