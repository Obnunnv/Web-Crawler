import tempfile
import unittest
from pathlib import Path
from bassoon.identity import Identity, Denied
from bassoon.storage import Store

PW = "a long test password"


class PrivilegeTests(unittest.TestCase):
    def test_limited_user_admin_cannot_reset_administrator(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            identity = Identity(store)
            admin = identity.bootstrap("admin", PW)
            role = identity.save_role(admin["id"], "Help desk", ["admin.users"])
            helper = identity.create_user(admin["id"], "helper", PW, role)
            with self.assertRaises(Denied):
                identity.update_user(helper["id"], admin["id"], password="another long password")
            store.close()

