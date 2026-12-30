import asyncio
import tempfile
import threading
import time
import unittest
from pathlib import Path
from bassoon.service import CrawlService
from bassoon.identity import Identity
from bassoon.storage import Store


class ConcurrencyTests(unittest.TestCase):
    def test_independent_jobs_run_concurrently_and_obey_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            entered = set()
            lock = threading.Lock()
            class Worker:
                async def run(self, job, config, stop):
                    with lock:
                        entered.add(job)
                    while not stop.is_set():
                        await asyncio.sleep(.01)
                    store.set_status(job, "paused")
            identity = Identity(store)
            admin = identity.bootstrap("admin", "a long test password")
            users = [identity.create_user(admin["id"], name, "a long test password")["id"]
                     for name in ("alice", "bob", "charlie")]
            service = CrawlService(store, worker_factory=lambda: Worker(), max_active=2, max_per_user=1)
            a = service.create({"seeds": ["https://a.example/"]}, users[0])
            b = service.create({"seeds": ["https://b.example/"]}, users[1])
            c = service.create({"seeds": ["https://c.example/"]}, users[2])
            try:
                service.start(a)
                service.start(b)
                deadline = time.monotonic() + 2
                while len(entered) < 2 and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertEqual(entered, {a, b})
                with self.assertRaises(ValueError):
                    service.start(c)
                service.pause(a)
            finally:
                service.close()
                store.close()


