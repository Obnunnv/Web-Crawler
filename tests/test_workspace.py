import tempfile
import unittest
from pathlib import Path
from bassoon.identity import Identity, Denied
from bassoon.service import CrawlService
from bassoon.storage import Store
from bassoon.workspace import Workspace, NotFound

PASSWORD = "correct horse battery staple"


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.tmp.name) / "db.sqlite"))
        self.identity = Identity(self.store)
        self.admin = self.identity.bootstrap("admin", PASSWORD)
        self.alice = self.identity.create_user(self.admin["id"], "alice", PASSWORD)
        self.bob = self.identity.create_user(self.admin["id"], "bob", PASSWORD)
        self.service = CrawlService(self.store)
        self.ws = Workspace(self.service, self.identity)
        self.job = self.ws.create(self.alice["id"], {"seeds": ["https://example.com/"]})

    def tearDown(self):
        self.service.close()
        self.store.close()
        self.tmp.cleanup()

    def test_other_operator_and_admin_cannot_read_or_revisit(self):
        for actor in (self.bob["id"], self.admin["id"]):
            self.assertEqual(self.ws.list(actor), [])
            with self.assertRaises(NotFound):
                self.ws.get(actor, self.job)
            with self.assertRaises(NotFound):
                self.ws.revisit(actor, self.job)

    def test_explicit_sharing_controls_read_and_run(self):
        self.ws.share(self.alice["id"], self.job, self.bob["id"], "read")
        self.assertEqual(self.ws.get(self.bob["id"], self.job)["id"], self.job)
        with self.assertRaises(NotFound):
            self.ws.get(self.bob["id"], self.job, "run")
        self.ws.share(self.alice["id"], self.job, self.bob["id"], "run")
        self.ws.get(self.bob["id"], self.job, "run")
        self.ws.share(self.alice["id"], self.job, self.bob["id"], None)
        with self.assertRaises(NotFound):
            self.ws.get(self.bob["id"], self.job)

    def test_fingerprints_are_scoped_to_owner(self):
        other = self.ws.create(self.bob["id"], {"seeds": ["https://example.com/"]})
        self.store.save_page(self.job, "https://example.com/", {"text": "private"})
        self.store.save_page(other, "https://example.com/", {"text": "private"})
        self.assertEqual(self.store.pages(other)[0]["change"], "new")

    def test_private_network_requires_deployment_opt_in_and_permission(self):
        with self.assertRaises(Denied):
            self.ws.create(self.alice["id"], {"seeds": ["http://localhost/"], "allow_private": True})
        with self.assertRaises(Denied):
            self.ws.create(self.admin["id"], {"seeds": ["http://localhost/"], "allow_private": True})

