"""Local AAC event journal, one active assistance prompt and durable alert outbox."""

from dataclasses import dataclass
import json
import math
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

ACTIVITIES = (
    "PATIENT_HELP_REQUEST",
    "AAC_WATER_REQUEST",
    "AAC_REPOSITION_REQUEST",
    "AAC_YES",
)
RESPONSES = ("DISTRESS_CONFIRMED", "PROMPT_DECLINED", "DISTRESS_UNSURE", "MORE_TIME")
ALERTS = frozenset(
    (
        "PATIENT_HELP_REQUEST",
        "DISTRESS_CONFIRMED",
        "DISTRESS_UNSURE",
        "CONFIRMATION_TIMEOUT",
    )
)


@dataclass(frozen=True)
class Prompt:
    episode: str
    deadline: float
    extended: bool
    seconds: int


class Journal:
    def __init__(
        self,
        path,
        seconds=30,
        *,
        demo=False,
        remote=False,
        wall=time.time,
        clock=time.perf_counter
    ):
        if remote and not demo:
            raise ValueError("Remote publishing requires the fictional demo")
        if not 1 <= seconds <= 300:
            raise ValueError("Invalid response window")
        self.wall, self.clock = wall, clock
        self.seconds, self.demo, self.remote = seconds, demo, remote
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=0.25)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY, at_utc REAL NOT NULL, kind TEXT NOT NULL,
                episode TEXT, mode TEXT, demo INTEGER NOT NULL, detail TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS events_time ON events(at_utc);
            CREATE TABLE IF NOT EXISTS prompt (
                slot INTEGER PRIMARY KEY CHECK(slot=1), episode TEXT NOT NULL,
                expires REAL NOT NULL, extended INTEGER NOT NULL, seconds INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS outbox (
                episode TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL,
                attempts INTEGER DEFAULT 0, due REAL NOT NULL, updated REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS attempts (
                episode TEXT NOT NULL, number INTEGER NOT NULL, started REAL NOT NULL,
                status TEXT NOT NULL, PRIMARY KEY(episode,number)
            );
        """)
        row = self.db.execute(
            "SELECT episode,expires,extended,seconds FROM prompt"
        ).fetchone()
        self.prompt = None
        if row:
            episode, expires, extended, duration = row
            remaining = min(expires - wall(), duration * (1 + extended))
            self.prompt = Prompt(episode, clock() + remaining, bool(extended), duration)

    def close(self):
        self.db.close()

    def record(self, kind, mode, episode=None, **detail):
        with self.db:
            return self._insert(kind, mode, episode, **detail)

    def _insert(self, kind, mode, episode=None, **detail):
        stamp = self.wall()
        self.db.execute(
            "INSERT INTO events VALUES(?,?,?,?,?,?,?)",
            (
                uuid4().hex,
                stamp,
                kind,
                episode,
                mode,
                self.demo,
                json.dumps({"version": 1, **detail}, allow_nan=False),
            ),
        )
        if kind in ALERTS:
            self.db.execute(
                "INSERT OR IGNORE INTO outbox(episode,kind,status,due,updated) VALUES(?,?,?,?,?)",
                (episode, kind, "pending" if self.remote else "local", stamp, stamp),
            )
        return kind

    def coverage(self, start, end, usable):
        duration = end - start
        if 0 < duration <= 60:
            self.record("MONITORING_COVERAGE", None, start_utc=start,
                        valid_seconds=duration if usable else 0,
                        unavailable_seconds=0 if usable else duration)

    def select(self, digit, mode, *, emergency=False):
        if type(digit) is not int or digit not in range(1, 5):
            raise ValueError("Expected a board digit")
        if emergency:
            return self._finish("PATIENT_HELP_REQUEST", mode, emergency=True)
        if self.prompt:
            if self.clock() >= self.prompt.deadline:
                return self.expire(mode)
            if digit == 4:
                if self.prompt.extended:
                    return None
                p = self.prompt
                return self._schedule(
                    Prompt(p.episode, p.deadline + p.seconds, True, p.seconds),
                    mode,
                    "MORE_TIME",
                )
            return self._finish(RESPONSES[digit - 1], mode)
        kind = ACTIVITIES[digit - 1]
        return self.record(kind, mode, uuid4().hex if digit == 1 else None, digit=digit)

    def cue(self, mode, **detail):
        if self.prompt:
            return None
        p = Prompt(uuid4().hex, self.clock() + self.seconds, False, self.seconds)
        return self._schedule(p, mode, "POSSIBLE_DISTRESS", **detail)

    def _schedule(self, prompt, mode, kind, **detail):
        expires = self.wall() + prompt.deadline - self.clock()
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO prompt VALUES(1,?,?,?,?)",
                (prompt.episode, expires, prompt.extended, prompt.seconds),
            )
            self._insert(kind, mode, prompt.episode, expires_utc=expires, **detail)
        self.prompt = prompt
        return kind

    def _finish(self, kind, mode, **detail):
        episode = self.prompt.episode if self.prompt else uuid4().hex
        with self.db:
            self.db.execute("DELETE FROM prompt")
            self._insert(kind, mode, episode, **detail)
        self.prompt = None
        return kind

    def expire(self, mode):
        if self.prompt and self.clock() >= self.prompt.deadline:
            return self._finish("CONFIRMATION_TIMEOUT", mode)

    def remaining(self):
        return (
            max(0, math.ceil(self.prompt.deadline - self.clock())) if self.prompt else 0
        )
