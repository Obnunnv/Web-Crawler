import asyncio
import threading
import unittest
from bassoon.engine import SharedGate
from bassoon.network import Response


class SharedGateTests(unittest.TestCase):
    def test_jobs_share_global_and_origin_slots(self):
        gate = SharedGate(max_requests=1)
        lock = threading.Lock()
        state = {"active": 0, "peak": 0}
        class Fetcher:
            async def fetch(self, url):
                with lock:
                    state["active"] += 1
                    state["peak"] = max(state["peak"], state["active"])
                await asyncio.sleep(.03)
                with lock:
                    state["active"] -= 1
                return Response(url, 200, {}, b"ok")
        errors = []
        def run():
            try:
                asyncio.run(gate.fetch(Fetcher(), "https://example.com/", 0, 2, threading.Event()))
            except Exception as exc:
                errors.append(exc)
        threads = [threading.Thread(target=run) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=3)
        self.assertFalse(errors)
        self.assertTrue(all(not t.is_alive() for t in threads))
        self.assertEqual(state["peak"], 1)
        self.assertEqual(gate.active, 0)

