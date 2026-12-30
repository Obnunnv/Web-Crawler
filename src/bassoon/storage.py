"""Durable storage boundary. SQL is confined to this module."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import uuid
from typing import Any, Protocol

Row = dict[str, Any]


class Storage(Protocol):
    def create_crawl(self, config: Row, owner_id: str | None = None) -> str: ...
    def enqueue(self, crawl: str, url: str, depth: int, max_discovered: int | None = None) -> None: ...
    def claim(self, crawl: str, now: float | None = None, lease_seconds: float = 120,
              max_pages: int = 1000) -> Row | None: ...
    def save_page(self, crawl: str, url: str, page: Row, **kwargs: Any) -> None: ...
    def fail(self, crawl: str, url: str, token: str, message: str,
             retry_at: float | None = None) -> None: ...
    def release(self, crawl: str, url: str, token: str) -> None: ...
    def pending(self, crawl: str, max_pages: int) -> bool: ...
    def set_status(self, crawl: str, status: str) -> None: ...
    def get_crawl(self, crawl: str) -> Row: ...
    def list_crawls(self) -> list[Row]: ...
    def pages(self, crawl: str, limit: int = 10000, offset: int = 0) -> list[Row]: ...
    def search(self, crawl: str, query: str, limit: int = 50) -> list[Row]: ...
    def stats(self, crawl: str) -> Row: ...
    def revisit(self, source: str, config: Row, owner_id: str | None = None) -> str: ...
    def recover_interrupted(self) -> None: ...
    def delete_crawl(self, crawl: str) -> None: ...


def fingerprint(page: Row) -> str:
    # Whitespace changes alone should not trigger a content change.
    content = [" ".join(str(page.get(k, "")).split()) for k in ("title", "text")]
    return hashlib.sha256(json.dumps(content, ensure_ascii=False).encode()).hexdigest()


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA journal_mode=WAL")
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version > 2:
                raise RuntimeError("Database schema is newer than this application")
            if version == 0:
                self.db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE crawls(id TEXT PRIMARY KEY, config TEXT NOT NULL,
                  status TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
                CREATE TABLE frontier(crawl TEXT REFERENCES crawls(id), url TEXT,
                  depth INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
                  eligible REAL NOT NULL DEFAULT 0, lease REAL, token TEXT,
                  started REAL, attempts INTEGER NOT NULL DEFAULT 0, error TEXT,
                  PRIMARY KEY(crawl,url));
                CREATE INDEX frontier_ready ON frontier(crawl,state,eligible,depth);
                CREATE TABLE pages(id INTEGER PRIMARY KEY, crawl TEXT REFERENCES crawls(id),
                  url TEXT NOT NULL, final_url TEXT, title TEXT, text TEXT, data TEXT NOT NULL,
                  fingerprint TEXT NOT NULL, change TEXT NOT NULL, fetched REAL NOT NULL,
                  UNIQUE(crawl,url));
                CREATE TABLE observations(url TEXT PRIMARY KEY, fingerprint TEXT NOT NULL);
                CREATE TABLE links(crawl TEXT REFERENCES crawls(id), source TEXT, target TEXT,
                  internal INTEGER, PRIMARY KEY(crawl,source,target));
                CREATE TABLE errors(id INTEGER PRIMARY KEY, crawl TEXT REFERENCES crawls(id),
                  url TEXT, message TEXT, created REAL);
                CREATE VIRTUAL TABLE pages_fts USING fts5(title, text, content='pages',
                  content_rowid='id');
                CREATE TRIGGER pages_ai AFTER INSERT ON pages BEGIN
                  INSERT INTO pages_fts(rowid,title,text) VALUES(new.id,new.title,new.text);
                END;
                CREATE TRIGGER pages_ad AFTER DELETE ON pages BEGIN
                  INSERT INTO pages_fts(pages_fts,rowid,title,text)
                    VALUES('delete',old.id,old.title,old.text);
                END;
                CREATE TRIGGER pages_au AFTER UPDATE ON pages BEGIN
                  INSERT INTO pages_fts(pages_fts,rowid,title,text)
                    VALUES('delete',old.id,old.title,old.text);
                  INSERT INTO pages_fts(rowid,title,text) VALUES(new.id,new.title,new.text);
                END;
                PRAGMA user_version=1;
                COMMIT;
                """)
                version = 1
            if version < 2:
                from .schema import migrate_v2
                migrate_v2(self.db)

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def create_crawl(self, config: Row, owner_id: str | None = None) -> str:
        crawl = uuid.uuid4().hex
        now = time.time()
        with self.lock, self.db:
            self.db.execute("INSERT INTO crawls(id,config,status,created,updated,owner_id) VALUES(?,?,?,?,?,?)",
                            (crawl, json.dumps(config), "paused", now, now, owner_id))
        return crawl

    def get_crawl(self, crawl: str) -> Row:
        with self.lock:
            row = self.db.execute("SELECT * FROM crawls WHERE id=?", (crawl,)).fetchone()
            if row is None:
                raise KeyError(crawl)
            result = dict(row)
            result["config"] = json.loads(result["config"])
            return result

    def list_crawls(self) -> list[Row]:
        with self.lock:
            ids = [r[0] for r in self.db.execute("SELECT id FROM crawls ORDER BY created DESC")]
            return [self.get_crawl(i) for i in ids]

    def set_status(self, crawl: str, status: str) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE crawls SET status=?,updated=? WHERE id=?",
                            (status, time.time(), crawl))

    def enqueue(self, crawl: str, url: str, depth: int, max_discovered: int | None = None) -> None:
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._enqueue(crawl, url, depth, max_discovered)

    def _enqueue(self, crawl: str, url: str, depth: int, cap: int | None) -> None:
        exists = self.db.execute("SELECT 1 FROM frontier WHERE crawl=? AND url=?",
                                 (crawl, url)).fetchone()
        if exists:
            self.db.execute("UPDATE frontier SET depth=min(depth,?) WHERE crawl=? AND url=?",
                            (depth, crawl, url))
        elif cap is None or self.db.execute("SELECT count(*) FROM frontier WHERE crawl=?",
                                            (crawl,)).fetchone()[0] < cap:
            self.db.execute("INSERT INTO frontier(crawl,url,depth) VALUES(?,?,?)", (crawl, url, depth))

    def claim(self, crawl: str, now: float | None = None, lease_seconds: float = 120,
              max_pages: int = 1000) -> Row | None:
        now = time.time() if now is None else now
        token = uuid.uuid4().hex
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("""UPDATE frontier SET state='pending',token=NULL,lease=NULL
                WHERE crawl=? AND state='leased' AND lease<=?""", (crawl, now))
            count = self.db.execute("SELECT count(*) FROM frontier WHERE crawl=? AND started IS NOT NULL",
                                    (crawl,)).fetchone()[0]
            # Finish each breadth-first layer before claiming a deeper URL. This preserves
            # shortest-path depth even when requests complete out of order.
            depth = self.db.execute("""SELECT min(depth) FROM frontier WHERE crawl=?
                AND state IN ('pending','leased') AND (started IS NOT NULL OR ?<?)""",
                (crawl, count, max_pages)).fetchone()[0]
            row = self.db.execute("""SELECT * FROM frontier WHERE crawl=? AND state='pending'
                AND eligible<=? AND depth=? AND (started IS NOT NULL OR ?<?)
                ORDER BY eligible,url LIMIT 1""", (crawl, now, depth, count, max_pages)).fetchone()
            if row is None:
                return None
            self.db.execute("""UPDATE frontier SET state='leased',lease=?,token=?,
                started=coalesce(started,?),attempts=attempts+1 WHERE crawl=? AND url=?""",
                (now + lease_seconds, token, now, crawl, row["url"]))
            result = dict(row)
            result.update(token=token, attempts=row["attempts"] + 1)
            return result

    def save_page(self, crawl: str, url: str, page: Row, *, token: str | None = None,
                  links: list[tuple[str, bool]] | None = None, depth: int = 0,
                  enqueue_links: list[str] | None = None,
                  max_discovered: int | None = None) -> None:
        digest = fingerprint(page)
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if token is not None:
                self._check_token(crawl, url, token)
            owner = self.db.execute("SELECT owner_id FROM crawls WHERE id=?", (crawl,)).fetchone()[0] or "__legacy__"
            prior = self.db.execute("SELECT fingerprint FROM observations WHERE owner_id=? AND url=?", (owner, url)).fetchone()
            change = "new" if prior is None else ("unchanged" if prior[0] == digest else "changed")
            self.db.execute("""INSERT INTO pages(crawl,url,final_url,title,text,data,fingerprint,change,fetched)
                VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(crawl,url) DO UPDATE SET
                final_url=excluded.final_url,title=excluded.title,text=excluded.text,data=excluded.data,
                fingerprint=excluded.fingerprint,change=excluded.change,fetched=excluded.fetched""",
                (crawl, url, page.get("final_url", url), page.get("title", ""), page.get("text", ""),
                 json.dumps(page, ensure_ascii=False), digest, change, time.time()))
            self.db.execute("""INSERT INTO observations VALUES(?,?,?) ON CONFLICT(owner_id,url)
                DO UPDATE SET fingerprint=excluded.fingerprint""", (owner, url, digest))
            for target, internal in links or []:
                self.db.execute("INSERT OR IGNORE INTO links VALUES(?,?,?,?)",
                                (crawl, url, target, int(internal)))
            count = self.db.execute("SELECT count(*) FROM frontier WHERE crawl=?", (crawl,)).fetchone()[0]
            for target in enqueue_links or []:
                if max_discovered is None or count < max_discovered:
                    inserted = self.db.execute(
                        "INSERT OR IGNORE INTO frontier(crawl,url,depth) VALUES(?,?,?)",
                        (crawl, target, depth + 1)).rowcount
                    count += inserted
                self.db.execute("UPDATE frontier SET depth=min(depth,?) WHERE crawl=? AND url=?",
                                (depth + 1, crawl, target))
            self.db.execute("""UPDATE frontier SET state='completed',token=NULL,lease=NULL
                WHERE crawl=? AND url=?""", (crawl, url))

    def _check_token(self, crawl: str, url: str, token: str) -> None:
        row = self.db.execute("""SELECT 1 FROM frontier WHERE crawl=? AND url=?
            AND state='leased' AND token=?""", (crawl, url, token)).fetchone()
        if row is None:
            raise RuntimeError("Lease no longer owned")

    def fail(self, crawl: str, url: str, token: str, message: str,
             retry_at: float | None = None) -> None:
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._check_token(crawl, url, token)
            self.db.execute("""UPDATE frontier SET state=?,eligible=?,error=?,token=NULL,lease=NULL
                WHERE crawl=? AND url=?""",
                ("pending" if retry_at is not None else "failed", retry_at or 0, message, crawl, url))
            self.db.execute("INSERT INTO errors(crawl,url,message,created) VALUES(?,?,?,?)",
                            (crawl, url, message, time.time()))

    def pending(self, crawl: str, max_pages: int) -> bool:
        with self.lock:
            count = self.db.execute("SELECT count(*) FROM frontier WHERE crawl=? AND started IS NOT NULL",
                                    (crawl,)).fetchone()[0]
            return self.db.execute("""SELECT 1 FROM frontier WHERE crawl=? AND
                (state='leased' OR (state='pending' AND (started IS NOT NULL OR ?<?))) LIMIT 1""",
                (crawl, count, max_pages)).fetchone() is not None

    def pages(self, crawl: str, limit: int = 10000, offset: int = 0) -> list[Row]:
        with self.lock:
            rows = self.db.execute("""SELECT * FROM pages WHERE crawl=? ORDER BY id
                LIMIT ? OFFSET ?""", (crawl, limit, offset)).fetchall()
            return [dict(r) | {"data": json.loads(r["data"])} for r in rows]

    def search(self, crawl: str, query: str, limit: int = 50) -> list[Row]:
        import re
        words = re.findall(r"\w+", query, re.UNICODE)
        if not words:
            return []
        match = " AND ".join('"' + word + '"' for word in words[:30])
        with self.lock:
            rows = self.db.execute("""SELECT p.* FROM pages_fts JOIN pages p ON p.id=pages_fts.rowid
                WHERE pages_fts MATCH ? AND p.crawl=? ORDER BY rank LIMIT ?""",
                (match, crawl, min(max(limit, 1), 500))).fetchall()
            return [dict(r) | {"data": json.loads(r["data"])} for r in rows]

    def stats(self, crawl: str) -> Row:
        from urllib.parse import urlsplit
        with self.lock:
            states = dict(self.db.execute("SELECT state,count(*) FROM frontier WHERE crawl=? GROUP BY state",
                                          (crawl,)).fetchall())
            changes = dict(self.db.execute("SELECT change,count(*) FROM pages WHERE crawl=? GROUP BY change",
                                           (crawl,)).fetchall())
            domains: dict[str, int] = {}
            for row in self.db.execute("SELECT url FROM pages WHERE crawl=?", (crawl,)):
                host = urlsplit(row[0]).hostname or ""
                domains[host] = domains.get(host, 0) + 1
            errors = [dict(r) for r in self.db.execute("""SELECT * FROM errors WHERE crawl=?
                ORDER BY id DESC LIMIT 100""", (crawl,))]
            edges = [dict(r) for r in self.db.execute("""SELECT source,target,internal FROM links
                WHERE crawl=? LIMIT 500""", (crawl,))]
            return {"states": states, "changes": changes, "domains": domains,
                    "errors": errors, "edges": edges}

    def revisit(self, source: str, config: Row, owner_id: str | None = None) -> str:
        self.get_crawl(source)
        crawl = self.create_crawl(config, owner_id)
        with self.lock, self.db:
            self.db.execute("""INSERT INTO frontier(crawl,url,depth)
                SELECT ?,url,depth FROM frontier WHERE crawl=?""", (crawl, source))
        return crawl


    def recover_interrupted(self) -> None:
        # The caller must hold the process-wide application lock.
        with self.lock, self.db:
            self.db.execute("UPDATE crawls SET status='paused',updated=? WHERE status='running'",
                            (time.time(),))
            self.db.execute("""UPDATE frontier SET state='pending',token=NULL,lease=NULL
                WHERE state='leased'""")



    def release(self, crawl: str, url: str, token: str) -> None:
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._check_token(crawl, url, token)
            self.db.execute("""UPDATE frontier SET state='pending',token=NULL,lease=NULL,
                attempts=max(0,attempts-1) WHERE crawl=? AND url=?""", (crawl, url))







    def delete_crawl(self, crawl: str) -> None:
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT owner_id,status FROM crawls WHERE id=?", (crawl,)).fetchone()
            if not row or row["status"] == "running":
                raise ValueError("Crawl is missing or running")
            owner = row["owner_id"]
            for table in ("shares", "links", "errors", "frontier", "pages"):
                self.db.execute(f"DELETE FROM {table} WHERE crawl=?", (crawl,))
            self.db.execute("DELETE FROM crawls WHERE id=?", (crawl,))
            if owner:
                self.db.execute("DELETE FROM observations WHERE owner_id=?", (owner,))
                self.db.execute("""INSERT INTO observations(owner_id,url,fingerprint)
                    SELECT ?,url,fingerprint FROM (
                      SELECT p.url,p.fingerprint,ROW_NUMBER() OVER
                      (PARTITION BY p.url ORDER BY p.fetched DESC,p.id DESC) AS rn
                      FROM pages p JOIN crawls c ON c.id=p.crawl WHERE c.owner_id=?
                    ) WHERE rn=1""", (owner, owner))


