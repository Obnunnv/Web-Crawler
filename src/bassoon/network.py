"""Bounded HTTP fetching with connection-time address pinning."""
from __future__ import annotations

import asyncio
import http.client
import ipaddress
import re
import socket
import ssl
import time
import zlib
from dataclasses import dataclass
from urllib.parse import urlsplit

from .urls import normalize_url


class NetworkError(Exception):
    pass


def public_address(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if isinstance(ip, ipaddress.IPv6Address):
            if ip.sixtofour or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96") or ip in ipaddress.ip_network("64:ff9b:1::/48"):
                return False
        return ip.is_global and not ip.is_multicast and not ip.is_reserved
    except ValueError:
        return False


@dataclass(frozen=True)
class Response:
    url: str
    status: int
    headers: dict[str, str]
    body: bytes


class PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, ip: str, timeout: float, tls: bool):
        super().__init__(host, port, timeout=timeout)
        self.ip = ip
        self.tls = tls

    def connect(self) -> None:
        sock = socket.create_connection((self.ip, self.port), self.timeout)
        if self.tls:
            try:
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host)
            except BaseException:
                sock.close()
                raise
        self.sock = sock


class HTTPFetcher:
    def __init__(self, *, allow_private: bool = False, timeout: float = 20,
                 max_bytes: int = 5_000_000, headers: dict[str, str] | None = None):
        self.allow_private = allow_private
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.headers = {"User-Agent": "MiniatureBassoon/0.1", "Accept-Encoding": "identity"}
        forbidden = {"host", "connection", "proxy-authorization", "transfer-encoding",
                     "content-length", "authorization", "cookie", "upgrade", "te", "trailer",
                     "proxy-connection", "keep-alive", "proxy-authenticate"}
        for key, value in (headers or {}).items():
            if (key.lower() in forbidden or not re.fullmatch(r"[A-Za-z0-9!#$%&'*+.^_|~\x60-]+", key)
                    or any(ord(c) < 32 or ord(c) == 127 for c in value)):
                raise ValueError("Unsafe request header")
            self.headers[key] = value

    async def fetch(self, url: str) -> Response:
        return await asyncio.to_thread(self._fetch, url)

    def _fetch(self, url: str) -> Response:
        url = normalize_url(url)
        p = urlsplit(url)
        port = p.port or (443 if p.scheme == "https" else 80)
        if not self.allow_private and port not in {80, 443}:
            raise NetworkError("Destination port is blocked")
        conn = None
        try:
            addresses = list(dict.fromkeys(r[4][0] for r in socket.getaddrinfo(
                p.hostname, port, type=socket.SOCK_STREAM)))
            if not addresses or (not self.allow_private and
                                 not all(public_address(a) for a in addresses)):
                raise NetworkError("Destination address is blocked")
            deadline = time.monotonic() + self.timeout
            conn = PinnedHTTP(p.hostname or "", port, addresses[0], self.timeout, p.scheme == "https")
            target = p.path or "/"
            if p.query:
                target += "?" + p.query
            # Request targets must be ASCII on the wire.
            from urllib.parse import quote
            target = quote(target, safe="/%?:@!$&'()*+,;=-._~")
            conn.request("GET", target, headers=self.headers)
            resp = conn.getresponse()
            headers = {k.lower(): v for k, v in resp.getheaders()}
            length = headers.get("content-length", "")
            if length.isdigit() and int(length) > self.max_bytes:
                raise NetworkError("Response exceeds byte limit")
            encoding = headers.get("content-encoding", "identity").lower()
            if encoding not in {"identity", "", "gzip"}:
                raise NetworkError("Unsupported content encoding")
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS) if encoding == "gzip" else None
            chunks: list[bytes] = []
            raw_size = size = 0
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise NetworkError("Response deadline exceeded")
                if conn.sock:
                    conn.sock.settimeout(remaining)
                chunk = resp.read1(min(65536, self.max_bytes - raw_size + 1))
                if not chunk:
                    break
                raw_size += len(chunk)
                if raw_size > self.max_bytes:
                    raise NetworkError("Response exceeds byte limit")
                if decoder:
                    chunk = decoder.decompress(chunk, self.max_bytes - size + 1)
                    if decoder.unconsumed_tail or decoder.unused_data:
                        raise NetworkError("Compressed response exceeds limits or has trailing data")
                size += len(chunk)
                if size > self.max_bytes:
                    raise NetworkError("Decoded response exceeds byte limit")
                chunks.append(chunk)
            if decoder and not decoder.eof:
                raise NetworkError("Incomplete compressed response")
            return Response(url, resp.status, headers, b"".join(chunks))
        except (OSError, http.client.HTTPException, ValueError, zlib.error) as exc:
            raise NetworkError(str(exc)) from exc
        finally:
            if conn:
                conn.close()



