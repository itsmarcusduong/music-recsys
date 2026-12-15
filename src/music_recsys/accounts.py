"""Local accounts, sessions and listening feedback for the web player (ADR-0007).

SQLite only; the database file is git-ignored. Nothing stored here is used to train or evaluate
the model.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

USERNAME = re.compile(r"^[a-z0-9_.-]{3,32}$")
MIN_PASSWORD = 8
SESSION_DAYS = 30
DAY = 86_400
RECENT_DAYS = 30  # the model's recent window (ADR-0004)
SKIP_DAYS = 7
PLAY_SECONDS = 10  # a play counts after this many seconds (enforced by the client)
SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}
KINDS = {"play", "skip", "like", "unlike", "dislike", "undislike", "seed"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY,
  username TEXT UNIQUE NOT NULL,
  salt BLOB NOT NULL,
  pw_hash BLOB NOT NULL,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  item_id INTEGER NOT NULL,
  kind TEXT NOT NULL,
  ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS events_account ON events(account_id, ts);
"""


class AuthError(ValueError):
    """Bad username, password or session."""


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, maxmem=64 * 1024 * 1024, **SCRYPT)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Account:
    id: int
    username: str
    created: float


@dataclass
class Feedback:
    """What an account's events mean for the model's input (ADR-0007, decision 4)."""

    profile: list[int]  # most recent first
    exclude: set[int]
    liked: list[int]  # most recent first
    disliked: list[int]
    plays: list[int]  # distinct, most recent first


class AccountStore:
    def __init__(self, path: str | Path, clock=time.time):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    # ---------- accounts and sessions ----------
    def register(self, username: str, password: str) -> Account:
        username = username.strip().lower()
        if not USERNAME.match(username):
            raise AuthError("username must be 3-32 characters: a-z, 0-9, _ . -")
        if len(password) < MIN_PASSWORD:
            raise AuthError(f"password must have at least {MIN_PASSWORD} characters")
        salt = secrets.token_bytes(16)
        now = self.clock()
        with self._lock:
            try:
                cur = self._db.execute(
                    "INSERT INTO accounts (username, salt, pw_hash, created) VALUES (?, ?, ?, ?)",
                    (username, salt, hash_password(password, salt), now),
                )
            except sqlite3.IntegrityError as e:
                raise AuthError("username already taken") from e
            self._db.commit()
        return Account(cur.lastrowid, username, now)

    def verify(self, username: str, password: str) -> Account:
        row = self._db.execute(
            "SELECT id, username, salt, pw_hash, created FROM accounts WHERE username = ?",
            (username.strip().lower(),),
        ).fetchone()
        # hash even for an unknown user, so both failures take the same time
        salt, stored = (row[2], row[3]) if row else (b"\0" * 16, b"")
        ok = hmac.compare_digest(hash_password(password, salt), stored)
        if not row or not ok:
            raise AuthError("wrong username or password")
        return Account(row[0], row[1], row[4])

    def new_session(self, account: Account) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._db.execute(
                "INSERT INTO sessions (token_hash, account_id, expires) VALUES (?, ?, ?)",
                (_token_hash(token), account.id, self.clock() + SESSION_DAYS * DAY),
            )
            self._db.commit()
        return token

    def account_for(self, token: str | None) -> Account | None:
        if not token:
            return None
        row = self._db.execute(
            "SELECT a.id, a.username, a.created, s.expires FROM sessions s "
            "JOIN accounts a ON a.id = s.account_id WHERE s.token_hash = ?",
            (_token_hash(token),),
        ).fetchone()
        if row is None:
            return None
        if row[3] < self.clock():
            self.end_session(token)
            return None
        return Account(row[0], row[1], row[2])

    def end_session(self, token: str | None) -> None:
        if not token:
            return
        with self._lock:
            self._db.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
            self._db.commit()

    # ---------- feedback ----------
    def add_event(self, account: Account, item_id: int, kind: str) -> None:
        if kind not in KINDS:
            raise ValueError(f"unknown event kind: {kind}")
        with self._lock:
            self._db.execute(
                "INSERT INTO events (account_id, item_id, kind, ts) VALUES (?, ?, ?, ?)",
                (account.id, int(item_id), kind, self.clock()),
            )
            self._db.commit()

    def events(self, account: Account) -> list[tuple[int, str, float]]:
        return self._db.execute(
            "SELECT item_id, kind, ts FROM events WHERE account_id = ? ORDER BY ts, id",
            (account.id,),
        ).fetchall()

    def feedback(self, account: Account) -> Feedback:
        return feedback_from_events(self.events(account), self.clock())


def feedback_from_events(events: list[tuple[int, str, float]], now: float) -> Feedback:
    """Apply the rules of ADR-0007 (decision 4) to events in time order."""
    last_use: dict[int, float] = {}  # play, like or onboarding pick: latest time
    plays: dict[int, float] = {}
    liked: dict[int, float] = {}
    disliked: dict[int, float] = {}
    skipped: dict[int, float] = {}
    picked: set[int] = set()
    ever: set[int] = set()
    for item, kind, ts in events:
        if kind in ("play", "seed"):
            last_use[item] = ts
            ever.add(item)
            if kind == "play":
                plays[item] = ts
            else:
                picked.add(item)
        elif kind == "like":
            liked[item] = ts
            last_use[item] = ts
            ever.add(item)
        elif kind == "unlike":
            liked.pop(item, None)
        elif kind == "dislike":
            disliked[item] = ts
            liked.pop(item, None)
        elif kind == "undislike":
            disliked.pop(item, None)
        elif kind == "skip":
            skipped[item] = ts
    # an unliked track that was never played or picked leaves the profile
    for item in list(last_use):
        if item not in plays and item not in liked and item not in picked:
            del last_use[item]
            ever.discard(item)
    recent = [i for i, t in last_use.items() if t >= now - RECENT_DAYS * DAY and i not in disliked]
    recent.sort(key=lambda i: -last_use[i])
    exclude = ever | set(disliked) | {i for i, t in skipped.items() if t >= now - SKIP_DAYS * DAY}
    by_time = lambda d: sorted(d, key=lambda i: -d[i])  # noqa: E731
    return Feedback(
        profile=recent,
        exclude=exclude,
        liked=by_time(liked),
        disliked=by_time(disliked),
        plays=by_time(plays),
    )
