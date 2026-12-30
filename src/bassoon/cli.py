"""Command-line entry point for local operation."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import asyncio
import json
import logging
import os
from pathlib import Path
import sys

from .engine import CrawlConfig, Crawler
from .service import CrawlService
from .storage import Store


@contextmanager
def application_lock(db_path: str):
    """One job-owning process per database; readers may run separately."""
    lock_path = Path(str(Path(db_path).resolve()) + ".lock")
    with lock_path.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            if lock.tell() == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ValueError("Another crawler process owns this database") from exc
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("Another crawler process owns this database") from exc
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bassoon", description="Local-first web crawler")
    p.add_argument("--db", default="bassoon.sqlite", help="SQLite database path")
    p.add_argument("--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)
    server = sub.add_parser("serve", help="Start the loopback dashboard")
    server.add_argument("--port", type=int, default=8080)
    for name in ("create", "crawl"):
        cmd = sub.add_parser(name, help="Create a job" + (" and run it" if name == "crawl" else ""))
        cmd.add_argument("seeds", nargs="+")
        cmd.add_argument("--depth", type=int, default=3)
        cmd.add_argument("--pages", type=int, default=1000)
        cmd.add_argument("--concurrency", type=int, default=10)
        cmd.add_argument("--delay", type=float, default=1)
        cmd.add_argument("--subdomains", action="store_true")
        cmd.add_argument("--allow-private", action="store_true")
        cmd.add_argument("--render-js", action="store_true")
        cmd.add_argument("--user-agent", default="MiniatureBassoon/0.1")
    for name in ("run", "revisit"):
        sub.add_parser(name).add_argument("job")
    sub.add_parser("status")
    search = sub.add_parser("search")
    search.add_argument("job")
    search.add_argument("query")
    export = sub.add_parser("export")
    export.add_argument("job")
    export.add_argument("--format", choices=["json", "jsonl", "csv"], default="jsonl")
    return p


def main() -> None:
    args = parser().parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    store = None
    try:
        Path(args.db).resolve().parent.mkdir(parents=True, exist_ok=True)
        store = Store(args.db)
        if args.command == "status":
            print(json.dumps(store.list_crawls(), indent=2))
        elif args.command == "search":
            store.get_crawl(args.job)
            print(json.dumps(store.search(args.job, args.query), ensure_ascii=False, indent=2))
        elif args.command == "export":
            store.get_crawl(args.job)
            # Reading exports does not recover or alter running jobs.
            service = object.__new__(CrawlService)
            service.store = store
            for chunk in service.export(args.job, args.format):
                sys.stdout.write(chunk)
        else:
            with application_lock(args.db):
                service = CrawlService(store)
                try:
                    if args.command == "serve":
                        from .web import serve
                        if not 1 <= args.port <= 65535:
                            raise ValueError("Port must be between 1 and 65535")
                        serve(service, args.port)
                    elif args.command == "revisit":
                        print(service.revisit(args.job))
                    else:
                        if args.command in {"create", "crawl"}:
                            job = service.create({
                                "seeds": args.seeds, "max_depth": args.depth,
                                "max_pages": args.pages, "concurrency": args.concurrency,
                                "delay": args.delay, "subdomains": args.subdomains,
                                "allow_private": args.allow_private, "render_js": args.render_js,
                                "user_agent": args.user_agent,
                            })
                            print(job, flush=True)
                            if args.command == "create":
                                return
                        else:
                            job = args.job
                        row = store.get_crawl(job)
                        if row["status"] == "completed":
                            raise ValueError("Job is complete. Create a revisit first.")
                        asyncio.run(Crawler(store).run(job, CrawlConfig(**row["config"])))
                finally:
                    service.close()
    except KeyboardInterrupt:
        print("Interrupted. The job can be resumed.", file=sys.stderr)
        raise SystemExit(130)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f"bassoon: {exc}", file=sys.stderr)
        raise SystemExit(2)
    finally:
        if store:
            store.close()

