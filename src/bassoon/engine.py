"""Asynchronous crawl coordination. Persistence and network access are replaceable."""
from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, field
import logging
import random
from .retry import retry_delay
import threading
import time
from typing import Any, Protocol
from urllib.parse import urlsplit

from .extract import extract, extract_sitemap
from .network import HTTPFetcher, NetworkError, Response
from .robots import Robots
from .storage import Storage
from .urls import in_scope, normalize_url

log = logging.getLogger(__name__)


@dataclass
class CrawlConfig:
    seeds: list[str]
    max_depth: int = 3
    max_pages: int = 1000
    max_discovered: int = 100_000
    concurrency: int = 10
    per_origin: int = 2
    delay: float = 1.0
    retries: int = 3
    timeout: float = 20
    max_bytes: int = 5_000_000
    subdomains: bool = False
    allow_private: bool = False
    user_agent: str = "MiniatureBassoon/0.1"
    headers: dict[str, str] = field(default_factory=dict)
    sitemaps: bool = True
    render_js: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.seeds, list) or not self.seeds or len(self.seeds) > 100:
            raise ValueError("Provide between 1 and 100 seed URLs")
        if not all(isinstance(u, str) for u in self.seeds):
            raise ValueError("Seed URLs must be strings")
        self.seeds = list(dict.fromkeys(normalize_url(u) for u in self.seeds))
        for name, low, high in [
            ("max_depth", 0, 50), ("max_pages", 1, 1_000_000), ("max_discovered", 1, 1_000_000), ("concurrency", 1, 100),
            ("per_origin", 1, 20), ("retries", 0, 10), ("max_bytes", 1024, 50_000_000),
            ("delay", 0, 3600), ("timeout", 1, 120),
        ]:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
                raise ValueError(f"Invalid {name}")
            if name not in {"delay", "timeout"} and not isinstance(value, int):
                raise ValueError(f"{name} must be an integer")
        if len(self.seeds) > self.max_discovered:
            raise ValueError("Seed count exceeds discovery limit")
        if not isinstance(self.user_agent, str) or not self.user_agent or any(
            c in self.user_agent for c in "\r\n"
        ):
            raise ValueError("Invalid user agent")
        if not isinstance(self.headers, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in self.headers.items()
        ):
            raise ValueError("Headers must be a string mapping")
        for name in ("subdomains", "allow_private", "sitemaps", "render_js"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be boolean")
        if any(k.lower() == "user-agent" for k in self.headers):
            raise ValueError("Set user_agent separately from extra headers")
        # Validate headers even when a custom fetcher is supplied.
        HTTPFetcher(headers={"User-Agent": self.user_agent, **self.headers})

    @property
    def hosts(self) -> list[str]:
        return list(dict.fromkeys(urlsplit(u).hostname or "" for u in self.seeds))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Fetcher(Protocol):
    async def fetch(self, url: str) -> Response: ...


def origin(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


class CrawlPaused(Exception):
    pass


class OriginGate:
    def __init__(self, delay: float, concurrency: int, stop: threading.Event):
        self.stop = stop
        self.delay = delay
        self.concurrency = concurrency
        self.locks: dict[str, asyncio.Lock] = {}
        self.slots: dict[str, asyncio.Semaphore] = {}
        self.last: dict[str, float] = {}

    async def fetch(self, fetcher: Fetcher, url: str) -> Response:
        key = origin(url)
        slot = self.slots.setdefault(key, asyncio.Semaphore(self.concurrency))
        lock = self.locks.setdefault(key, asyncio.Lock())
        async with slot:
            async with lock:
                wait = self.last[key] + self.delay - time.monotonic() if key in self.last else 0
                while wait > 0:
                    if self.stop.is_set():
                        raise CrawlPaused
                    await asyncio.sleep(min(wait, 0.25))
                    wait = self.last.get(key, 0) + self.delay - time.monotonic()
                if self.stop.is_set():
                    raise CrawlPaused
                self.last[key] = time.monotonic()
            return await fetcher.fetch(url)


class SharedGate:
    """Coordinate outbound request limits across job event loops."""
    def __init__(self, max_requests: int = 40):
        self.max_requests = max_requests
        self.lock = threading.Lock()
        self.active = 0
        self.origins: dict[str, list[int]] = {}
        self.last: dict[str, tuple[float, float]] = {}

    async def fetch(self, fetcher: Fetcher, url: str, delay: float, limit: int,
                    stop: threading.Event) -> Response:
        key = origin(url)
        while True:
            if stop.is_set():
                raise CrawlPaused
            with self.lock:
                limits = self.origins.get(key, [])
                last, prior_delay = self.last.get(key, (0, 0))
                wait = max(0, last + max(delay, prior_delay) - time.monotonic()) if key in self.last else 0
                if (not wait and self.active < self.max_requests and
                        len(limits) < min([limit, *limits])):
                    self.origins[key] = [*limits, limit]
                    self.active += 1
                    self.last[key] = (time.monotonic(), delay)
                    break
            await asyncio.sleep(min(max(wait, .02), .25))
        try:
            return await fetcher.fetch(url)
        finally:
            with self.lock:
                self.active -= 1
                self.origins[key].remove(limit)
                if not self.origins[key]:
                    del self.origins[key]

 
class Crawler:
    def __init__(self, store: Storage, fetcher: Fetcher | None = None,
                 shared_gate: SharedGate | None = None):
        self.store = store
        self.fetcher = fetcher
        self.shared_gate = shared_gate

    async def run(self, job: str, config: CrawlConfig,
                  stop: threading.Event | None = None) -> None:
        stop = stop or threading.Event()
        fetcher = self.fetcher or HTTPFetcher(
            allow_private=config.allow_private, timeout=config.timeout, max_bytes=config.max_bytes,
            headers={"User-Agent": config.user_agent, **config.headers})
        gate = OriginGate(config.delay, config.per_origin, stop)
        rules: dict[str, Robots] = {}
        robots_locks: dict[str, asyncio.Lock] = {}
        discovered: set[str] = set()

        async def request(url: str) -> Response:
            if self.shared_gate:
                return await self.shared_gate.fetch(fetcher, url, config.delay, config.per_origin, stop)
            return await gate.fetch(fetcher, url)

        async def robots_for(url: str) -> Robots:
            key = origin(url)
            lock = robots_locks.setdefault(key, asyncio.Lock())
            async with lock:
                if key in rules:
                    return rules[key]
                target = key + "/robots.txt"
                for _ in range(6):
                    response = await request(target)
                    if response.status in {301, 302, 303, 307, 308}:
                        target = normalize_url(response.headers.get("location", ""), target)
                        if origin(target) != key:
                            raise NetworkError("Cross-origin robots redirect blocked")
                        continue
                    if response.status in {401, 403}:
                        result = Robots("User-agent: *\nDisallow: /")
                    elif response.status in {404, 410}:
                        result = Robots("")
                    elif 200 <= response.status < 300:
                        result = Robots(response.body.decode("utf-8", "replace"))
                    else:
                        raise NetworkError(f"Robots unavailable: HTTP {response.status}")
                    rules[key] = result
                    return result
                raise NetworkError("Robots redirect limit exceeded")

        def allowed_url(url: str) -> bool:
            return in_scope(url, config.hosts, config.subdomains)

        def permitted(rule: Robots, url: str) -> bool:
            p = urlsplit(url)
            path = (p.path or "/") + ("?" + p.query if p.query else "")
            return rule.allowed(path, config.user_agent.split("/")[0])

        async def sitemaps(url: str, rule: Robots) -> None:
            key = origin(url)
            if not config.sitemaps or key in discovered:
                return
            discovered.add(key)
            queue = [(s, 0) for s in rule.sitemaps[:20]]
            seen: set[str] = set()
            while queue and len(seen) < 20:
                raw, level = queue.pop(0)
                try:
                    target = normalize_url(raw, key + "/")
                    if target in seen or origin(target) != key or not permitted(rule, target):
                        continue
                    seen.add(target)
                    response = await request(target)
                    if response.status != 200:
                        continue
                    index, entries = extract_sitemap(response.body, config.max_bytes)
                    for entry in entries:
                        try:
                            link = normalize_url(entry, target)
                        except ValueError:
                            continue
                        if index and level < 3 and len(queue) < 100:
                            queue.append((link, level + 1))
                        elif not index and config.max_depth >= 1 and allowed_url(link):
                            self.store.enqueue(job, link, 1, config.max_discovered)
                except (ValueError, NetworkError, SyntaxError) as exc:
                    log.warning("Sitemap ignored for %s: %s", key, exc)

        async def process(item: dict[str, Any]) -> None:
            url, token = item["url"], item["token"]
            target = url
            retry_after = None
            try:
                visited: set[str] = set()
                for _ in range(11):
                    if target in visited:
                        raise ValueError("Redirect loop")
                    visited.add(target)
                    if not allowed_url(target):
                        raise ValueError("URL outside crawl scope")
                    rule = await robots_for(target)
                    if not permitted(rule, target):
                        raise ValueError("Disallowed by robots.txt")
                    await sitemaps(target, rule)
                    response = await request(target)
                    if response.status in {301, 302, 303, 307, 308}:
                        destination = normalize_url(response.headers.get("location", ""), target)
                        if config.headers and origin(destination) != origin(target):
                            raise ValueError("Cross-origin redirect with custom headers blocked")
                        target = destination
                        continue
                    break
                else:
                    raise ValueError("Redirect limit exceeded")
                if response.status == 429 or 500 <= response.status <= 599:
                    retry_after = response.headers.get("retry-after")
                    raise NetworkError(f"HTTP {response.status}")
                if not 200 <= response.status < 300:
                    raise ValueError(f"HTTP {response.status}")
                content_type = response.headers.get("content-type", "")
                if config.render_js and content_type.lower().startswith("text/html"):
                    from .browser import BrowserFetcher
                    rendered = await BrowserFetcher(config).render(target, response.body)
                    body = rendered
                else:
                    body = response.body
                page = extract(body, content_type, target)
                page["final_url"] = target
                page["status"] = response.status
                links = [(link, allowed_url(link)) for link in page.get("links", [])]
                eligible = [link for link, internal in links if internal] if item["depth"] < config.max_depth else []
                self.store.save_page(job, url, page, token=token, links=links,
                                     depth=item["depth"], enqueue_links=eligible,
                                     max_discovered=config.max_discovered)
            except CrawlPaused:
                self.store.release(job, url, token)
            except (NetworkError, TimeoutError) as exc:
                attempt = item["attempts"]
                retry_at = (time.time() + retry_delay(attempt, retry_after, now=time.time(), jitter=random.random())
                            if attempt <= config.retries else None)
                self.store.fail(job, url, token, str(exc), retry_at)
            except (ValueError, SyntaxError) as exc:
                self.store.fail(job, url, token, str(exc))
            except Exception as exc:
                log.exception("Unexpected page failure for %s", url)
                self.store.fail(job, url, token, f"{type(exc).__name__}: {exc}")

        for seed in config.seeds:
            self.store.enqueue(job, seed, 0)
        self.store.set_status(job, "running")
        active: set[asyncio.Task[None]] = set()
        try:
            while not stop.is_set():
                while len(active) < config.concurrency:
                    item = self.store.claim(job, lease_seconds=max(120, config.timeout * 15 + config.delay * 12),
                                            max_pages=config.max_pages)
                    if item is None:
                        break
                    active.add(asyncio.create_task(process(item)))
                if active:
                    done, active = await asyncio.wait(active, timeout=0.25,
                                                      return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                elif self.store.pending(job, config.max_pages):
                    await asyncio.sleep(0.25)
                else:
                    break
            if active:
                await asyncio.gather(*active)
            self.store.set_status(job, "paused" if stop.is_set() else "completed")
        except BaseException:
            if active:
                await asyncio.gather(*active, return_exceptions=True)
            self.store.set_status(job, "paused")
            raise









