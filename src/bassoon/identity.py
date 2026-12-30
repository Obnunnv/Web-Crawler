"""Local identities, role permissions, sessions and audit records."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import time
import uuid

from .schema import ADMIN, OPERATOR, PERMISSIONS
from .storage import Store


class Denied(Exception):
    pass


def password_hash(password: str) -> str:
    if not isinstance(password, str) or not 12 <= len(password) <= 1024:
        raise ValueError("Password must contain 12 to 1024 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        if not isinstance(password, str) or len(password) > 1024:
            return False
        algorithm, rounds, salt, digest = encoded.split("$")
        if algorithm != "pbkdf2_sha256" or not 100_000 <= int(rounds) <= 2_000_000:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(actual.hex(), digest)
    except (ValueError, TypeError):
        return False


DUMMY = "pbkdf2_sha256$600000$" + "00" * 16 + "$" + "00" * 32


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_token(token: str) -> str:
    return hmac.new(token.encode(), b"bassoon-csrf-v1", hashlib.sha256).hexdigest()


def username_value(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{3,64}", value):
        raise ValueError("Username must be 3–64 letters, digits, dots, underscores or hyphens")
    return value.lower()


class Identity:
    def __init__(self, store: Store, session_seconds: int = 43200, idle_seconds: int = 1800):
        self.store = store
        self.db = store.db
        self.lock = store.lock
        self.login_lock = threading.Lock()
        self.session_seconds = session_seconds
        self.idle_seconds = idle_seconds

    def _audit(self, actor: str | None, action: str, target: str | None = None, detail=None):
        self.db.execute("INSERT INTO audit(actor_id,action,target,detail,created) VALUES(?,?,?,?,?)",
                        (actor, action, target, json.dumps(detail or {}), time.time()))

    def audit(self, actor: str | None, action: str, target: str | None = None, detail=None):
        with self.lock, self.db:
            self._audit(actor, action, target, detail)

    def user(self, user_id: str) -> dict:
        with self.lock:
            row = self.db.execute("""SELECT u.id,u.username,u.display_name,u.role_id,u.active,
                r.permissions FROM users u JOIN roles r ON r.id=u.role_id WHERE u.id=?""",
                (user_id,)).fetchone()
            if not row:
                raise Denied("Access denied")
            result = dict(row)
            result["permissions"] = json.loads(result["permissions"])
            result["active"] = bool(result["active"])
            return result

    def require(self, actor: str, permission: str) -> dict:
        user = self.user(actor)
        if not user["active"] or permission not in user["permissions"]:
            raise Denied("Permission denied")
        return user

    def _insert_user(self, username: str, encoded: str, role: str, display: str | None = None) -> dict:
        uid = uuid.uuid4().hex
        try:
            self.db.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?)",
                            (uid, username, display or username, encoded, role, 1, time.time()))
        except Exception as exc:
            import sqlite3
            if isinstance(exc, sqlite3.IntegrityError):
                raise ValueError("Username or role is invalid") from exc
            raise
        return self.user(uid)

    def bootstrap(self, username: str, password: str) -> dict:
        username = username_value(username)
        encoded = password_hash(password)
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise ValueError("Accounts already exist. Use an administrator to create users.")
            user = self._insert_user(username, encoded, "admin")
            self._audit(user["id"], "account.bootstrap", user["id"])
            return user

    def _role_permissions(self, role: str) -> set[str]:
        row = self.db.execute("SELECT permissions FROM roles WHERE id=?", (role,)).fetchone()
        if not row:
            raise ValueError("Unknown role")
        return set(json.loads(row[0]))

    def _assignable(self, actor: str, role: str) -> None:
        user = self.require(actor, "admin.users")
        if not self._role_permissions(role) <= set(user["permissions"]):
            raise Denied("Cannot assign a role with permissions you lack")

    def create_user(self, actor: str, username: str, password: str, role: str = "operator") -> dict:
        self.require(actor, "admin.users")
        username = username_value(username)
        encoded = password_hash(password)
        with self.lock, self.db:
            self._assignable(actor, role)
            user = self._insert_user(username, encoded, role)
            self._audit(actor, "user.create", user["id"], {"role": role})
            return user

    def update_user(self, actor: str, target: str, *, active: bool | None = None,
                    role: str | None = None, password: str | None = None) -> dict:
        self.require(actor, "admin.users")
        encoded = password_hash(password) if password is not None else None
        if active is not None and not isinstance(active, bool):
            raise ValueError("active must be boolean")
        with self.lock, self.db:
            self.require(actor, "admin.users")
            old = self.user(target)
            if not set(old["permissions"]) <= set(self.user(actor)["permissions"]):
                raise Denied("Cannot manage an account with permissions you lack")
            if target == actor and (active is not None or role is not None or encoded is not None):
                raise ValueError("Use the profile screen to change your own account")
            if role is not None:
                self._assignable(actor, role)
            if old["role_id"] == "admin" and old["active"] and (active is False or
                    (role is not None and role != "admin")):
                n = self.db.execute("SELECT count(*) FROM users WHERE role_id='admin' AND active=1").fetchone()[0]
                if n <= 1:
                    raise ValueError("The last active administrator cannot be removed")
            if active is not None:
                self.db.execute("UPDATE users SET active=? WHERE id=?", (int(active), target))
            if role is not None:
                self.db.execute("UPDATE users SET role_id=? WHERE id=?", (role, target))
            if encoded:
                self.db.execute("UPDATE users SET password_hash=? WHERE id=?", (encoded, target))
            self.db.execute("DELETE FROM sessions WHERE user_id=?", (target,))
            self._audit(actor, "user.update", target, {"active": active, "role": role, "password_reset": bool(encoded)})
            return self.user(target)

    def login(self, username: str, password: str, address: str) -> tuple[str, dict]:
        try:
            name = username_value(username)
        except ValueError:
            name = "!invalid"
        buckets = ["user:" + token_hash(name), "ip:" + token_hash(address)]
        with self.login_lock:
            now = time.time()
            with self.lock, self.db:
                self.db.execute("DELETE FROM sessions WHERE expires<=? OR last_seen<=?",
                                (now, now - self.idle_seconds))
                self.db.execute("DELETE FROM login_attempts WHERE created<?", (now - 900,))
                counts = [self.db.execute("SELECT count(*) FROM login_attempts WHERE bucket=?",
                                          (b,)).fetchone()[0] for b in buckets]
                if counts[0] >= 10 or counts[1] >= 30:
                    raise Denied("Login temporarily unavailable")
                row = self.db.execute("SELECT id,password_hash,active FROM users WHERE username=?",
                                      (name,)).fetchone()
            ok = verify_password(password, row["password_hash"] if row else DUMMY)
            with self.lock, self.db:
                current = self.db.execute("SELECT password_hash,active FROM users WHERE id=?",
                                          (row["id"],)).fetchone() if row else None
                if not ok or not current or not current["active"] or current["password_hash"] != row["password_hash"]:
                    self.db.executemany("INSERT INTO login_attempts VALUES(?,?)", [(b, now) for b in buckets])
                    self._audit(None, "login.failed", None, {"address_hash": buckets[1]})
                    self.db.commit()  # Preserve throttling and audit records on denial.
                    raise Denied("Invalid credentials or login temporarily unavailable")
                token = secrets.token_urlsafe(32)
                self.db.execute("INSERT INTO sessions VALUES(?,?,?,?,?)",
                                (token_hash(token), row["id"], now, now, now + self.session_seconds))
                self.db.execute("DELETE FROM login_attempts WHERE bucket=?", (buckets[0],))
                self._audit(row["id"], "login.success")
                return token, self.user(row["id"])

    def session(self, token: str, *, touch: bool = False) -> dict | None:
        if not isinstance(token, str) or not 30 <= len(token) <= 100:
            return None
        now = time.time()
        with self.lock, self.db:
            row = self.db.execute("SELECT * FROM sessions WHERE token_hash=?", (token_hash(token),)).fetchone()
            if not row:
                return None
            user = self.user(row["user_id"])
            if not user["active"] or row["expires"] <= now or row["last_seen"] + self.idle_seconds <= now:
                self.db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(token),))
                return None
            if touch and now - row["last_seen"] >= 30:
                self.db.execute("UPDATE sessions SET last_seen=? WHERE token_hash=?", (now, token_hash(token)))
            return user

    def logout(self, token: str) -> None:
        user = self.session(token)
        with self.lock, self.db:
            self.db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(token),))
            if user:
                self._audit(user["id"], "logout")

    def profile(self, actor: str, display_name: str, old_password: str | None = None,
                new_password: str | None = None) -> dict:
        if not isinstance(display_name, str) or not 1 <= len(display_name.strip()) <= 100:
            raise ValueError("Display name must contain 1 to 100 characters")
        encoded = password_hash(new_password) if new_password is not None else None
        with self.lock, self.db:
            user = self.user(actor)
            if not user["active"]:
                raise Denied("Access denied")
            if encoded:
                old = self.db.execute("SELECT password_hash FROM users WHERE id=?", (actor,)).fetchone()[0]
                if not verify_password(old_password or "", old):
                    raise Denied("Current password is incorrect")
                self.db.execute("UPDATE users SET password_hash=? WHERE id=?", (encoded, actor))
                self.db.execute("DELETE FROM sessions WHERE user_id=?", (actor,))
            self.db.execute("UPDATE users SET display_name=? WHERE id=?", (display_name.strip(), actor))
            self._audit(actor, "profile.update", actor, {"password_changed": bool(encoded)})
            return self.user(actor)

    def users(self, actor: str) -> list[dict]:
        self.require(actor, "admin.users")
        with self.lock:
            ids = [r[0] for r in self.db.execute("SELECT id FROM users ORDER BY username")]
            return [self.user(i) for i in ids]

    def roles(self, actor: str) -> list[dict]:
        self.require(actor, "admin.roles")
        with self.lock:
            return [dict(r) | {"permissions": json.loads(r["permissions"])}
                    for r in self.db.execute("SELECT * FROM roles ORDER BY name")]

    def save_role(self, actor: str, name: str, permissions: list[str], role_id: str | None = None) -> str:
        user = self.require(actor, "admin.roles")
        if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or
                not isinstance(permissions, list) or not all(isinstance(p, str) for p in permissions)):
            raise ValueError("Invalid role")
        perms = set(permissions)
        if not perms <= PERMISSIONS or not perms <= set(user["permissions"]):
            raise Denied("Cannot grant permissions you lack")
        with self.lock, self.db:
            self.require(actor, "admin.roles")
            if role_id:
                row = self.db.execute("SELECT builtin FROM roles WHERE id=?", (role_id,)).fetchone()
                if not row or row[0]:
                    raise ValueError("Built-in or unknown role cannot be changed")
                if not self._role_permissions(role_id) <= set(self.user(actor)["permissions"]):
                    raise Denied("Cannot manage a role with permissions you lack")
            else:
                role_id = uuid.uuid4().hex
            import sqlite3
            try:
                self.db.execute("""INSERT INTO roles VALUES(?,?,?,0) ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,permissions=excluded.permissions""",
                    (role_id, name.strip(), json.dumps(sorted(perms))))
            except sqlite3.IntegrityError as exc:
                raise ValueError("Role name already exists") from exc
            self._audit(actor, "role.save", role_id, {"permissions": sorted(perms)})
            return role_id

    def adopt_legacy(self, actor: str, target: str) -> int:
        self.require(actor, "admin.migrate")
        with self.lock, self.db:
            if not self.user(target)["active"]:
                raise ValueError("Target account is inactive")
            count = self.db.execute("UPDATE crawls SET owner_id=? WHERE owner_id IS NULL", (target,)).rowcount
            rows = self.db.execute("""SELECT p.url,p.fingerprint FROM pages p JOIN crawls c ON c.id=p.crawl
                WHERE c.owner_id=? ORDER BY p.fetched""", (target,)).fetchall()
            for row in rows:
                self.db.execute("""INSERT INTO observations VALUES(?,?,?) ON CONFLICT(owner_id,url)
                    DO UPDATE SET fingerprint=excluded.fingerprint""", (target, row[0], row[1]))
            self._audit(actor, "legacy.adopt", target, {"crawls": count})
            return count

    def audit_log(self, actor: str, limit: int = 100) -> list[dict]:
        self.require(actor, "admin.audit")
        with self.lock:
            return [dict(r) | {"detail": json.loads(r["detail"])} for r in self.db.execute(
                "SELECT * FROM audit ORDER BY id DESC LIMIT ?", (min(500, max(1, limit)),))]



    def role_options(self, actor: str) -> list[dict]:
        user = self.require(actor, "admin.users")
        with self.lock:
            rows = self.db.execute("SELECT id,name,permissions,builtin FROM roles ORDER BY name")
            return [dict(r) | {"permissions": json.loads(r["permissions"])} for r in rows
                    if set(json.loads(r["permissions"])) <= set(user["permissions"])]



