"""Fit a local affine mapping, then verify against fresh prompted observations."""
from dataclasses import dataclass
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from gaze import GazeFilter, hit, targets

# Regularize small changes in head geometry more strongly than eye motion.
FLOOR = np.array([.025, .045, .08, .08, .08, .08, .08])


@dataclass
class Mapping:
    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray

    @classmethod
    def fit(cls, groups):
        xy = np.array(targets(len(groups) - 1))
        medians = np.array([np.median(group, axis=0) for group in groups])
        mean = medians.mean(axis=0)
        scale = np.maximum(medians.std(axis=0), FLOOR)
        z = (medians - mean) / scale
        weights = np.linalg.solve(z.T @ z + .12 * np.eye(len(mean)), z.T @ (xy - .5))
        return cls(mean, scale, weights)

    def predict(self, sample):
        z = (sample - self.mean) / self.scale
        if np.any(abs(z[2:]) > 1.5) or np.any(abs(z[:2]) > 4):
            return None
        point = .5 + z @ self.weights
        return point if np.all((point >= 0) & (point <= 1)) else None

    def recentered(self, vectors):
        """Propose a translation only for a small, consistent centre bias."""
        points = [self.predict(v) for v in vectors]
        usable = [p for p in points if p is not None]
        if len(usable) < max(8, .8 * len(points)):
            return None
        center = np.median(vectors, axis=0)
        estimate = self.predict(center)
        if estimate is None or not .065 <= np.linalg.norm(estimate - .5) <= .23:
            return None
        distances = np.linalg.norm(np.asarray(usable) - estimate, axis=1)
        if np.quantile(distances, .75) > .09:
            return None
        # Keep the learned directions and gains. The next capture independently
        # checks the translated origin before any tile can be selected.
        return Mapping(center, self.scale, self.weights)

    def save(self, path, key):
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile('w', dir=path.parent, delete=False) as f:
            json.dump(dict(key=key, mean=self.mean.tolist(), scale=self.scale.tolist(),
                           weights=self.weights.tolist()), f, allow_nan=False)
        Path(f.name).replace(path)

    @classmethod
    def load(cls, path, key):
        try:
            data = json.loads(path.read_text())
            if data['key'] != key:
                return None
            model = cls(*(np.asarray(data[k], dtype=float) for k in ('mean','scale','weights')))
            if (model.mean.shape == model.scale.shape == FLOOR.shape
                    and model.weights.shape == (len(FLOOR), 2)
                    and np.all(model.scale >= FLOOR)
                    and all(np.isfinite(a).all() for a in vars(model).values())):
                return model
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            return None


def at_center(point):
    return point is not None and np.linalg.norm(point - .5) < .15


def sufficient_window(samples):
    valid = [(t, s) for t, s in samples if s is not None]
    if (len(valid) >= 8 and len(valid) >= .65 * len(samples)
            and valid[-1][0] - valid[0][0] >= .85):
        return valid
    return []


class Session:
    def __init__(self, count, model=None):
        self.count = count
        self.model = model
        self.queue = self.order()
        self.groups = []
        self.samples = []
        self.start = None
        self.failed = []
        self.results = {}
        self.extending = False
        self.adjusted = False

    def retry_missed(self):
        self.queue = self.failed
        self.failed = []

    def order(self):
        if self.model is None:
            return list(range(self.count + 1))
        return [0, *range(self.count, 0, -2), *range(1, self.count, 2)]

    def update(self, now, sample):
        if self.samples and now - self.samples[-1][0] > .5:
            self.samples.clear()
            self.extending = False
            self.start = None
        if self.start is None:
            self.start = now
        elapsed = now - self.start
        if elapsed >= .65:
            self.samples.append((now, sample))
        if elapsed < 2 - 1e-9:
            return
        # Extend a sparse capture without making the user start the dot again.
        self.samples = [(t, s) for t, s in self.samples if now - t <= 2.5]
        # Prefer settled data so smoothing doesn't carry the previous dot
        # into verification. Slower cameras may need the longer window.
        recent = [(t, s) for t, s in self.samples if now - t <= 1.05]
        good = sufficient_window(recent)
        if good:
            self.samples = recent
        else:
            good = sufficient_window(self.samples)
        self.extending = not good
        if not good:
            return
        self.start = None
        samples, self.samples = self.samples, []
        idx = self.queue.pop(0)
        if self.model is None:
            self.groups.append([s for _, s in good])
            if not self.queue:
                self.model = Mapping.fit(self.groups)
                self.queue = self.order()
            return
        if idx == 0 and not self.adjusted and not self.results:
            candidate = self.model.recentered([s for _, s in good])
            if candidate is not None:
                self.model = candidate
                self.adjusted = True
                self.queue.insert(0, 0)
                return
        matches = []
        smoother = GazeFilter()
        for t, vector in samples:
            point = smoother.update(t, self.model.predict(vector) if vector is not None else None)
            if vector is None:
                continue
            if idx == 0:
                matches.append(at_center(point))
            else:
                matches.append(point is not None and hit(point, self.count) == idx)
        self.results[idx] = sum(matches) / len(matches)
        if self.results[idx] < .6:
            self.failed.append(idx)
