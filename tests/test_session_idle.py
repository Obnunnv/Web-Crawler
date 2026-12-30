import tempfile
import time
import unittest
from pathlib import Path
from bassoon.identity import Identity
from bassoon.storage import Store


class SessionIdleTests(unittest.TestCase):
    def test_passive_polling_does_not_extend_idle_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            identity = Identity(store, idle_seconds=60)
            identity.bootstrap("admin", "correct horse battery staple")
            token, _ = identity.login("admin", "correct horse battery staple", "local")
            with store.lock, store.db:
                store.db.execute("UPDATE sessions SET last_seen=?", (time.time() - 61,))
            self.assertIsNone(identity.session(token, touch=False))
            store.close()

