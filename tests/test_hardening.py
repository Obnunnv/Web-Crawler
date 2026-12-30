import unittest
from bassoon.engine import CrawlConfig
from bassoon.network import public_address
from bassoon.retry import retry_delay


class HardeningTests(unittest.TestCase):
    def test_transition_addresses_are_blocked(self):
        for ip in ["64:ff9b::7f00:1", "2002:7f00:1::", "2001::1"]:
            self.assertFalse(public_address(ip), ip)

    def test_user_agent_cannot_be_overridden_in_extra_headers(self):
        with self.assertRaises(ValueError):
            CrawlConfig(seeds=["https://example.com"], headers={"user-agent": "Other"})

    def test_seed_must_be_a_string(self):
        with self.assertRaises(ValueError):
            CrawlConfig(seeds=[None])

    def test_retry_after_is_honored_and_bounded(self):
        self.assertEqual(retry_delay(1, "90", now=0, jitter=0), 90)
        self.assertEqual(retry_delay(1, "999999", now=0, jitter=0), 3600)
        self.assertEqual(retry_delay(3, None, now=0, jitter=0), 4)

