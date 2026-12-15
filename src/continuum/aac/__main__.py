"""Offline desktop board. F1 starts gaze preview unless explicitly enabled."""

import argparse
import os
import sqlite3
import subprocess
from datetime import date
import sys
import time
from hashlib import sha256
import tkinter as tk
from queue import SimpleQueue
from threading import Thread
from time import perf_counter as monotonic

from ..alerts import Journal, ALERTS
from ..notify import NtfyNotifier, LocalNotifier, demo_topic
from .monitor import Monitor
from .runtime import ROOT
from . import desktop
from .board import MODES, Controller
from .gaze import Gaze
from .inputs import Keys, Source, DemoPublisher
from .view import BG, draw
from .voice import play_wav, render

MENU = (*MODES, "Back")


QUESTION = "Do you need help?"
PROMPT = ("Yes", "No", "Unsure", "More time")
NOTICES = {
    "local": "Local alert only · No remote delivery",
    "submitted": "Demo submitted · Receipt unconfirmed",
    "failed": "Alert failed · Check in locally",
    "retry": "Offline · Retrying demo alert",
    "unknown": "Delivery unknown · Check in locally",
    "previous": "Previous alert unresolved",
}


class Board:
    def __init__(
        self,
        root,
        camera=0,
        enable_gaze=False,
        *,
        journal=None,
        provider=None,
        monitor=None,
    ):
        self.root, self.camera, self.enable_gaze = root, camera, enable_gaze
        self.journal = journal or Journal(":memory:")
        self.monitor = monitor
        self.coverage = None
        self.face_source = None
        self.camera_retry = 0
        self.notices = SimpleQueue()
        self.delivery = None
        self.alert = ""
        self.warning = ""
        self.saved_menu = None
        self.storage_failed = False
        if self.journal.remote:
            if provider is None:
                raise ValueError("Missing demo provider")
            try:
                self.delivery = DemoPublisher(
                    self.journal.path, provider.topic, self.notices
                )
            except OSError:
                self.notices.put("failed")
        self.mic = None
        self.parked = None
        self.c = Controller()
        self.keys = Keys()
        self.canvas = tk.Canvas(root, bg=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        root.title("Continuum  |  Communication")
        root.minsize(840, 540)
        root.geometry("1120x700")
        self.source = self.gaze = self.menu = self.selected = None
        self.focused = self.failed = self.playing = False
        self.sounds = self.geometry = self.previous = None
        self.audio = "Preparing voice"
        self.pending = SimpleQueue()
        self.events = SimpleQueue()
        self.size = (1120, 700)
        self.start_at = self.last_sample = self.highlight_until = 0
        self.status = "Paused"
        root.bind("<KeyPress>", self.press)
        self.releases = {}
        root.bind("<KeyRelease>", self.release)
        root.bind("<FocusIn>", self.focus)
        root.bind("<FocusOut>", self.focus)
        root.protocol("WM_DELETE_WINDOW", self.close)
        Thread(target=self.prepare, daemon=True).start()
        if self.journal.prompt and self.journal.remaining():
            self.pending.put(QUESTION)
        root.after(10, self.tick)

    def prepare(self):
        try:
            self.events.put(render([t["phrase"] for t in self.c.tiles] + [QUESTION]))
        except (ImportError, OSError, RuntimeError, AttributeError, ValueError):
            self.events.put({})

    def play(self, wav):
        ok = False
        try:
            play_wav(wav)
            ok = True
        except (ImportError, OSError, RuntimeError, ValueError):
            pass
        finally:
            # Release the microphone gate even if a backend fails during import.
            self.events.put(ok)

    def sound(self, now):
        while not self.events.empty():
            event = self.events.get()
            if isinstance(event, dict):
                self.sounds = event
                self.audio = "Voice ready" if event else "Voice unavailable"
            else:
                self.playing = False
                self.audio = "Voice ready" if event else "Playback failed"
                if self.c.mode == "Voice":
                    self.start_at = now + 0.5
        if (
            self.sounds is not None
            and not self.playing
            and not self.pending.empty()
            and not (self.source and not self.source.eyes)
        ):
            phrase = self.pending.get()
            if phrase in self.sounds:
                self.audio = "Speaking"
                self.playing = True
                Thread(
                    target=self.play, args=(self.sounds[phrase],), daemon=True
                ).start()

    def focus(self, event):
        if event.widget != self.root:
            return
        self.focused = event.type == tk.EventType.FocusIn
        if self.focused:
            self.keys.held = desktop.held_on_focus(self.keys)
        self.switch(self.c.mode, self.menu)

    def discard_eyes(self):
        if self.parked:
            self.parked.stop()
            self.parked = None
        if self.source and self.source.eyes:
            self.source.pausing = False
            self.source.stop()
            self.stop_by = monotonic() + 0.45

    def switch(self, mode, menu=None, *, reset=False):
        if reset:
            self.discard_eyes()
        elif self.source and self.source.eyes and self.source.token == self.c.token:
            verified = self.gaze is not None and self.gaze.phase in ("Ready", "Neutral")
            self.source.pause(verified)
            self.stop_by = monotonic() + 2
        if self.monitor:
            self.monitor.reset()
        self.c.switch(mode)
        self.keys.pending = None
        self.gaze = None
        self.menu = menu
        self.failed = False
        self.status = "Switching…"
        self.start_at = monotonic() + 0.15
        if self.source and not self.source.eyes:
            self.source.stop()
            self.stop_by = monotonic() + 0.45

    def release(self, e):
        code = desktop.key(e)
        if desktop.WINDOWS:
            self.keys.held.discard(code)
        elif code in self.keys.held and code not in self.releases:
            # X11 repeat can arrive as adjacent release/press pairs.
            def finish():
                self.releases.pop(code, None)
                self.keys.held.discard(code)

            self.releases[code] = self.root.after_idle(finish)

    def press(self, e):
        if not self.focused:
            return
        code = desktop.key(e)
        if code in self.releases:
            self.root.after_cancel(self.releases.pop(code))
        key = self.keys.down(code, desktop.modified(e), self.c.token, monotonic())
        if key == 112 and self.c.mode == "Eyes" and not self.menu and not self.failed:
            if self.gaze:
                self.gaze.retry_check(monotonic())
            return
        if key == 116:
            self.switch("Eyes", reset=True)
        elif key in (112, 113, 114):
            self.switch(MODES[key - 112])
        elif key == 117 and self.c.mode == "Voice" and not self.menu:
            self.mic = self.source.next_mic if self.source else None
            self.switch("Voice")
        elif key == 32 and self.gaze:
            self.gaze.retry_check(monotonic())
        elif key == 120 and self.journal.demo:
            self.request_help_prompt(simulated=True)
        elif key == 119 and not self.journal.prompt:
            self.switch(self.c.mode, None if self.menu else MENU)
        elif key == 123:
            self.commit(self.c.token, 1, emergency=True)
        elif key == 27:
            if self.menu or self.c.mode != "Buttons":
                self.switch("Buttons" if not self.menu else self.c.mode)
            else:
                self.close()

    def change_prompt_page(self, menu=None):
        """Rearm a verified gaze session on the new page without moving the camera."""
        if (self.c.mode == "Eyes" and self.source and self.source.token == self.c.token
                and not self.source.done and self.gaze
                and self.gaze.phase in ("Ready", "Neutral")):
            self.c.switch("Eyes")
            with self.source.lock:
                self.source.token = self.c.token
                self.source.latest = None
                self.source.reset = False
            self.keys.pending = None
            self.menu = menu
            self.gaze.phase = "Neutral"
            self.gaze.cancel()
            self.gaze.target = None
            self.status = "Look at the centre to continue"
        else:
            self.switch(self.c.mode, menu)

    def storage_error(self):
        self.storage_failed = True
        if self.journal.prompt:
            self.journal.prompt = None
            self.switch(self.c.mode, self.saved_menu)
        self.alert = "Storage failed · Check in locally"
        self.root.bell()

    def request_help_prompt(self, **detail):
        if self.storage_failed or self.journal.prompt:
            return
        try:
            self.journal.cue(self.c.mode, **detail)
        except sqlite3.Error:
            self.storage_error()
            return
        self.saved_menu = self.menu
        self.selected = None
        self.pending = SimpleQueue()
        self.pending.put(QUESTION)
        self.change_prompt_page()

    def outcome(self, kind):
        if kind in ALERTS:
            if self.delivery and self.delivery.process.poll() is None:
                self.warning = ""
                self.alert = "Demo alert queued"
            else:
                self.notices.put(LocalNotifier().send(kind))
        elif kind == "PROMPT_DECLINED":
            self.alert = "Check-in declined"
        elif kind == "MORE_TIME":
            self.alert = "Extra time granted"
        elif kind is None:
            self.alert = "Extra time already used"

    def commit(self, token, digit, emergency=False):
        previous = self.c.last
        tile = self.c.try_select(
            token, self.c.sequence + 1, digit, True, emergency=emergency
        )
        if not tile:
            return
        prompt = self.journal.prompt
        if not self.storage_failed:
            try:
                self.outcome(
                    self.journal.select(digit, self.c.mode, emergency=emergency)
                )
            except sqlite3.Error:
                self.storage_error()
        if prompt and not emergency:
            self.c.last = previous
            self.selected = None
            self.pending = SimpleQueue()
            self.change_prompt_page(None if self.journal.prompt else self.saved_menu)
            return
        self.selected = digit
        self.highlight_until = monotonic() + 1.2
        if digit == 1:
            self.pending = SimpleQueue()
        self.pending.put(tile["phrase"])
        if emergency and self.c.mode == "Eyes":
            self.change_prompt_page()
        elif self.c.mode == "Voice" or emergency:
            self.switch(self.c.mode)

    def poll_alerts(self, now):
        try:
            if self.monitor and not self.storage_failed:
                result = self.monitor.poll(now)
                if result:
                    kind, detail = result
                    if kind == "POSSIBLE_DISTRESS":
                        self.request_help_prompt(**detail)
                    else:
                        self.journal.record(kind, self.c.mode, **detail)
            if not self.storage_failed and self.journal.prompt:
                kind = self.journal.expire(self.c.mode)
                if kind:
                    self.outcome(kind)
                    self.pending = SimpleQueue()
                    self.change_prompt_page(self.saved_menu)
        except sqlite3.Error:
            self.storage_error()
        while not self.notices.empty():
            result = self.notices.get()
            self.alert = NOTICES.get(result, NOTICES["failed"])
            if result in ("previous", "unknown", "failed"):
                self.warning = self.alert
            if result != "submitted":
                self.root.bell()

    def log_coverage(self, now, *, closing=False):
        if not self.monitor or self.storage_failed:
            return
        wall = time.time()
        usable = self.focused and self.monitor.status in ("no observed cue", "possible distress cue")
        if self.coverage:
            started, previous, last_wall, tracked = self.coverage
            gap = now - previous
            continuous = 0 <= gap <= 1 and abs((wall - last_wall) - gap) < 0.5
            if not continuous or tracked != usable or closing or gap + last_wall - started >= 30:
                end = wall if continuous and tracked == usable else last_wall
                try:
                    self.journal.coverage(started, end, tracked)
                except sqlite3.Error:
                    self.storage_error()
                    return
            else:
                self.coverage = (started, now, wall, tracked)
                return
        self.coverage = None if closing else (wall, now, wall, usable)

    def camera_available(self, now):
        """Buttons/voice use a monitor-only capture. Wait for release before Eyes."""
        if not self.monitor:
            return True
        need_face = (
            self.focused
            and self.c.mode != "Eyes"
            and not self.monitor.failed
            and not (self.source and self.source.eyes)
        )
        if self.face_source:
            if self.face_source.done:
                self.face_source = None
                self.camera_retry = now + 3
            elif not need_face:
                self.face_source.kill()
                return False
        if need_face and not self.face_source and now >= self.camera_retry:
            try:
                self.face_source = Source(
                    ("Monitor", 0, 0), self.size, self.camera, monitor=self.monitor
                )
            except OSError:
                self.camera_retry = now + 3
        return True

    def update_gaze(self, now):
        sample, reset, first = self.source.take()
        if reset and self.gaze.phase != "Calibrating":
            self.gaze = Gaze(self.size)
        g = self.gaze
        g.watch(now)
        self.c.ready = False
        if sample:
            self.last_sample = now
            digit = g.feed(sample, monotonic(), first=first)
            self.c.ready = self.enable_gaze and g.phase == "Ready" and g.tracked
            if digit and self.enable_gaze:
                self.commit(self.source.token, digit)
        if now - self.last_sample > 3:
            self.fail()
        elif g.phase == "Verifying":
            label = "Retry" if g.retry else "Verify"
            target = f"tile {g.prompts[0]}" if g.prompts[0] else "centre"
            hint = (
                f"Hold {int(g.progress * 100)}%"
                if g.candidate is not None
                else g.observed
            )
            self.status = f"{label} {6 - len(g.prompts)}/5 · Look at {target} · {hint}"
        elif g.phase == "Failed":
            target = f"Tile {g.prompts[0]}" if g.prompts[0] else "Centre"
            self.status = f"{target} · {g.failure} · Space retry · F5 recalibrate"
        elif g.phase == "Calibrating":
            count = (
                f"Point {g.steps}" if g.steps <= 25 else f"Extra point {g.steps - 25}"
            )
            hint = "F2 for buttons" if now - self.started > 30 else "Keep head still"
            self.status = (
                f"{count} · Follow gold dot · {hint}"
                if g.target
                else "Waiting for a clear face · F2 for buttons"
            )
            if g.target and now - g.changed_at > 10:
                self.status = (
                    f"{count} · Check lighting and face position · F5 recalibrate"
                )
        elif g.phase == "Neutral":
            self.status = "Look at the centre dot to continue · F5 recalibrate"
        elif not g.tracked and not g.locked:
            self.status = "Tracking paused"
        else:
            self.status = (
                "Hold gaze for one second"
                if self.enable_gaze
                else "Preview only · Output disabled"
            )

    def fail(self):
        self.switch(self.c.mode, reset=self.c.mode == "Eyes")
        self.failed = True
        self.status = "Input unavailable · F2 buttons or retry mode"

    def update_input(self, now):
        if self.source and self.source.token != self.c.token:
            if self.source.pausing and self.source.paused and not self.source.done:
                self.parked = self.source
            elif not self.source.done:
                if now >= self.stop_by:
                    self.source.kill()
                return
            self.source = None
        if not self.camera_available(now):
            return
        if not self.focused:
            self.status = "Paused · Return to this window"
        elif self.menu:
            self.status = "Settings · Press 1–4"
        elif self.failed or now < self.start_at:
            return
        elif self.c.mode == "Buttons":
            self.c.ready = True
            self.status = "Ready · Press 1–4"
        elif not self.source:
            if self.c.mode == "Voice" and (self.playing or not self.pending.empty()):
                self.status = "Microphone paused"
                return
            resumed = False
            if self.c.mode == "Eyes" and self.parked:
                saved, self.parked = self.parked, None
                if saved.resume(self.c.token):
                    self.source = saved
                    resumed = saved.verified
                else:
                    saved.kill()
            if not self.source:
                try:
                    self.source = Source(
                        self.c.token,
                        self.size,
                        self.camera,
                        self.mic,
                        monitor=self.monitor if self.c.mode == "Eyes" else None,
                    )
                except OSError:
                    self.fail()
                    return
            self.started = self.last_sample = now
            self.status = "Starting sensor…"
            if self.source.eyes:
                self.gaze = Gaze(self.size)
                if resumed:
                    self.gaze.phase = "Neutral"
                    self.status = "Resuming · Look at the centre dot"
                self.last_sample += 7
        elif self.source.done:
            if self.source.digit and self.source.ready:
                self.c.ready = True
                self.commit(self.source.token, self.source.digit)
            else:
                self.fail()
        elif self.source.eyes:
            self.update_gaze(now)
        elif self.source.ready:
            self.status = (
                self.source.feedback or "Listening · Say one, two, three or four"
            )
        elif now - self.started > 15:
            self.fail()
        else:
            self.status = "Wait for Listening · Pause briefly"

    def tick(self):
        now = monotonic()
        c = self.canvas
        size = (c.winfo_width(), c.winfo_height())
        geometry = (
            size,
            c.winfo_rootx(),
            c.winfo_rooty(),
            desktop.dpi(c),
        )
        if geometry != self.geometry and self.root.state() != "iconic":
            self.geometry, self.size = geometry, size
            if self.c.mode == "Eyes":
                self.switch("Eyes", self.menu, reset=True)
            else:
                self.discard_eyes()
        self.poll_alerts(now)
        self.log_coverage(now)
        self.sound(now)
        self.update_input(now)
        pending = self.keys.poll(now)
        if pending and pending[0] == self.c.token and self.focused:
            token, digit = pending
            if self.menu:
                self.switch(self.c.mode if digit == 4 else MODES[digit - 1])
            elif self.c.mode == "Buttons":
                self.commit(token, digit)
        if now > self.highlight_until:
            self.selected = None
        g = self.gaze
        remaining = self.journal.remaining()
        monitor_status = "Cue monitoring off"
        if self.monitor:
            monitor_status = self.monitor.status
            if self.monitor.status in ("no observed cue", "possible distress cue"):
                monitor_status += f" · {self.monitor.score:.2f}/{self.monitor.policy.config.threshold:.2f}"
        choices = self.menu
        question = None
        if self.journal.prompt:
            choices = (
                PROMPT
                if not self.journal.prompt.extended
                else (*PROMPT[:3], "Time added")
            )
            question = f"{QUESTION}   Alert in {remaining}s"
        notice = self.warning or self.alert
        if self.storage_failed:
            notice = "Storage failed · Local help only"
        if self.journal.demo:
            notice = (
                ("DEMO ntfy" if self.delivery else "DEMO local")
                + " · F9 cue  "
                + notice
            )
        state = (
            remaining,
            monitor_status,
            notice,
            self.journal.prompt,
            size,
            self.c.token,
            self.status,
            self.source and self.source.mic_name,
            self.selected,
            self.menu,
            self.audio,
            self.c.last,
            g
            and (
                g.phase,
                g.target,
                g.candidate,
                g.progress,
                tuple(getattr(g, "prompts", [])),
            ),
        )
        if state != self.previous and min(size) > 200:
            self.previous = state
            mode = "Settings" if self.menu else self.c.mode
            if mode == "Voice" and self.source and self.source.mic_name:
                mode += f" · {self.source.mic_name[:19]} · F6 mic"
            if mode == "Eyes" and not self.enable_gaze:
                mode += " · Preview"
            draw(
                c,
                size,
                self.c.tiles,
                mode,
                self.status,
                self.c.last,
                None if self.menu else self.selected,
                g,
                choices,
                self.audio,
                monitor_status,
                notice,
                question,
            )
        self.root.after(12, self.tick)

    def close(self):
        self.log_coverage(monotonic(), closing=True)
        if self.delivery:
            self.delivery.close()
        if self.face_source:
            self.face_source.kill()
            self.face_source.process.wait(timeout=2)
        if self.monitor:
            self.monitor.close()
        self.journal.close()
        if self.parked:
            self.parked.kill()
            self.parked.process.wait(timeout=2)
        if self.source:
            self.source.kill()
            self.source.process.wait(timeout=2)
        self.root.destroy()


def schedule_daily_reports(root):
    """Catch up on closed days without blocking input or enabling Gemini."""
    last_day = None
    process = None

    def check():
        nonlocal last_day, process
        today = date.today()
        if process is not None and process.poll() is not None:
            if process.returncode:
                last_day = None
            process = None
        if last_day != today and process is None:
            try:
                process = subprocess.Popen(
                    [sys.executable, ROOT / "run_reports.py", "catch-up", "--missing-only"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                last_day = today
            except OSError as exc:
                print(f"Daily report could not start: {exc}", file=sys.stderr)
        root.after(60000, check)

    root.after(1000, check)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument(
        "--enable-gaze", action="store_true", help="Allow selection after verification"
    )
    parser.add_argument(
        "--monitor",
        choices=("generic", "personalised"),
        help="Use local XGBoost cue monitoring while focused",
    )
    parser.add_argument(
        "--response-seconds",
        type=int,
        default=30,
        help="Confirmation duration, 1–300 seconds, extendable once",
    )
    demo = parser.add_mutually_exclusive_group()
    demo.add_argument("--hackathon", action="store_true", help="Open the complete fictional demo UI")
    demo.add_argument("--ntfy-topic", action="store_true",
                      help="Print the demo topic, creating it locally on first use")
    demo.add_argument("--ntfy-status", action="store_true",
                      help="Show the last five demo alert results locally")
    demo.add_argument(
        "--demo", action="store_true", help="F9 simulated cue, local alerts only"
    )
    demo.add_argument(
        "--demo-ntfy",
        action="store_true",
        help="Fictional demonstration only. Send fixed demo messages to ntfy.sh",
    )
    args = parser.parse_args()
    if not 1 <= args.response_seconds <= 300:
        parser.error("--response-seconds must be 1–300")
    if args.hackathon:
        args.demo_ntfy = True
        args.enable_gaze = True
        args.monitor = args.monitor or "generic"
    provider = None
    topic = None
    database = ROOT / "data" / "continuum.db"
    if args.demo:
        database = ROOT / "data/testing/demo.db"
    override = os.environ.pop("CONTINUUM_NTFY_TOPIC", "")
    if args.demo_ntfy or args.ntfy_topic or args.ntfy_status:
        try:
            topic = demo_topic(ROOT / "data/testing/ntfy-topic.txt", override,
                               create=args.ntfy_topic or args.hackathon)
        except (ValueError, OSError) as error:
            parser.error(str(error))
        if args.ntfy_topic:
            print(topic)
            return
        database = (
            ROOT
            / "data/testing"
            / ("demo-" + sha256(topic.encode()).hexdigest() + ".db")
        )
        if args.ntfy_status:
            if not database.exists():
                print("No alerts for this topic yet.")
                return
            try:
                db = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
                try:
                    rows = db.execute(
                        "SELECT datetime(updated,'unixepoch'),kind,status,attempts "
                        "FROM outbox ORDER BY updated DESC LIMIT 5"
                    ).fetchall()
                finally:
                    db.close()
            except sqlite3.Error as error:
                parser.error(str(error))
            print("UTC | Event | Publisher status | Attempts" if rows else "No alerts for this topic yet.")
            for row in rows:
                print(" | ".join(map(str, row)))
            return
        provider = NtfyNotifier(topic)
    desktop.configure()
    root = tk.Tk()
    if args.hackathon:
        root.attributes("-fullscreen", True)
    monitor = None
    error = ""
    if args.monitor:
        try:
            monitor = Monitor(args.monitor)
        except OSError:
            error = "Cue monitoring unavailable · Check .venv-live"
    try:
        journal = Journal(
            database,
            args.response_seconds,
            demo=args.demo or args.demo_ntfy,
            remote=args.demo_ntfy,
        )
    except (sqlite3.Error, OSError) as exc:
        print(f"Local journal unavailable: {exc}", file=sys.stderr)
        error = "Storage unavailable · Local only · No alert delivery"
        journal = Journal(
            ":memory:", args.response_seconds, demo=args.demo or args.demo_ntfy
        )
    board = Board(
        root,
        args.camera,
        args.enable_gaze,
        journal=journal,
        provider=provider,
        monitor=monitor,
    )
    if error:
        board.warning = error
        root.bell()
    if args.hackathon:
        from .demo import DemoControls

        board.demo_controls = DemoControls(board, topic)
    if not journal.demo and not error:
        schedule_daily_reports(root)
    root.mainloop()


if __name__ == "__main__":
    main()
