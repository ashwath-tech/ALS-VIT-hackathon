"""Microphone-relative dBFS calibration and four equal-width selection bands."""

from bisect import bisect_right
from dataclasses import asdict, dataclass
from statistics import median
import json
import math
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np


@dataclass(frozen=True)
class Calibration:
    gate: float
    loud: float
    centers: tuple[float, ...] = ()

    def __post_init__(self):
        if not all(type(x) in (float, int) and math.isfinite(x) for x in (self.gate, self.loud)):
            raise ValueError("Invalid calibration levels")
        if not isinstance(self.centers, tuple):
            raise ValueError("Invalid level references")
        if self.centers:
            if (len(self.centers) != 4 or
                    any(not math.isfinite(x) or not self.gate <= x <= 0 for x in self.centers)
                    or self.centers[-1] != self.loud or self.gate < -120):
                raise ValueError("Invalid level references")
            for i, (low, high) in enumerate(zip(self.centers, self.centers[1:]), 1):
                if high - low < 3:
                    raise ValueError(f"Levels {i} and {i+1} need at least 3 dB separation.")
        elif not -120 <= self.gate < self.loud <= 0 or self.loud - self.gate < 12:
            raise ValueError("Need 12 dB of usable range. Try a quieter location or adjust the microphone.")

    @property
    def boundaries(self):
        if self.centers:
            return tuple((a + b) / 2 for a, b in zip(self.centers, self.centers[1:]))
        width = (self.loud - self.gate) / 4
        return tuple(self.gate + step * width for step in (1, 2, 3))

    def digit(self, level):
        if not math.isfinite(level) or level < self.gate:
            return None
        return 1 + bisect_right(self.boundaries, level)

    @staticmethod
    def noise_gate(quiet):
        return max(-75.0, float(np.percentile(quiet, 95)) + 6)

    @classmethod
    def guided(cls, gate, samples):
        centers = tuple(median(group) for group in samples)
        profile = cls(gate, centers[-1], centers)
        for digit, group in enumerate(samples, 1):
            if sum(profile.digit(value) == digit for value in group) < 0.8 * len(group):
                raise ValueError(f"Level {digit} overlaps another band. Retry with steadier levels.")
        return profile

    @classmethod
    def measure(cls, quiet, loud):
        gate = cls.noise_gate(quiet)
        active = [level for level in loud if level >= gate]
        if not active or len(active) < 0.7 * len(loud):
            raise ValueError(f"Need more sustained sound above {gate:.1f} dBFS")
        return cls(gate, float(np.percentile(active, 90)))

    def save(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                json.dump(asdict(self), stream, allow_nan=False)
                stream.close()
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)

    @classmethod
    def load(cls, path: Path):
        try:
            record = json.loads(path.read_text())
            if isinstance(record, dict) and isinstance(record.get("centers"), list):
                record["centers"] = tuple(record["centers"])
            return cls(**record)
        except (TypeError, ValueError) as error:
            raise ValueError("Invalid calibration file. Run again with --calibrate.") from error
