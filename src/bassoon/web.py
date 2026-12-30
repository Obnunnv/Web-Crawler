"""Authenticated HTTP API and browser application."""
from __future__ import annotations

from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import hmac
import ipaddress
import json
import logging
import threading
import time
from typing import Any, Iterable
from urllib.parse import parse_qs, urlsplit

from .config import Deployment
from .identity import Identity, Denied, csrf_token
from .schema import PERMISSIONS
from .service import CrawlService
from .workspace import Workspace, NotFound

log = logging.getLogger(__name__)
JSON = "application/json; charset=utf-8"
Response = tuple[int, str, str | Iterable[str], dict[str, str]]


class Application:
    def __init__(self, service: CrawlService, identity: Identity, deployment: Deployment):
        self.service = service
        self.identity = identity
        self.deployment = deployment
        self.ws = Workspace(service, identity, allow_private=deployment.allow_private,
                            allow_browser=deployment.allow_browser)
        self.store = service.store
        self.cookie_name = "__Host-bassoon" if deployment.secure else "bassoon_session"

    def cookie(self, token: str, clear: bool = False) -> str:
        value = f"{self.cookie_name}={token}; Path=/; HttpOnly; SameSite=Strict"
        if self.deployment.secure:
            value += "; Secure"
        if clear:
            value += "; Max-Age=0"
        return value

    def dispatch(self, method: str, target: str, body: Any = None, *,
                 session_token: str = "", csrf: str = "", address: str = "") -> Response:
        def result(status: int, data: Any, headers=None) -> Response:
            return status, JSON, json.dumps(data, ensure_ascii=False), headers or {}
        try:
            parsed = urlsplit(target)
            path, query = parsed.path, parse_qs(parsed.query)
            if method == "GET" and path == "/healthz":
                with self.store.lock:
                    self.store.db.execute("SELECT 1").fetchone()
                return result(200, {"status": "ok"})
            if method == "GET" and path in {"/", "/assets/app.js", "/assets/app.css"}:
                name, mime = {"/": ("dashboard.html", "text/html; charset=utf-8"),
                              "/assets/app.js": ("app.js", "text/javascript; charset=utf-8"),
                              "/assets/app.css": ("app.css", "text/css; charset=utf-8")}[path]
                return 200, mime, files("bassoon").joinpath(name).read_text(encoding="utf-8"), {}
            if method == "POST" and path == "/api/login":
                if not isinstance(body, dict):
                    raise ValueError("Expected login credentials")
                try:
                    token, user = self.identity.login(body.get("username"), body.get("password"), address)
                except Denied:
                    return result(401, {"error": "Invalid credentials or login temporarily unavailable"})
                return result(200, {"user": user, "csrf": csrf_token(token)},
                              {"Set-Cookie": self.cookie(token)})
            user = self.identity.session(session_token)
            if method == "GET" and path == "/api/session":
                return result(200, {"user": user, "csrf": csrf_token(session_token) if user else None})
            if not user:
                return result(401, {"error": "Authentication required"})
            actor = user["id"]
            if method == "POST":
                if not hmac.compare_digest(csrf, csrf_token(session_token)):
                    return result(403, {"error": "Invalid CSRF token"})
                self.identity.session(session_token, touch=True)
                if body is None:
                    body = {}
                if not isinstance(body, dict):
                    raise ValueError("Expected a JSON object")
            if method == "POST" and path == "/api/session/touch":
                return result(200, {"ok": True})
            if method == "POST" and path == "/api/logout":
                self.identity.logout(session_token)
                return result(200, {"ok": True}, {"Set-Cookie": self.cookie("", True)})
            if method == "POST" and path == "/api/profile":
                updated = self.identity.profile(actor, **body)
                headers = {"Set-Cookie": self.cookie("", True)} if body.get("new_password") is not None else {}
                return result(200, {"user": updated}, headers)
            if method == "GET" and path == "/api/contacts":
                return result(200, self.ws.contacts(actor))
            if path.startswith("/api/admin/"):
                route = path.removeprefix("/api/admin/").split("/")
                if route == ["users"]:
                    if method == "GET":
                        return result(200, self.identity.users(actor))
                    if method == "POST":
                        return result(201, self.identity.create_user(actor, **body))
                if len(route) == 2 and route[0] == "users" and method == "POST":
                    updated = self.identity.update_user(actor, route[1], **body)
                    if body.get("active") is False or body.get("role") is not None:
                        self.service.reconcile_owners()
                    return result(200, updated)
                if route == ["role-options"] and method == "GET":
                    return result(200, self.identity.role_options(actor))
                if route == ["roles"]:
                    if method == "GET":
                        return result(200, self.identity.roles(actor))
                    if method == "POST":
                        return result(201, {"id": self.identity.save_role(actor, **body)})
                if len(route) == 2 and route[0] == "roles" and method == "POST":
                    role = self.identity.save_role(actor, role_id=route[1], **body)
                    self.service.reconcile_owners()
                    return result(200, {"id": role})
                if route == ["permissions"] and method == "GET":
                    self.identity.require(actor, "admin.roles")
                    return result(200, sorted(PERMISSIONS))
                if route == ["integrations"]:
                    if method == "GET":
                        return result(200, self.ws.integrations(actor))
                    if method == "POST":
                        return result(200, self.ws.configure_integrations(actor, body))
                if route == ["settings"]:
                    self.identity.require(actor, "admin.settings")
                    if method == "GET":
                        return result(200, self.service.read_limits())
                    if method == "POST":
                        limits = self.service.configure_limits(body)
                        self.identity.audit(actor, "settings.update", None, limits)
                        return result(200, limits)
                if route == ["operations"] and method == "GET":
                    return result(200, self.ws.operations(actor))
                if route == ["health"] and method == "GET":
                    self.identity.require(actor, "admin.health")
                    return result(200, self.service.health() | {"database": "ok"})
                if route == ["audit"] and method == "GET":
                    return result(200, self.identity.audit_log(actor, int(query.get("limit", ["100"])[0])))
                if route == ["adopt-legacy"] and method == "POST":
                    return result(200, {"adopted": self.identity.adopt_legacy(actor, body["user_id"])})
                return result(404, {"error": "Not found"})
            if path == "/api/crawls":
                if method == "GET":
                    return result(200, self.ws.list(actor))
                if method == "POST":
                    return result(201, {"id": self.ws.create(actor, body)})
            parts = path.strip("/").split("/")
            if len(parts) in {3, 4} and parts[:2] == ["api", "crawls"]:
                job = parts[2]
                crawl = self.ws.get(actor, job)
                action = parts[3] if len(parts) == 4 else ""
                if method == "GET":
                    if not action:
                        return result(200, crawl)
                    if action == "stats":
                        return result(200, self.store.stats(job))
                    if action == "pages":
                        limit = min(100, max(1, int(query.get("limit", ["25"])[0])))
                        offset = max(0, int(query.get("offset", ["0"])[0]))
                        return result(200, self.store.pages(job, limit, offset))
                    if action == "search":
                        return result(200, self.store.search(job, query.get("q", [""])[0][:1000]))
                    if action == "shares":
                        return result(200, self.ws.shares(actor, job))
                    if action == "export":
                        fmt = query.get("format", ["jsonl"])[0]
                        if fmt not in {"json", "jsonl", "csv"}:
                            raise ValueError("Unsupported export format")
                        self.identity.audit(actor, "crawl.export", job, {"format": fmt})
                        mime = {"json": "application/json", "jsonl": "application/x-ndjson",
                                "csv": "text/csv"}[fmt]
                        return 200, mime + "; charset=utf-8", self.service.export(job, fmt), {}
                if method == "POST":
                    if action == "start":
                        self.ws.start(actor, job)
                    elif action == "pause":
                        self.ws.pause(actor, job)
                    elif action == "revisit":
                        return result(201, {"id": self.ws.revisit(actor, job)})
                    elif action == "delete":
                        self.ws.delete(actor, job)
                    elif action == "shares":
                        self.ws.share(actor, job, body["user_id"], body.get("permission"))
                    else:
                        return result(404, {"error": "Not found"})
                    return result(200, {"ok": True})
            return result(404, {"error": "Not found"})
        except NotFound:
            return result(404, {"error": "Crawl not found"})
        except Denied as exc:
            return result(403, {"error": str(exc)})
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            return result(400, {"error": str(exc)})


