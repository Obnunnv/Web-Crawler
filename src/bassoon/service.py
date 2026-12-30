"""Application operations and bounded concurrent job ownership."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import threading
from typing import Iterator

from .engine import CrawlConfig, Crawler, SharedGate
from .storage import Store

log = logging.getLogger(__name__)

DEFAULT_LIMITS = {"max_active_jobs": 4, "max_jobs_per_user": 2,
                  "max_requests": 40, "max_pages_per_job": 100000, "max_jobs_per_user": 1000}
LIMIT_RANGES = {"max_active_jobs": (1, 32), "max_jobs_per_user": (1, 32),
                "max_requests": (1, 200), "max_pages_per_job": (1, 1000000),
                "max_jobs_per_user": (1, 100000)}


def csv_cell(value: object) -> str:
    text = str(value if value is not None else "")
    if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + text
    return text


class CrawlService:
    def __init__(self, store: Store, *, worker_factory=None, max_active: int | None = None,
                 max_per_user: int | None = None, recover: bool = True):
        self.store = store
        self.lock = threading.RLock()
        self.jobs: dict[str, tuple[threading.Thread, threading.Event, str | None]] = {}
        self.limits = self.read_limits()
        if max_active is not None:
            self.limits["max_active_jobs"] = max_active
        if max_per_user is not None:
            self.limits["max_jobs_per_user"] = max_per_user
        self.gate = SharedGate(self.limits["max_requests"])
        self.worker_factory = worker_factory or (lambda: Crawler(store, shared_gate=self.gate))
        if recover:
            self.store.recover_interrupted()
            self.event("service.started")

    def read_limits(self) -> dict:
        with self.store.lock:
            row = self.store.db.execute("SELECT value FROM settings WHERE key='limits'").fetchone()
            return DEFAULT_LIMITS | (json.loads(row[0]) if row else {})

    def configure_limits(self, options: dict) -> dict:
        if not isinstance(options, dict) or set(options) != set(DEFAULT_LIMITS):
            raise ValueError("Provide all resource limits")
        for key, (low, high) in LIMIT_RANGES.items():
            value = options[key]
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"Invalid {key}")
        with self.lock, self.store.lock, self.store.db:
            self.store.db.execute("""INSERT INTO settings VALUES('limits',?) ON CONFLICT(key)
                DO UPDATE SET value=excluded.value""", (json.dumps(options),))
            self.limits = dict(options)
            with self.gate.lock:
                self.gate.max_requests = options["max_requests"]
        return dict(self.limits)

    def validate_limits(self, options: dict) -> None:
        if options.get("max_pages", 1000) > self.limits["max_pages_per_job"]:
            raise ValueError("Page limit exceeds the system resource limit")

    def create(self, options: dict, owner_id: str | None = None) -> str:
        config = CrawlConfig(**options)
        self.validate_limits(config.to_dict())
        with self.lock, self.store.lock:
            self.check_job_quota(owner_id)
            job = self.store.create_crawl(config.to_dict(), owner_id)
            for seed in config.seeds:
                self.store.enqueue(job, seed, 0)
            return job

    def revisit(self, job: str, owner_id: str | None = None) -> str:
        config = self.store.get_crawl(job)["config"]
        self.validate_limits(config)
        with self.lock, self.store.lock:
            self.check_job_quota(owner_id)
            return self.store.revisit(job, config, owner_id)

    def check_job_quota(self, owner: str | None) -> None:
        if owner is None:
            return
        count = self.store.db.execute("SELECT count(*) FROM crawls WHERE owner_id=?", (owner,)).fetchone()[0]
        if count >= self.limits["max_jobs_per_user"]:
            raise ValueError("Operator stored job limit reached")

    def delete(self, job: str) -> None:
        with self.lock:
            if job in self.jobs:
                raise ValueError("Pause the crawl before deleting it")
            self.store.delete_crawl(job)

    def pause_owner(self, owner: str) -> None:
        with self.lock:
            for _, stop, job_owner in self.jobs.values():
                if job_owner == owner:
                    stop.set()

    def start(self, job: str) -> None:
        with self.lock:
            row = self.store.get_crawl(job)
            if job in self.jobs:
                raise ValueError("Crawl is already running")
            if row["status"] == "completed":
                raise ValueError("Create a revisit to crawl a completed job again")
            owner = row["owner_id"]
            if owner:
                with self.store.lock:
                    account = self.store.db.execute("""SELECT u.active,r.permissions FROM users u
                        JOIN roles r ON r.id=u.role_id WHERE u.id=?""", (owner,)).fetchone()
                    if not account or not account["active"] or "crawl.run" not in json.loads(account["permissions"]):
                        raise ValueError("The crawl owner cannot run jobs")
            if len(self.jobs) >= self.limits["max_active_jobs"]:
                raise ValueError("System active job limit reached")
            if sum(j[2] == owner for j in self.jobs.values()) >= self.limits["max_jobs_per_user"]:
                raise ValueError("Operator active job limit reached")
            config = CrawlConfig(**row["config"])
            self.validate_limits(config.to_dict())
            stop = threading.Event()
            def run() -> None:
                try:
                    asyncio.run(self.worker_factory().run(job, config, stop))
                except Exception:
                    log.exception("Crawl %s stopped unexpectedly", job)
                    self.store.set_status(job, "paused")
                finally:
                    self.event("crawl.stopped", {"job": job, "status": self.store.get_crawl(job)["status"]})
                    with self.lock:
                        self.jobs.pop(job, None)
            thread = threading.Thread(target=run, name="crawl-" + job, daemon=False)
            self.store.set_status(job, "running")
            self.jobs[job] = (thread, stop, owner)
            self.event("crawl.started", {"job": job})
            try:
                thread.start()
            except BaseException:
                self.jobs.pop(job, None)
                self.store.set_status(job, "paused")
                raise

    def pause(self, job: str) -> None:
        with self.lock:
            if job not in self.jobs:
                raise ValueError("This crawl is not running")
            self.jobs[job][1].set()
            self.event("crawl.pause_requested", {"job": job})

    def health(self) -> dict:
        with self.lock, self.gate.lock:
            return {"active_jobs": len(self.jobs), "active_requests": self.gate.active,
                    "limits": dict(self.limits)}

    def close(self) -> None:
        with self.lock:
            jobs = list(self.jobs.values())
            for _, stop, _ in jobs:
                stop.set()
        for thread, _, _ in jobs:
            thread.join()

    def export(self, job: str, fmt: str) -> Iterator[str]:
        self.store.get_crawl(job)
        if fmt not in {"json", "jsonl", "csv"}:
            raise ValueError("Supported formats are json, jsonl and csv")
        if fmt == "csv":
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(["url", "final_url", "title", "text", "fingerprint", "change"])
            yield buffer.getvalue()
        if fmt == "json":
            yield "["
        offset = 0
        first = True
        while True:
            rows = self.store.pages(job, limit=200, offset=offset)
            if not rows:
                break
            for row in rows:
                if fmt == "csv":
                    buffer.seek(0)
                    buffer.truncate()
                    writer.writerow([csv_cell(row.get(k)) for k in
                                     ("url", "final_url", "title", "text", "fingerprint", "change")])
                    yield buffer.getvalue()
                else:
                    payload = {**row["data"], "url": row["url"], "fingerprint": row["fingerprint"],
                               "change": row["change"], "fetched": row["fetched"]}
                    line = json.dumps(payload, ensure_ascii=False)
                    if fmt == "jsonl":
                        yield line + "\n"
                    else:
                        yield ("" if first else ",") + line
                    first = False
            offset += len(rows)
        if fmt == "json":
            yield "]"






    def pause_disabled_features(self, enabled: dict) -> None:
        with self.lock:
            for job, (_, stop, _) in self.jobs.items():
                config = self.store.get_crawl(job)["config"]
                if ((config.get("allow_private") and not enabled["private"]) or
                        (config.get("render_js") and not enabled["browser"])):
                    stop.set()



    def reconcile_owners(self) -> None:
        with self.lock, self.store.lock:
            for job, (_, stop, owner) in self.jobs.items():
                if not owner:
                    continue
                row = self.store.db.execute("""SELECT u.active,r.permissions FROM users u
                    JOIN roles r ON r.id=u.role_id WHERE u.id=?""", (owner,)).fetchone()
                perms = set(json.loads(row["permissions"])) if row and row["active"] else set()
                config = self.store.get_crawl(job)["config"]
                if ("crawl.run" not in perms or
                    (config.get("allow_private") and "crawl.private" not in perms) or
                    (config.get("render_js") and "crawl.browser" not in perms)):
                    stop.set()


    def event(self, name: str, detail: dict | None = None) -> None:
        import time
        with self.store.lock, self.store.db:
            self.store.db.execute("INSERT INTO operations(event,detail,created) VALUES(?,?,?)",
                                  (name, json.dumps(detail or {}), time.time()))
            self.store.db.execute("DELETE FROM operations WHERE id NOT IN "
                                  "(SELECT id FROM operations ORDER BY id DESC LIMIT 1000)")
        log.info("operation=%s detail=%s", name, detail or {})

    def operations(self) -> list[dict]:
        with self.store.lock:
            return [dict(r) | {"detail": json.loads(r["detail"])} for r in self.store.db.execute(
                "SELECT * FROM operations ORDER BY id DESC LIMIT 200")]

