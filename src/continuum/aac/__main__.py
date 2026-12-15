"""Offline desktop board. F1 starts gaze preview unless explicitly enabled."""

import argparse
import tkinter as tk
from queue import SimpleQueue
from threading import Thread
from time import perf_counter as monotonic

from . import desktop
from .board import MODES, Controller
from .gaze import Gaze
from .inputs import Keys, Source
from .view import BG, draw
from .voice import play_wav, render

MENU = (*MODES, "Back")


class Board:
    def __init__(self, root, camera=0, enable_gaze=False):
        self.root, self.camera, self.enable_gaze = root, camera, enable_gaze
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
        root.after(10, self.tick)

    def prepare(self):
        try:
            self.events.put(render(t["phrase"] for t in self.c.tiles))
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
        elif key == 119:
            self.switch(self.c.mode, None if self.menu else MENU)
        elif key == 123:
            self.commit(self.c.token, 1, emergency=True)
        elif key == 27:
            if self.menu or self.c.mode != "Buttons":
                self.switch("Buttons" if not self.menu else self.c.mode)
            else:
                self.close()

    def commit(self, token, digit, emergency=False):
        tile = self.c.try_select(
            token, self.c.sequence + 1, digit, True, emergency=emergency
        )
        if tile:
            self.selected = digit
            self.highlight_until = monotonic() + 1.2
            if emergency:
                self.pending = SimpleQueue()
            self.pending.put(tile["phrase"])
            if self.c.mode == "Voice" or emergency:
                self.switch(self.c.mode)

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
                    self.source = Source(self.c.token, self.size, self.camera, self.mic)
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
        state = (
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
                self.menu,
                self.audio,
            )
        self.root.after(12, self.tick)

    def close(self):
        if self.parked:
            self.parked.kill()
            self.parked.process.wait(timeout=2)
        if self.source:
            self.source.kill()
            self.source.process.wait(timeout=2)
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument(
        "--enable-gaze", action="store_true", help="Allow selection after verification"
    )
    args = parser.parse_args()
    desktop.configure()
    root = tk.Tk()
    Board(root, args.camera, args.enable_gaze)
    root.mainloop()


if __name__ == "__main__":
    main()
