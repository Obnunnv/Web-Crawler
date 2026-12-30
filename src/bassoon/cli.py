"""Authenticated command-line access and local server bootstrap."""
from __future__ import annotations

import argparse
import getpass
import json
import logging
import os
import signal
from pathlib import Path
import sys

from .config import Deployment
from .identity import Denied, Identity
from .service import CrawlService
from .storage import Store
from .workspace import NotFound, Workspace


def application_lock(db_path: str):
    from contextlib import contextmanager
    @contextmanager
    def acquire():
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
                    raise ValueError("Another process owns this database") from exc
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
                    raise ValueError("Another process owns this database") from exc
                try:
                    yield
                finally:
                    fcntl.flock(lock, fcntl.LOCK_UN)
    return acquire()


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bassoon", description="Local-first web crawler")
    p.add_argument("--db", default=os.environ.get("BASSOON_DB", "bassoon.sqlite"))
    p.add_argument("--user", default=os.environ.get("BASSOON_USER"))
    p.add_argument("--password-stdin", action="store_true", help="Read one password line from stdin")
    p.add_argument("--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)
    server = sub.add_parser("serve", help="Start the authenticated dashboard")
    server.add_argument("--port", type=int)
    server.add_argument("--host")
    init = sub.add_parser("init-admin", help="Create the first administrator")
    init.add_argument("username")
    init.add_argument("--adopt-legacy", action="store_true")
    adopt = sub.add_parser("adopt-legacy", help="Assign unowned legacy crawls to an account")
    adopt.add_argument("user_id")
    for name in ("create", "crawl"):
        cmd = sub.add_parser(name)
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


def read_password(stdin: bool, confirm: bool = False) -> str:
    if stdin:
        value = sys.stdin.readline(1027)
        if not value or len(value.rstrip("\r\n")) > 1024:
            raise ValueError("Invalid password input")
        return value.rstrip("\r\n")
    password = getpass.getpass("Password: ")
    if confirm and password != getpass.getpass("Confirm password: "):
        raise ValueError("Passwords do not match")
    return password


def main() -> None:
    args = parser().parse_args()
    level = "DEBUG" if args.verbose else os.environ.get("BASSOON_LOG_LEVEL", "INFO").upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise SystemExit("Invalid BASSOON_LOG_LEVEL")
    logging.basicConfig(level=getattr(logging, level),
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    store = service = None
    token = None
    try:
        Path(args.db).resolve().parent.mkdir(parents=True, exist_ok=True)
        store = Store(args.db)
        identity = Identity(store)
        if args.command == "init-admin":
            with application_lock(args.db):
                admin = identity.bootstrap(args.username, read_password(args.password_stdin, True))
                if args.adopt_legacy:
                    identity.adopt_legacy(admin["id"], admin["id"])
                print(admin["id"])
            return
        if args.command == "serve":
            from .web import serve
            def interrupt(signum, frame):
                raise KeyboardInterrupt
            signal.signal(signal.SIGTERM, interrupt)
            env = dict(os.environ)
            if args.host:
                env["BASSOON_HOST"] = args.host
            deployment = Deployment.from_env(env, port=args.port)
            with application_lock(args.db):
                service = CrawlService(store)
                try:
                    serve(service, deployment)
                finally:
                    service.close()
            return
        if not args.user:
            raise ValueError("Supply --user or BASSOON_USER")
        token, actor = identity.login(args.user, read_password(args.password_stdin), "local-cli")
        actor_id = actor["id"]
        owns_jobs = args.command in {"crawl", "run"}
        if owns_jobs:
            with application_lock(args.db):
                service = CrawlService(store)
                try:
                    deployment = Deployment.from_env()
                    ws = Workspace(service, identity, allow_private=deployment.allow_private,
                                   allow_browser=deployment.allow_browser)
                    if args.command == "crawl":
                        job = ws.create(actor_id, {"seeds": args.seeds, "max_depth": args.depth,
                            "max_pages": args.pages, "concurrency": args.concurrency, "delay": args.delay,
                            "subdomains": args.subdomains, "allow_private": args.allow_private,
                            "render_js": args.render_js, "user_agent": args.user_agent})
                        print(job, flush=True)
                    else:
                        job = args.job
                    ws.start(actor_id, job)
                    with service.lock:
                        entry = service.jobs.get(job)
                    if entry:
                        entry[0].join()
                finally:
                    service.close()
        else:
            service = CrawlService(store, recover=False)
            deployment = Deployment.from_env()
            ws = Workspace(service, identity, allow_private=deployment.allow_private,
                           allow_browser=deployment.allow_browser)
            if args.command == "status":
                print(json.dumps(ws.list(actor_id), indent=2))
            elif args.command == "create":
                job = ws.create(actor_id, {"seeds": args.seeds, "max_depth": args.depth,
                    "max_pages": args.pages, "concurrency": args.concurrency, "delay": args.delay,
                    "subdomains": args.subdomains, "allow_private": args.allow_private,
                    "render_js": args.render_js, "user_agent": args.user_agent})
                print(job)
            elif args.command == "revisit":
                print(ws.revisit(actor_id, args.job))
            elif args.command == "adopt-legacy":
                print(identity.adopt_legacy(actor_id, args.user_id))
            elif args.command == "search":
                ws.get(actor_id, args.job)
                print(json.dumps(store.search(args.job, args.query), ensure_ascii=False, indent=2))
            elif args.command == "export":
                ws.get(actor_id, args.job)
                identity.audit(actor_id, "crawl.export", args.job, {"format": args.format})
                for chunk in service.export(args.job, args.format):
                    sys.stdout.write(chunk)
    except KeyboardInterrupt:
        print("Interrupted. The job can be resumed.", file=sys.stderr)
        raise SystemExit(130)
    except (Denied, NotFound, ValueError, KeyError, TypeError, OSError) as exc:
        print(f"bassoon: {str(exc) or 'Access denied'}", file=sys.stderr)
        raise SystemExit(2)
    finally:
        if token and store:
            identity.logout(token)
        if store:
            store.close()



