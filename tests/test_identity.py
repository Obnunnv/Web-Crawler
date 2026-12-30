import tempfile
import unittest
from pathlib import Path
from bassoon.identity import Identity, Denied
from bassoon.storage import Store

PASSWORD = "correct horse battery staple"


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.tmp.name) / "db.sqlite"))
        self.identity = Identity(self.store)
        self.admin = self.identity.bootstrap("admin", PASSWORD)
        self.user = self.identity.create_user(self.admin["id"], "alice", PASSWORD, "operator")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_passwords_and_sessions_are_not_stored_as_plaintext(self):
        token, actor = self.identity.login("alice", PASSWORD, "127.0.0.1")
        self.assertEqual(self.identity.session(token)["id"], actor["id"])
        row = self.store.db.execute("SELECT password_hash FROM users WHERE id=?", (actor["id"],)).fetchone()
        self.assertNotIn(PASSWORD, row[0])
        self.assertNotIn(token, str(self.store.db.execute("SELECT * FROM sessions").fetchall()))
        self.identity.logout(token)
        self.assertIsNone(self.identity.session(token))

    def test_operator_cannot_create_users_or_grant_roles(self):
        with self.assertRaises(Denied):
            self.identity.create_user(self.user["id"], "eve", PASSWORD, "admin")

    def test_disabled_user_loses_existing_sessions(self):
        token, _ = self.identity.login("alice", PASSWORD, "127.0.0.1")
        self.identity.update_user(self.admin["id"], self.user["id"], active=False)
        self.assertIsNone(self.identity.session(token))

    def test_last_admin_cannot_be_disabled(self):
        with self.assertRaises(ValueError):
            self.identity.update_user(self.admin["id"], self.admin["id"], active=False)

    def test_login_is_rate_limited(self):
        for _ in range(10):
            with self.assertRaises(Denied):
                self.identity.login("alice", "incorrect password", "127.0.0.1")
        with self.assertRaises(Denied):
            self.identity.login("alice", PASSWORD, "127.0.0.1")

