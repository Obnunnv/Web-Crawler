"""Authorization boundary for all operator-facing crawl operations."""
from __future__ import annotations

from .engine import CrawlConfig
from .identity import Denied, Identity
from .service import CrawlService


class NotFound(Exception):
    pass


class Workspace:
    def __init__(self, service: CrawlService, identity: Identity, *,
                 allow_private: bool = False, allow_browser: bool = False):
        self.service = service
        self.store = service.store
        self.identity = identity
        self.allow_private = allow_private
        self.allow_browser = allow_browser

    def _features(self, actor: str, config: dict) -> None:
        enabled = self.integration_state()
        if config.get("allow_private"):
            if not self.allow_private or not enabled["private"]:
                raise Denied("Private crawling is disabled by deployment policy")
            self.identity.require(actor, "crawl.private")
        if config.get("render_js"):
            if not self.allow_browser or not enabled["browser"]:
                raise Denied("Browser rendering is disabled by deployment policy")
            self.identity.require(actor, "crawl.browser")

    def create(self, actor: str, options: dict) -> str:
        self.identity.require(actor, "crawl.create")
        CrawlConfig(**options)
        self._features(actor, options)
        job = self.service.create(options, actor)
        self.identity.audit(actor, "crawl.create", job)
        return job

    def get(self, actor: str, job: str, action: str = "read") -> dict:
        self.identity.require(actor, "crawl.read")
        if action == "run":
            self.identity.require(actor, "crawl.run")
        elif action == "share":
            self.identity.require(actor, "crawl.share")
        elif action != "read":
            raise ValueError("Unknown action")
        try:
            crawl = self.store.get_crawl(job)
        except KeyError as exc:
            raise NotFound() from exc
        if crawl["owner_id"] == actor:
            return crawl
        if action == "share" or crawl["owner_id"] is None:
            raise NotFound()
        with self.store.lock:
            share = self.store.db.execute("SELECT permission FROM shares WHERE crawl=? AND user_id=?",
                                          (job, actor)).fetchone()
        if not share or (action == "run" and share[0] != "run"):
            raise NotFound()
        return crawl

    def list(self, actor: str) -> list[dict]:
        self.identity.require(actor, "crawl.read")
        with self.store.lock:
            ids = [r[0] for r in self.store.db.execute("""SELECT id FROM crawls WHERE owner_id=?
                OR id IN (SELECT crawl FROM shares WHERE user_id=?) ORDER BY created DESC""", (actor, actor))]
            return [self.get(actor, job) for job in ids]

    def start(self, actor: str, job: str) -> None:
        crawl = self.get(actor, job, "run")
        self._features(actor, crawl["config"])
        self.service.start(job)
        self.identity.audit(actor, "crawl.start", job)

    def pause(self, actor: str, job: str) -> None:
        self.get(actor, job, "run")
        self.service.pause(job)
        self.identity.audit(actor, "crawl.pause", job)

    def revisit(self, actor: str, job: str) -> str:
        crawl = self.get(actor, job)
        self.identity.require(actor, "crawl.create")
        self._features(actor, crawl["config"])
        new = self.service.revisit(job, actor)
        self.identity.audit(actor, "crawl.revisit", new, {"source": job})
        return new

    def contacts(self, actor: str) -> list[dict]:
        self.identity.require(actor, "crawl.share")
        with self.store.lock:
            return [dict(r) for r in self.store.db.execute("""SELECT id,username,display_name
                FROM users WHERE active=1 AND id<>? ORDER BY username""", (actor,))]

    def share(self, actor: str, job: str, target: str, permission: str | None) -> None:
        self.get(actor, job, "share")
        if permission not in {"read", "run", None} or target == actor:
            raise ValueError("Invalid sharing grant")
        with self.store.lock, self.store.db:
            user = self.identity.user(target)
            if not user["active"]:
                raise ValueError("Target account is inactive")
            if permission is None:
                self.store.db.execute("DELETE FROM shares WHERE crawl=? AND user_id=?", (job, target))
            else:
                self.store.db.execute("""INSERT INTO shares VALUES(?,?,?) ON CONFLICT(crawl,user_id)
                    DO UPDATE SET permission=excluded.permission""", (job, target, permission))
            self.identity._audit(actor, "crawl.share", job, {"user": target, "permission": permission})

    def shares(self, actor: str, job: str) -> list[dict]:
        self.get(actor, job, "share")
        with self.store.lock:
            return [dict(r) for r in self.store.db.execute("""SELECT s.user_id,u.username,s.permission
                FROM shares s JOIN users u ON u.id=s.user_id WHERE crawl=?""", (job,))]


    def delete(self, actor: str, job: str) -> None:
        self.identity.require(actor, "crawl.delete")
        crawl = self.get(actor, job)
        if crawl["owner_id"] != actor:
            raise NotFound()
        self.service.delete(job)
        self.identity.audit(actor, "crawl.delete", job)


    def integration_state(self) -> dict:
        import json
        with self.store.lock:
            row = self.store.db.execute("SELECT value FROM settings WHERE key='integrations'").fetchone()
            return {"private": False, "browser": False} | (json.loads(row[0]) if row else {})

    def integrations(self, actor: str) -> dict:
        self.identity.require(actor, "admin.settings")
        return {"enabled": self.integration_state(),
                "allowed": {"private": self.allow_private, "browser": self.allow_browser}}

    def configure_integrations(self, actor: str, options: dict) -> dict:
        import json
        self.identity.require(actor, "admin.settings")
        if (not isinstance(options, dict) or set(options) != {"private", "browser"} or
                not all(type(v) is bool for v in options.values())):
            raise ValueError("Provide boolean private and browser settings")
        if (options["private"] and not self.allow_private) or (options["browser"] and not self.allow_browser):
            raise Denied("Integration blocked by deployment policy")
        if options["browser"]:
            import importlib.util
            import os
            from urllib.parse import urlsplit
            proxy = urlsplit(os.environ.get("BASSOON_BROWSER_PROXY", ""))
            if (os.environ.get("BASSOON_BROWSER_ISOLATED") != "1" or
                    proxy.scheme not in {"http", "https"} or not proxy.hostname or
                    importlib.util.find_spec("playwright") is None):
                raise ValueError("Browser extra and isolated proxy setup are required")
        with self.store.lock, self.store.db:
            self.store.db.execute("""INSERT INTO settings VALUES('integrations',?) ON CONFLICT(key)
                DO UPDATE SET value=excluded.value""", (json.dumps(options),))
            self.identity._audit(actor, "integrations.update", None, options)
        self.service.pause_disabled_features(options)
        return self.integrations(actor)


    def operations(self, actor: str) -> list[dict]:
        self.identity.require(actor, "admin.health")
        return self.service.operations()

