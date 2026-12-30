"""URL identity and crawl scope rules."""
from urllib.parse import urljoin, urlsplit, urlunsplit
import re


def normalize_url(value: str, base: str | None = None) -> str:
    value = value.strip()
    if not value or re.search(r"[\x00-\x20\x7f]", value):
        raise ValueError("Empty URL or invalid whitespace")
    if base:
        value = urljoin(base, value)
    parts = urlsplit(value)
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("Only absolute HTTP(S) URLs are supported")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URL credentials are forbidden")
    host = parts.hostname.rstrip(".").encode("idna").decode("ascii").lower()
    if not host or "\\" in host or "%" in host:
        raise ValueError("Invalid hostname")
    port = parts.port
    if port == 0:
        raise ValueError("Invalid port")
    authority = f"[{host}]" if ":" in host else host
    if port is not None and port != {"http": 80, "https": 443}[scheme]:
        authority += f":{port}"
    return urlunsplit((scheme, authority, parts.path or "/", parts.query, ""))


def in_scope(url: str, hosts: list[str], subdomains: bool = False) -> bool:
    try:
        host = urlsplit(normalize_url(url)).hostname or ""
    except ValueError:
        return False
    for entry in hosts:
        domain = entry.rstrip(".").encode("idna").decode("ascii").lower()
        if host == domain or (subdomains and host.endswith("." + domain)):
            return True
    return False

