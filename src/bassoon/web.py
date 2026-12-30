"""Loopback-only dashboard and JSON API."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import hmac
import json
import logging
import secrets
from typing import Any, Iterable
from urllib.parse import parse_qs, urlsplit

from .service import CrawlService

log = logging.getLogger(__name__)
JSON = "application/json; charset=utf-8"


class Application:
    def __init__(self, service: CrawlService):
        self.service = service
        self.store = service.store
        self.token = secrets.token_urlsafe(32)

    def dispatch(self, method: str, target: str, body: Any = None) -> tuple[int, str, str | Iterable[str]]:
        def result(status: int, data: Any) -> tuple[int, str, str]:
            return status, JSON, json.dumps(data, ensure_ascii=False)
        try:
            parsed = urlsplit(target)
            path = parsed.path
            query = parse_qs(parsed.query)
            if method == "GET" and path == "/":
                html = files("bassoon").joinpath("dashboard.html").read_text(encoding="utf-8")
                return 200, "text/html; charset=utf-8", html.replace("__TOKEN__", self.token)
            if path == "/api/crawls":
                if method == "GET":
                    return result(200, self.store.list_crawls())
                if method == "POST":
                    if not isinstance(body, dict):
                        raise ValueError("Expected a configuration object")
                    return result(201, {"id": self.service.create(body)})
            parts = path.strip("/").split("/")
            if len(parts) >= 3 and parts[:2] == ["api", "crawls"]:
                job = parts[2]
                crawl = self.store.get_crawl(job)
                action = parts[3] if len(parts) == 4 else ""
                if len(parts) > 4:
                    return result(404, {"error": "Not found"})
                if method == "GET":
                    if len(parts) == 3:
                        return result(200, crawl)
                    if action == "stats":
                        return result(200, self.store.stats(job))
                    if action == "pages":
                        limit = min(100, max(1, int(query.get("limit", ["25"])[0])))
                        offset = max(0, int(query.get("offset", ["0"])[0]))
                        return result(200, self.store.pages(job, limit, offset))
                    if action == "search":
                        return result(200, self.store.search(job, query.get("q", [""])[0][:1000]))
                    if action == "export":
                        fmt = query.get("format", ["jsonl"])[0]
                        if fmt not in {"json", "jsonl", "csv"}:
                            raise ValueError("Unsupported export format")
                        mime = {"json": "application/json", "jsonl": "application/x-ndjson",
                                "csv": "text/csv"}[fmt]
                        return 200, mime + "; charset=utf-8", self.service.export(job, fmt)
                if method == "POST":
                    if action == "start":
                        self.service.start(job)
                    elif action == "pause":
                        self.service.pause(job)
                    elif action == "revisit":
                        return result(201, {"id": self.service.revisit(job)})
                    else:
                        return result(404, {"error": "Not found"})
                    return result(200, {"ok": True})
            return result(404, {"error": "Not found"})
        except KeyError:
            return result(404, {"error": "Crawl not found"})
        except (ValueError, TypeError, OverflowError) as exc:
            return result(400, {"error": str(exc)})


def serve(service: CrawlService, port: int) -> None:
    app = Application(service)

    class Handler(BaseHTTPRequestHandler):
        server_version = "Bassoon"

        def log_message(self, fmt: str, *args: object) -> None:
            log.info("dashboard %s", fmt % args)

        def respond(self, method: str) -> None:
            # Reject DNS rebinding and cross-site mutation requests.
            host = self.headers.get("Host", "")
            try:
                parsed_host = urlsplit("http://" + host)
                valid = (parsed_host.hostname in {"localhost", "127.0.0.1"} and
                         parsed_host.port == self.server.server_port and
                         not parsed_host.username and not parsed_host.password)
            except ValueError:
                valid = False
            if not valid:
                self.send_error(403)
                return
            body = None
            if method == "POST":
                origin = self.headers.get("Origin")
                token = self.headers.get("X-Bassoon-Token", "")
                if (origin and origin != "http://" + host) or not hmac.compare_digest(token, app.token):
                    self.send_error(403)
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 <= length <= 65536 or self.headers.get("Transfer-Encoding"):
                        raise ValueError
                    raw = self.rfile.read(length)
                    body = json.loads(raw) if raw else None
                except (ValueError, UnicodeError):
                    self.send_error(400)
                    return
            try:
                status, mime, content = app.dispatch(method, self.path, body)
                self.send_response(status)
                self.send_header("Content-Type", mime)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy",
                                 "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                                 "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
                self.end_headers()
                if isinstance(content, str):
                    self.wfile.write(content.encode())
                else:
                    for chunk in content:
                        self.wfile.write(chunk.encode())
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:
                log.exception("Dashboard request failed")

        def do_GET(self) -> None:
            self.respond("GET")

        def do_POST(self) -> None:
            self.respond("POST")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Dashboard listening at http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()

