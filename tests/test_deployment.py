import unittest
from bassoon.config import Deployment


class DeploymentTests(unittest.TestCase):
    def test_nonloopback_http_binding_requires_explicit_container_policy(self):
        with self.assertRaises(ValueError):
            Deployment.from_env({"BASSOON_HOST": "0.0.0.0",
                                 "BASSOON_PUBLIC_ORIGIN": "http://127.0.0.1:8080"})
        config = Deployment.from_env({"BASSOON_HOST": "0.0.0.0",
                                      "BASSOON_PUBLIC_ORIGIN": "http://127.0.0.1:8080",
                                      "BASSOON_CONTAINER_LOOPBACK": "true"})
        self.assertFalse(config.secure)

    def test_default_https_port_is_canonicalized(self):
        config = Deployment.from_env({"BASSOON_HOST": "0.0.0.0",
                                      "BASSOON_PUBLIC_ORIGIN": "https://example.com:443"})
        self.assertEqual(config.origin, "https://example.com")