class RequestLimiter:
    """Bounded per-peer request windows, including unauthenticated requests."""
    def __init__(self):
        self.lock = threading.Lock()
        self.windows: dict[str, tuple[float, int]] = {}

    def allow(self, key: str, limit: int) -> bool:
        now = time.monotonic()
        with self.lock:
            start, count = self.windows.get(key, (now, 0))
            if now - start >= 60:
                start, count = now, 0
            if key not in self.windows and len(self.windows) >= 10000:
                self.windows = {k: v for k, v in self.windows.items() if now - v[0] < 60}
                if len(self.windows) >= 10000:
                    return False
            if count >= limit:
                return False
            self.windows[key] = (start, count + 1)
            return True


class BoundedServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, handler):
        self.slots = threading.BoundedSemaphore(64)
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def serve(service: CrawlService, deployment: Deployment) -> None:
    identity = Identity(service.store, deployment.session_seconds, deployment.idle_seconds)
    app = Application(service, identity, deployment)
    limiter = RequestLimiter()

    class Handler(BaseHTTPRequestHandler):
        server_version = "Bassoon"
        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_request(self, code="-", size="-"):
            log.info("http method=%s path=%s status=%s", self.command,
                     urlsplit(self.path).path[:200], code)

        def log_message(self, fmt, *args):
            pass

        def respond(self, method: str):
            path = urlsplit(self.path).path
            if path == "/healthz" and method == "GET":
                try:
                    with service.store.lock:
                        service.store.db.execute("SELECT 1").fetchone()
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"status":"ok"}')
                except Exception:
                    self.send_error(503)
                return
            host = self.headers.get("Host", "").lower()
            if len(self.headers.get_all("Host", [])) != 1 or host != deployment.authority or len(self.path) > 8192:
                self.send_error(403)
                return
            peer = self.client_address[0]
            if peer in deployment.trusted_proxies:
                forwarded = self.headers.get("X-Real-IP", "")
                try:
                    peer = str(ipaddress.ip_address(forwarded))
                except ValueError:
                    self.send_error(403)
                    return
            rate_key = ("login:" if path == "/api/login" else "peer:") + peer
            if not limiter.allow(rate_key, 20 if path == "/api/login" else 600):
                self.send_error(429)
                return
            body = None
            if method == "POST":
                if (self.headers.get("Origin") != deployment.origin or
                        self.headers.get("X-Bassoon-Request") != "1"):
                    self.send_error(403)
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 <= length <= 65536 or self.headers.get("Transfer-Encoding"):
                        raise ValueError
                    raw = self.rfile.read(length)
                    if len(raw) != length:
                        raise ValueError
                    body = json.loads(raw) if raw else {}
                except (ValueError, UnicodeError, OSError):
                    self.send_error(400)
                    return
            cookie = SimpleCookie()
            try:
                cookie.load(self.headers.get("Cookie", "")[:4096])
                token = cookie[app.cookie_name].value if app.cookie_name in cookie else ""
            except CookieError:
                token = ""
            try:
                status, mime, content, headers = app.dispatch(
                    method, self.path, body, session_token=token,
                    csrf=self.headers.get("X-Bassoon-CSRF", ""), address=peer)
                self.send_response(status)
                self.send_header("Content-Type", mime)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Security-Policy",
                    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
                if deployment.secure:
                    self.send_header("Strict-Transport-Security", "max-age=31536000")
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                if isinstance(content, str):
                    self.wfile.write(content.encode())
                else:
                    for chunk in content:
                        self.wfile.write(chunk.encode())
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass
            except Exception:
                log.exception("HTTP request failed")

        def do_GET(self):
            self.respond("GET")

        def do_POST(self):
            self.respond("POST")

    server = BoundedServer((deployment.host, deployment.port), Handler)
    log.info("Listening on %s:%s for %s", deployment.host, deployment.port, deployment.origin)
    try:
        server.serve_forever()
    finally:
        server.server_close()







