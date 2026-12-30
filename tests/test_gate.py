import asyncio
import threading
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from bassoon.engine import OriginGate
from bassoon.network import Response


class GateTests(unittest.TestCase):
    def test_first_request_has_no_delay_on_a_new_machine(self):
        class Fetcher:
            async def fetch(self, url):
                return Response(url, 200, {}, b"ok")
        async def run():
            gate = OriginGate(3600, 1, threading.Event())
            return await asyncio.wait_for(gate.fetch(Fetcher(), "https://example.com/"), .1)
        with patch("bassoon.engine.time", SimpleNamespace(monotonic=lambda: 100)):
            self.assertEqual(asyncio.run(run()).body, b"ok")


