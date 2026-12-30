import tempfile
import unittest
from pathlib import Path
from bassoon.identity import Identity
from bassoon.service import CrawlService
from bassoon.storage import Store
from bassoon.workspace import Workspace, NotFound

PW = "correct horse battery staple"


class RetentionTests(unittest.TestCase):
    def test_only_owner_can_delete_and_fts_is_cleaned(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            identity = Identity(store)
            admin = identity.bootstrap("admin", PW)
            alice = identity.create_user(admin["id"], "alice", PW)
            bob = identity.create_user(admin["id"], "bob", PW)
            service = CrawlService(store)
            ws = Workspace(service, identity)
            job = ws.create(alice["id"], {"seeds": ["https://example.com/"]})
            store.save_page(job, "https://example.com/", {"text": "cedar"})
            ws.share(alice["id"], job, bob["id"], "run")
            with self.assertRaises(NotFound):
                ws.delete(bob["id"], job)
            ws.delete(alice["id"], job)
            with self.assertRaises(NotFound):
                ws.get(alice["id"], job)
            self.assertEqual(store.db.execute("SELECT count(*) FROM pages_fts WHERE pages_fts MATCH 'cedar'").fetchone()[0], 0)
            service.close()
            store.close()

    def test_owner_job_quota_applies_to_revisits(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            identity = Identity(store)
            admin = identity.bootstrap("admin", PW)
            service = CrawlService(store)
            limits = service.read_limits() | {"max_jobs_per_user": 1}
            service.configure_limits(limits)
            ws = Workspace(service, identity)
            job = ws.create(admin["id"], {"seeds": ["https://example.com/"]})
            with self.assertRaises(ValueError):
                ws.revisit(admin["id"], job)
            service.close()
            store.close()

