import tempfile
import unittest
from pathlib import Path
from bassoon.identity import Identity, Denied
from bassoon.service import CrawlService
from bassoon.storage import Store
from bassoon.workspace import Workspace


class IntegrationPolicyTests(unittest.TestCase):
    def test_private_crawls_require_both_deployment_and_admin_enablement(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            identity = Identity(store)
            admin = identity.bootstrap("admin", "correct horse battery staple")
            service = CrawlService(store)
            ws = Workspace(service, identity, allow_private=True)
            config = {"seeds": ["http://localhost/"], "allow_private": True}
            with self.assertRaises(Denied):
                ws.create(admin["id"], config)
            ws.configure_integrations(admin["id"], {"private": True, "browser": False})
            self.assertTrue(ws.create(admin["id"], config))
            service.close()
            store.close()

    def test_admin_cannot_enable_integration_blocked_by_deployment(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            identity = Identity(store)
            admin = identity.bootstrap("admin", "correct horse battery staple")
            service = CrawlService(store)
            ws = Workspace(service, identity)
            with self.assertRaises(Denied):
                ws.configure_integrations(admin["id"], {"private": True, "browser": False})
            service.close()
            store.close()

