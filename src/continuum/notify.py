"""Outbox delivery. Only an explicitly enabled demo publisher may use HTTPS."""

import http.client
import os
import re
import secrets
import sqlite3
import ssl
import time
from threading import Event

from .alerts import ALERTS


def demo_topic(path, override="", *, create=False):
    """Resolve one stable, phone-friendly topic without opening a connection."""
    if override:
        return NtfyNotifier(override).topic
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "w", encoding="ascii") as stream:
                alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
                groups = ["".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4)]
                stream.write("aac-" + "-".join(groups) + "\n")
    try:
        topic = path.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        raise ValueError("Run run_aac.py --ntfy-topic first and subscribe on the phone") from None
    return NtfyNotifier(topic).topic


class LocalNotifier:
    def send(self, kind):
        return "local"


class MockNotifier:
    def __init__(self, result="submitted"):
        self.calls = []
        self.result = result

    def send(self, kind):
        self.calls.append(kind)
        return self.result


class NtfyNotifier:
    """Never forward local event payloads, identifiers, or model data."""

    def __init__(self, topic):
        if not re.fullmatch(r"[a-f0-9]{32,64}|aac(?:-[a-z0-9]{4}){4}", topic):
            raise ValueError(
                "Invalid topic. Clear CONTINUUM_NTFY_TOPIC and run run_aac.py --ntfy-topic"
            )
        self.topic = topic

    def send(self, kind):
        if kind not in ALERTS:
            return "failed"
        message = {
            "PATIENT_HELP_REQUEST": "Demo help button activated.",
            "DISTRESS_CONFIRMED": "Demo check-in requested.",
            "DISTRESS_UNSURE": "Demo check-in requested (unsure).",
            "CONFIRMATION_TIMEOUT": "Demo check-in requested (no response).",
        }[kind]
        connection = http.client.HTTPSConnection("ntfy.sh", timeout=5)
        try:
            try:
                connection.connect()
            except ssl.SSLError:
                return "failed"
            except OSError:
                return "retry"
            # After submission a timeout may mean the service already accepted it.
            connection.request(
                "POST",
                "/" + self.topic,
                message.encode(),
                {
                    "Title": "Continuum - fictional demo",
                    "Priority": "urgent",
                    "Tags": "warning",
                    "Cache": "no",
                },
            )
            status = connection.getresponse().status
            if 200 <= status < 300:
                return "submitted"
            if status == 429:
                return "retry"
            return "failed" if 400 <= status < 500 else "unknown"
        except (OSError, http.client.HTTPException):
            return "unknown"
        finally:
            connection.close()


class Delivery:
    """One consumer per active demo. Commit claims before leaving SQLite."""

    def __init__(self, path, provider, events, clock=time.time):
        self.path, self.provider, self.events = path, provider, events
        self.clock = clock
        self.stop = Event()

    def recover(self, db):
        # Do not resend a possibly accepted POST after a crash.
        with db:
            db.execute("UPDATE attempts SET status='unknown' WHERE status='sending'")
            db.execute("UPDATE outbox SET status='unknown' WHERE status='sending'")
        if db.execute(
            "SELECT 1 FROM outbox WHERE status IN ('unknown','failed') LIMIT 1"
        ).fetchone():
            self.events.put("previous")

    def once(self, db):
        now = self.clock()
        with db:
            row = db.execute(
                "SELECT episode,kind,attempts FROM outbox WHERE status='pending' AND due<=? "
                "ORDER BY due LIMIT 1",
                (now,),
            ).fetchone()
            if not row:
                return False
            episode, kind, attempts = row
            number = attempts + 1
            if not db.execute(
                "UPDATE outbox SET status='sending', attempts=?,updated=? "
                "WHERE episode=? AND status='pending' AND attempts=?",
                (number, now, episode, attempts),
            ).rowcount:
                return False
            db.execute(
                "INSERT INTO attempts VALUES(?,?,?,'sending')", (episode, number, now)
            )
        try:
            result = self.provider.send(kind)
        except Exception:
            result = "unknown"
        if result == "retry" and number >= 3:
            result = "failed"
        now = self.clock()
        due = now + (2 if number == 1 else 6)
        with db:
            db.execute(
                "UPDATE attempts SET status=? WHERE episode=? AND number=?",
                (result, episode, number),
            )
            db.execute(
                "UPDATE outbox SET status=?,due=?,updated=? WHERE episode=?",
                ("pending" if result == "retry" else result, due, now, episode),
            )
        self.events.put(result)
        return True

    def run(self):
        try:
            db = sqlite3.connect(self.path, timeout=2)
            try:
                self.recover(db)
                while not self.stop.is_set():
                    if not self.once(db):
                        self.stop.wait(0.25)
            finally:
                db.close()
        except sqlite3.Error:
            self.events.put("failed")
