from __future__ import annotations

import hashlib
import secrets
import sqlite3
import time
from pathlib import Path


class Store:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;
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
        if __import__("os").name != "nt":
            path.chmod(0o600)

    def one(self, query: str, args=()) -> dict | None:
        row = self.db.execute(query, args).fetchone()
        return dict(row) if row else None

    def all(self, query: str, args=()) -> list[dict]:
        return [dict(row) for row in self.db.execute(query, args).fetchall()]

    def session(self, scope: str, engine_token: str = "", duration: int = 30 * 86400) -> str:
        self.db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
        value = secrets.token_urlsafe(32)
        self.db.execute("INSERT INTO sessions VALUES (?,?,?,?)", (self.digest(value), scope, engine_token, time.time() + duration))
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
