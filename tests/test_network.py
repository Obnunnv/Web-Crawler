import asyncio
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from bassoon.network import HTTPFetcher, NetworkError, public_address


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"hello world")

    def log_message(self, *args):
        pass


class NetworkTests(unittest.TestCase):
    def test_private_and_mapped_addresses_are_denied(self):
        for address in ["127.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "224.0.0.1"]:
            self.assertFalse(public_address(address), address)
        self.assertTrue(public_address("8.8.8.8"))

    def test_private_dns_result_is_rejected_before_connecting(self):
        result = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))]
        with patch("socket.getaddrinfo", return_value=result):
            with self.assertRaisesRegex(NetworkError, "blocked"):
                HTTPFetcher()._fetch("http://example.com/")

    def test_local_target_requires_explicit_opt_in(self):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        except PermissionError:
            self.skipTest("Sandbox does not permit local listening sockets")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/"
        try:
            with self.assertRaises(NetworkError):
                HTTPFetcher()._fetch(url)
            result = HTTPFetcher(allow_private=True)._fetch(url)
            self.assertEqual(result.body, b"hello world")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


