"""One state machine for preview, verification and live dwell."""

import random

from .board import hit, neutral


class Gaze:
    def __init__(self, size):
        self.size = size
        self.phase = "Calibrating"
        self.target = None
        self.last = None
        self.seq = 0
        self.steps = 0
        self.previous_target = None
        self.locked = False
        self.observed = "Waiting for tracking"
        self.cancel()

    def cancel(self):
        self.candidate = self.departure = None
        self.progress = 0
        self.tracked = False

    def retry_check(self, now):
        if self.phase == "Failed":
            self.phase = "Verifying"
            self.cancel()
            self.start_check(now)

    def start_check(self, now):
        self.retry = False
        self.deadline = now + 8
        self.observed = "Finding dot"
        self.best = 0
        self.valid = 0
        self.interruptions = 0

    @property
    def reason(self):
        if self.valid < 6:
            return "Too few usable frames"
        if self.interruptions >= 4:
            return "Tracking interrupted"
        if self.best > 0:
            return f"Best hold {int(self.best * 100)}%"
        return self.observed

    def watch(self, now):
        if self.last is None or now - self.last > 0.25:
            self.cancel()
            self.target = None
            self.observed = "Tracking paused"
        if self.phase == "Verifying" and now >= self.deadline:
            self.cancel()
            if self.retry:
                self.failure = self.reason
                self.phase = "Failed"
                self.target = None
            else:
                self.retry = True
                self.deadline = now + 8

    def feed(self, sample, now, *, first=None):
        seq, stamp, state, point = sample
        # A delayed calibration event must still disarm selection.
        if state == "calibrating":
            self.phase = "Calibrating"
            self.target = None
        if (
            seq <= self.seq
            or not 0 <= now - stamp <= 0.25
            or self.last is not None
            and stamp <= self.last
        ):
            if self.phase == "Verifying":
                self.observed = "Delayed frame"
                self.interruptions += 1
            self.cancel()
            return
        # A slow redraw may coalesce identical observations. Only bridge them
        # during verification if the pipe reader saw every intervening sample.
        covered = (
            self.phase == "Verifying" and first is not None and 0 < first <= self.seq
        )
        if (
            (seq != self.seq + 1 and not covered)
            or self.last is None
            or stamp - self.last > 0.25
        ):
            if self.phase == "Verifying":
                self.interruptions += 1
            self.cancel()
        self.seq, self.last = seq, stamp
        if state == "calibrating":
            self.cancel()
            if point != self.previous_target:
                self.steps += 1
                self.changed_at = now
                self.previous_target = point
            self.phase, self.target = "Calibrating", point
            return
        if state == "lost" and self.phase == "Calibrating":
            # Keep the fixation cue steady through a blink, never count it as dwell.
            self.cancel()
            return
        self.target = None
        if state != "tracking" or self.phase == "Failed":
            if self.phase == "Verifying":
                self.observed = "Tracking paused"
                self.interruptions += 1
            self.cancel()
            return
        self.tracked = True
        if self.phase == "Calibrating":
            self.phase = "Verifying"
            self.prompts = random.sample(range(5), 5)
            self.start_check(now)
            return
        digit = hit(self.size, point)
        centre = neutral(self.size, point)
        if self.phase == "Verifying":
            self.valid += 1
            self.observed = (
                "Sees centre"
                if centre
                else f"Sees tile {digit}"
                if digit
                else "Sees a gap"
            )
        if self.phase == "Neutral":
            if centre:
                self.phase = "Ready"
                self.locked = False
            return
        if self.locked:
            if digit == self.locked:
                self.departure = None
            elif self.departure is None:
                self.departure = stamp
            elif stamp - self.departure >= 0.2:
                self.locked = False
            return
        verifying = self.phase == "Verifying"
        if (not digit and not (verifying and centre)) or (
            verifying and digit != self.prompts[0]
        ):
            self.candidate = None
            self.progress = 0
            return
        if self.candidate != digit:
            self.candidate, self.since = digit, stamp
        self.progress = min(1, stamp - self.since)
        if verifying:
            self.best = max(self.best, self.progress)
        if self.progress < 1:
            return
        self.cancel()
        if verifying:
            self.prompts.pop(0)
            if not self.prompts:
                self.phase = "Neutral"
            self.start_check(now)
        else:
            self.tracked = True
            self.locked = digit
            return digit
