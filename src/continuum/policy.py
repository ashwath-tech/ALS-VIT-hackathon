"""Time-based smoothing and cue events, independent of perception and prediction."""

from collections import deque
from dataclasses import dataclass
import math
from statistics import median

INSUFFICIENT = "insufficient evidence"
NO_CUE = "no observed cue"
POSSIBLE_CUE = "possible distress cue"


@dataclass(frozen=True)
class CueConfig:
    threshold: float
    recovery_threshold: float
    smoothing_seconds: float = 0.5
    dwell_seconds: float = 1.5
    recovery_seconds: float = 0.5
    cooldown_seconds: float = 5.0
    max_frame_gap_seconds: float = 0.75
    unavailable_seconds: float = 2.0

    def __post_init__(self):
        if not 0 <= self.recovery_threshold <= self.threshold <= 1:
            raise ValueError("Thresholds must satisfy 0 <= recovery <= cue <= 1")
        timings = (
            self.smoothing_seconds, self.dwell_seconds, self.recovery_seconds,
            self.cooldown_seconds, self.max_frame_gap_seconds, self.unavailable_seconds,
        )
        if any(not math.isfinite(value) or value < 0 for value in timings):
            raise ValueError("Cue timings must be finite and nonnegative")
        if self.max_frame_gap_seconds == 0:
            raise ValueError("Maximum frame gap must be positive")


@dataclass(frozen=True)
class CueState:
    status: str
    score: float | None
    event: str | None = None


class CuePolicy:
    def __init__(self, config: CueConfig):
        self.config = config
        self._scores = deque()
        self._previous_at = None
        self._last_valid_at = None
        self._pending_at = None
        self._recovery_at = None
        self._last_event_at = None
        self._unavailable_at = None
        self._reported_unavailable = False
        self._latched = False
        self._has_cue_evidence = False

    def clear_evidence(self) -> None:
        """Drop transient evidence while retaining event cooldown."""
        self._scores.clear()
        self._last_valid_at = None
        self._pending_at = None
        self._recovery_at = None
        self._has_cue_evidence = False

    def pause(self) -> None:
        self.clear_evidence()
        self._unavailable_at = None
        self._reported_unavailable = False

    def progress(self, now: float) -> str:
        """Describe event timing without changing the decision state."""
        if self._last_valid_at is None:
            return ""
        if self._latched:
            return f"Rearm at <= {self.config.recovery_threshold:.3f} for {self.config.recovery_seconds:g}s"
        if self._last_event_at is not None:
            remaining = self.config.cooldown_seconds - (now - self._last_event_at)
            if remaining > 0:
                return f"Cooldown {remaining:.1f}s"
        if self._pending_at is not None:
            remaining = self.config.dwell_seconds - (now - self._pending_at)
            return f"Above threshold - {max(0, remaining):.1f}s to cue"
        return f"Tracking | cue threshold {self.config.threshold:.3f}"

    def observe(self, now: float, score: float | None) -> CueState:
        if not math.isfinite(now) or (self._previous_at is not None and now <= self._previous_at):
            raise ValueError("Cue timestamps must be finite and strictly increasing")
        self._previous_at = now
        if score is None or not math.isfinite(score) or not 0 <= score <= 1:
            self.clear_evidence()
            if self._unavailable_at is None:
                self._unavailable_at = now
            if (not self._reported_unavailable
                    and now - self._unavailable_at >= self.config.unavailable_seconds):
                self._reported_unavailable = True
                return CueState(INSUFFICIENT, None, "MONITORING_UNAVAILABLE")
            return CueState(INSUFFICIENT, None)

        self._unavailable_at = None
        self._reported_unavailable = False
        if self._last_valid_at is not None and now - self._last_valid_at > self.config.max_frame_gap_seconds:
            self.clear_evidence()
        self._last_valid_at = now
        self._scores.append((now, score))
        while self._scores[0][0] < now - self.config.smoothing_seconds:
            self._scores.popleft()
        smoothed = median(value for _, value in self._scores)
        if smoothed < self.config.threshold:
            self._pending_at = None
        elif self._pending_at is None:
            self._pending_at = now
        sustained = self._pending_at is not None and now - self._pending_at >= self.config.dwell_seconds

        if self._latched:
            if smoothed <= self.config.recovery_threshold:
                self._pending_at = None
                self._has_cue_evidence = False
                if self._recovery_at is None:
                    self._recovery_at = now
                if now - self._recovery_at >= self.config.recovery_seconds:
                    self._latched = False
                    self._recovery_at = None
            else:
                self._recovery_at = None
                self._has_cue_evidence = self._has_cue_evidence or sustained
            return CueState(POSSIBLE_CUE if self._has_cue_evidence else NO_CUE, smoothed)

        if not sustained:
            return CueState(NO_CUE, smoothed)
        if self._last_event_at is not None and now - self._last_event_at < self.config.cooldown_seconds:
            return CueState(NO_CUE, smoothed)

        self._latched = True
        self._has_cue_evidence = True
        self._last_event_at = now
        self._pending_at = None
        return CueState(POSSIBLE_CUE, smoothed, "POSSIBLE_DISTRESS")
