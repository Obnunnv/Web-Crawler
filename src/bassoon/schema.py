"""Versioned database migrations and built-in role definitions."""
import json
import sqlite3

OPERATOR = frozenset({"crawl.create", "crawl.read", "crawl.run", "crawl.share", "crawl.delete"})
ADMIN = OPERATOR | frozenset({"admin.users", "admin.roles", "admin.settings", "admin.audit",
                             "admin.health", "admin.migrate", "crawl.private", "crawl.browser"})
PERMISSIONS = ADMIN


def migrate_v2(db: sqlite3.Connection) -> None:
    db.executescript("""
    BEGIN IMMEDIATE;
    CREATE TABLE roles(id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, permissions TEXT NOT NULL,
      builtin INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE users(id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
      display_name TEXT NOT NULL, password_hash TEXT NOT NULL, role_id TEXT NOT NULL REFERENCES roles(id),
      active INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL);
    CREATE TABLE sessions(token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
      created REAL NOT NULL, last_seen REAL NOT NULL, expires REAL NOT NULL);
    CREATE INDEX sessions_user ON sessions(user_id);
    CREATE TABLE login_attempts(bucket TEXT NOT NULL, created REAL NOT NULL);
    CREATE INDEX login_attempts_bucket ON login_attempts(bucket,created);
    CREATE TABLE audit(id INTEGER PRIMARY KEY, actor_id TEXT REFERENCES users(id), action TEXT NOT NULL,
      target TEXT, detail TEXT NOT NULL, created REAL NOT NULL);
    CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE operations(id INTEGER PRIMARY KEY, event TEXT NOT NULL, detail TEXT NOT NULL, created REAL NOT NULL);
    ALTER TABLE crawls ADD COLUMN owner_id TEXT REFERENCES users(id);
    CREATE INDEX crawls_owner ON crawls(owner_id,created);
    CREATE INDEX pages_url_fetched ON pages(url,fetched);
    CREATE TABLE shares(crawl TEXT REFERENCES crawls(id), user_id TEXT REFERENCES users(id),
      permission TEXT NOT NULL CHECK(permission IN ('read','run')), PRIMARY KEY(crawl,user_id));
    CREATE TABLE observations_v2(owner_id TEXT NOT NULL, url TEXT NOT NULL, fingerprint TEXT NOT NULL,
      PRIMARY KEY(owner_id,url));
    INSERT INTO observations_v2 SELECT '__legacy__',url,fingerprint FROM observations;
    DROP TABLE observations;
    ALTER TABLE observations_v2 RENAME TO observations;
    PRAGMA user_version=2;
    """)
    with db:
        db.executemany("INSERT INTO roles VALUES(?,?,?,1)", [
            ("admin", "Administrator", json.dumps(sorted(ADMIN))),
            ("operator", "Operator", json.dumps(sorted(OPERATOR))),
        ])

    db.commit()




