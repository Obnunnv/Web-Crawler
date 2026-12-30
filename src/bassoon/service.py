"""Application operations shared by the CLI and dashboard."""
from __future__ import annotations

import csv
import io
import json
import logging
import threading
from typing import Iterator

from .engine import CrawlConfig, Crawler
from .storage import Store

log = logging.getLogger(__name__)


def csv_cell(value: object) -> str:
    text = str(value if value is not None else "")
    if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + text
    return text


class CrawlService:
    def __init__(self, store: Store):
        self.store = store
        self.lock = threading.RLock()
        self.thread: threading.Thread | None = None
        self.stop: threading.Event | None = None
        self.active: str | None = None
        self.store.recover_interrupted()

    def create(self, options: dict) -> str:
        config = CrawlConfig(**options)
        job = self.store.create_crawl(config.to_dict())
        for seed in config.seeds:
            self.store.enqueue(job, seed, 0)
        return job

    def revisit(self, job: str) -> str:
        config = self.store.get_crawl(job)["config"]
        return self.store.revisit(job, config)

    def start(self, job: str) -> None:
        import asyncio
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError("Another crawl is active")
            row = self.store.get_crawl(job)
            if row["status"] == "completed":
                raise ValueError("Create a revisit to crawl a completed job again")
            config = CrawlConfig(**row["config"])
            stop = threading.Event()
            self.stop = stop
            self.active = job
            def run() -> None:
                try:
                    asyncio.run(Crawler(self.store).run(job, config, stop))
                except Exception:
                    log.exception("Crawl %s stopped unexpectedly", job)
                    self.store.set_status(job, "paused")
                finally:
                    with self.lock:
                        self.active = None
            self.store.set_status(job, "running")
            self.thread = threading.Thread(target=run, name="crawl-worker", daemon=False)
            self.thread.start()

    def pause(self, job: str) -> None:
        self.store.get_crawl(job)
        with self.lock:
            if self.active != job or self.stop is None:
                raise ValueError("This crawl is not running")
            self.stop.set()

    def close(self) -> None:
        with self.lock:
            if self.stop:
                self.stop.set()
            thread = self.thread
        if thread:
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

