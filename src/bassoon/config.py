"""Deployment configuration from environment variables."""
from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import os
from urllib.parse import urlsplit


def boolean(value: str) -> bool:
    if value.lower() in {"1", "true", "yes"}:
        return True
    if value.lower() in {"0", "false", "no"}:
        return False
    raise ValueError("Boolean settings must be true or false")


@dataclass(frozen=True)
class Deployment:
    host: str
    port: int
    origin: str
    session_seconds: int = 43200
    idle_seconds: int = 1800
    allow_private: bool = False
    allow_browser: bool = False
    trusted_proxies: tuple[str, ...] = ()

    @property
    def secure(self) -> bool:
        return self.origin.startswith("https://")

    @property
    def authority(self) -> str:
        return urlsplit(self.origin).netloc.lower()

    @classmethod
    def local(cls, port: int) -> Deployment:
        return cls("127.0.0.1", port, f"http://127.0.0.1:{port}")

    @classmethod
    def from_env(cls, env=None, *, port: int | None = None) -> Deployment:
        env = os.environ if env is None else env
        host = env.get("BASSOON_HOST", "127.0.0.1")
        port = port if port is not None else int(env.get("BASSOON_PORT", "8080"))
        if not 1 <= port <= 65535:
            raise ValueError("Invalid port")
        loopback = host in {"127.0.0.1", "localhost", "::1"}
        origin = env.get("BASSOON_PUBLIC_ORIGIN", "")
        if not origin:
            if not loopback:
                raise ValueError("A public origin is required for non-loopback bindings")
            origin = f"http://[::1]:{port}" if host == "::1" else f"http://127.0.0.1:{port}"
        p = urlsplit(origin)
        if (p.scheme not in {"http", "https"} or not p.hostname or p.username or p.password
                or p.path not in {"", "/"} or p.query or p.fragment):
            raise ValueError("Invalid public origin")
        if (not loopback and p.scheme == "http" and
                not boolean(env.get("BASSOON_CONTAINER_LOOPBACK", "false"))):
            raise ValueError("Non-loopback HTTP binding requires explicit container loopback policy")
        if p.scheme == "http" and p.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("Remote origins require HTTPS")
        if p.port == 0:
            raise ValueError("Invalid origin port")
        ttl = int(env.get("BASSOON_SESSION_SECONDS", "43200"))
        idle = int(env.get("BASSOON_IDLE_SECONDS", "1800"))
        if not 300 <= ttl <= 2592000 or not 60 <= idle <= ttl:
            raise ValueError("Invalid session expiration settings")
        proxies = tuple(str(ipaddress.ip_address(ip.strip())) for ip in
                        env.get("BASSOON_TRUSTED_PROXIES", "").split(",") if ip.strip())
        authority = p.netloc.lower()
        if p.port == {"http": 80, "https": 443}[p.scheme]:
            authority = authority.rsplit(":", 1)[0]
        return cls(host, port, f"{p.scheme}://{authority}", ttl, idle,
                   boolean(env.get("BASSOON_ALLOW_PRIVATE_CRAWLS", "false")),
                   boolean(env.get("BASSOON_ALLOW_BROWSER", "false")), proxies)



