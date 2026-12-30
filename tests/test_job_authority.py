import tempfile
import unittest
from pathlib import Path
from bassoon.identity import Identity
from bassoon.service import CrawlService
from bassoon.storage import Store
from bassoon.workspace import Workspace


class JobAuthorityTests(unittest.TestCase):
    def test_disabled_owner_cannot_start_a_paused_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            identity = Identity(store)
            admin = identity.bootstrap("admin", "correct horse battery staple")
            user = identity.create_user(admin["id"], "alice", "correct horse battery staple")
            service = CrawlService(store)
            ws = Workspace(service, identity)
            job = ws.create(user["id"], {"seeds": ["https://example.com/"]})
            identity.update_user(admin["id"], user["id"], active=False)
            try:
                with self.assertRaises(ValueError):
                    service.start(job)
            finally:
                service.close()
                store.close()

