from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import time
from pathlib import Path


class Store:
    def __init__(self, path: Path):
        if os.name == "posix":
            path.touch(mode=0o600, exist_ok=True)
            path.chmod(0o600)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;
            PRAGMA busy_timeout=5000;
            PRAGMA synchronous=NORMAL;
            CREATE TABLE IF NOT EXISTS quota_reservations (
              user_id TEXT NOT NULL, id TEXT NOT NULL, path TEXT NOT NULL,
              size INTEGER NOT NULL, expires REAL NOT NULL, PRIMARY KEY(user_id,id)
            );
            CREATE TABLE IF NOT EXISTS upload_targets (
              user_id TEXT NOT NULL, id TEXT NOT NULL, path TEXT NOT NULL,
              original_name TEXT NOT NULL, name TEXT NOT NULL, fingerprint TEXT NOT NULL,
              completed INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL,
              PRIMARY KEY (user_id, id)
            );
            CREATE TABLE IF NOT EXISTS users (
              id TEXT PRIMARY KEY, username TEXT NOT NULL, username_key TEXT NOT NULL UNIQUE,
              password TEXT NOT NULL, prefixed INTEGER NOT NULL DEFAULT 1,
              avatar BLOB, updated REAL NOT NULL, created REAL NOT NULL,
              storage_limit INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS sessions (
              id TEXT PRIMARY KEY, scope TEXT NOT NULL, engine_token TEXT NOT NULL,
              expires REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS notes (
              id TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL,
              text TEXT NOT NULL, html TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
              created REAL NOT NULL, updated REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS shares (
              id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
              paths TEXT NOT NULL DEFAULT '[]', note_id TEXT,
              password TEXT NOT NULL DEFAULT '', salt TEXT NOT NULL DEFAULT '',
              created REAL NOT NULL, expires REAL NOT NULL DEFAULT 0
            );
        """)
        for table in ("sessions", "notes", "shares"):
            if "user_id" not in {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN user_id TEXT NOT NULL DEFAULT 'owner'")
            self.db.execute(f"CREATE INDEX IF NOT EXISTS {table}_user ON {table}(user_id)")
        if "storage_limit" not in {r[1] for r in self.db.execute("PRAGMA table_info(users)")}:
            self.db.execute("ALTER TABLE users ADD COLUMN storage_limit INTEGER NOT NULL DEFAULT 0")
        self.db.executescript("""
            CREATE INDEX IF NOT EXISTS sessions_expires ON sessions(expires);
            CREATE INDEX IF NOT EXISTS shares_note ON shares(note_id);
            CREATE INDEX IF NOT EXISTS upload_targets_path ON upload_targets(user_id,path,completed,updated);
        """)
        self.next_cleanup = 0.0
        self.cleanup()

    def cleanup(self):
        now = time.time()
        if now >= self.next_cleanup:
            self.db.execute("DELETE FROM upload_targets WHERE completed=1 AND updated<?", (now - 30 * 86400,))
            self.db.execute("DELETE FROM quota_reservations WHERE expires<?", (now,))
            self.next_cleanup = now + 3600

    def upstream_status(self, token, status):
        if token and status == 401:
            self.db.execute("DELETE FROM sessions WHERE engine_token=?", (token,))

    def one(self, query: str, args=()) -> dict | None:
        row = self.db.execute(query, args).fetchone()
        return dict(row) if row else None

    def all(self, query: str, args=()) -> list[dict]:
        return [dict(row) for row in self.db.execute(query, args).fetchall()]

    def session(self, scope: str, engine_token: str = "", duration: int = 30 * 86400, user_id: str = "owner") -> str:
        self.db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
        value = secrets.token_urlsafe(32)
        self.db.execute("INSERT INTO sessions (id,scope,engine_token,expires,user_id) VALUES (?,?,?,?,?)", (self.digest(value), scope, engine_token, time.time() + duration, user_id))
        return value

    @staticmethod
    def digest(value: str) -> str:
        return hashlib.sha256(value.encode()).hexdigest()

    def lookup(self, value: str, scope: str) -> dict | None:
        if not value or len(value) > 128:
            return None
        return self.one("SELECT * FROM sessions WHERE id=? AND scope=? AND expires>?", (self.digest(value), scope, time.time()))

    def close(self):
        self.db.close()
