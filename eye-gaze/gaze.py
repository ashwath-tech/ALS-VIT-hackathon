"""Binocular eye geometry and shared normalized board coordinates."""
import numpy as np


def features(observation, shape):
    if observation.values is None or len(observation.landmarks) < 478:
        return None
    h, w = shape[:2]
    p = np.asarray(observation.landmarks)[:, :2] * (w, h)
    if not np.isfinite(p).all():
        return None
    eyes = []
    for left, right, top, bottom, iris in ((33, 133, 159, 145, 468),
                                          (362, 263, 386, 374, 473)):
        axis = p[right] - p[left]
        width = np.linalg.norm(axis)
        if width < 12:
            return None
        down = np.array([-axis[1], axis[0]]) / width
        opening = (p[bottom] - p[top]) @ down
        if opening < 0.12 * width:
            return None
        x = (p[iris] - p[left]) @ axis / width**2
        y = (p[iris] - p[top]) @ down / opening
        if not (0.07 < x < 0.93 and -0.15 < y < 1.15):
            return None
        eyes.append((x, y))
    center = (p[33] + p[263]) / 2
    span = np.linalg.norm(p[263] - p[33])
    if span < 55:
        return None
    # Nose displacement is a proxy for head orientation, in eye-span units.
    return np.r_[np.mean(eyes, axis=0), (p[1] - center) / span,
                 center / (w, h), span / w]


def targets(count):
    cols = count // 2
    return [(0.5, 0.5)] + [((i % cols + 0.5) / cols, (i // cols + 0.5) / 2)
                            for i in range(count)]


def boxes(count):
    for x, y in targets(count)[1:]:
        yield x - .84/count, y - .17, x + .84/count, y + .17


def hit(point, count):
    x, y = point
    for i, (left, top, right, bottom) in enumerate(boxes(count), 1):
        if left <= x <= right and top <= y <= bottom:
            return i
    return 0  # neutral space


class GazeFilter:
    """Reject brief jumps, damp fixation noise and follow large shifts quickly."""

    def __init__(self):
        self.history = []
        self.point = None
        self.last = None

    def update(self, now, raw):
        if raw is None or self.last is None or not 0 < now - self.last <= .25:
            self.history.clear()
            self.point = None
        dt = now - self.last if self.last is not None else 0
        self.last = now
        if raw is None:
            return None
        self.history = [(t, p) for t, p in self.history if now - t <= .20]
        self.history.append((now, raw))
        target = np.median([p for _, p in self.history], axis=0)
        if self.point is None:
            self.point = target
        else:
            delta = target - self.point
            distance = np.linalg.norm(delta)
            if distance > .018:
                # Time constants in seconds, independent of camera frame rate.
                tau = .24 if distance < .18 else .065
                alpha = 1 - np.exp(-dt / tau)
                self.point = self.point + alpha * delta
        return self.point
