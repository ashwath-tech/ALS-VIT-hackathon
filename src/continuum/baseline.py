"""Explicit, local capture of a person's comfortable facial baseline."""

from dataclasses import dataclass
import json
import math
from pathlib import Path
from statistics import median
from tempfile import NamedTemporaryFile

from .features import FeatureSchema, validate_vector


@dataclass(frozen=True)
class CalibrationConfig:
    duration_seconds: float = 4.0
    min_valid_frames: int = 20
    min_valid_fraction: float = 0.8
    max_median_deviation: float = 0.05

    def __post_init__(self):
        if not math.isfinite(self.duration_seconds) or self.duration_seconds <= 0:
            raise ValueError("Calibration duration must be positive and finite")
        if self.min_valid_frames < 2:
            raise ValueError("Calibration requires at least two valid frames")
        if not 0 < self.min_valid_fraction <= 1 or not 0 <= self.max_median_deviation <= 1:
            raise ValueError("Invalid calibration quality limits")


@dataclass(frozen=True)
class BaselineProfile:
    schema_fingerprint: str
    values: tuple[float, ...]

    def compatible_values(self, schema: FeatureSchema) -> tuple[float, ...]:
        if self.schema_fingerprint != schema.fingerprint:
            raise ValueError("Baseline profile does not match the active feature schema")
        return validate_vector(self.values, len(schema.names))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            try:
                json.dump(
                    {"version": 1, "schema_fingerprint": self.schema_fingerprint, "values": self.values},
                    stream,
                    allow_nan=False,
                )
                stream.write("\n")
                stream.close()
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)

    @classmethod
    def load(cls, path: Path, schema: FeatureSchema) -> "BaselineProfile":
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("version") != 1:
            raise ValueError("Unsupported baseline profile format")
        fingerprint = record.get("schema_fingerprint")
        values = record.get("values")
        if not isinstance(fingerprint, str) or not isinstance(values, list):
            raise ValueError("Malformed baseline profile")
        profile = cls(fingerprint, validate_vector(values, len(schema.names)))
        profile.compatible_values(schema)
        return profile


@dataclass(frozen=True)
class CalibrationResult:
    profile: BaselineProfile | None
    reason: str
    valid_frames: int
    total_frames: int


class CalibrationSession:
    def __init__(self, config: CalibrationConfig, started_at: float):
        if not math.isfinite(started_at):
            raise ValueError("Calibration requires a finite start time")
        self.config = config
        self.started_at = started_at
        self._previous_at = started_at
        self._schema = None
        self._samples = []
        self._total_frames = 0
        self._complete = False

    @property
    def valid_frames(self) -> int:
        return len(self._samples)

    def observe(
        self, now: float, values: tuple[float, ...] | None, schema: FeatureSchema | None
    ) -> CalibrationResult | None:
        if self._complete:
            raise ValueError("Calibration session has already finished")
        if not math.isfinite(now) or now < self._previous_at:
            raise ValueError("Calibration timestamps must be finite and nondecreasing")
        # Count at most one observation per timestamp.
        if now > self._previous_at:
            self._total_frames += 1
            self._previous_at = now
            if values is not None and schema is not None:
                if self._schema is None:
                    self._schema = schema
                elif self._schema.fingerprint != schema.fingerprint:
                    return self._finish(None, "feature schema changed during calibration")
                try:
                    self._samples.append(validate_vector(values, len(schema.names)))
                except ValueError:
                    pass

        if now - self.started_at < self.config.duration_seconds:
            return None
        fraction = self.valid_frames / self._total_frames
        if fraction < self.config.min_valid_fraction:
            return self._finish(None, f"too few valid frames ({fraction:.0%} tracked, "
                                      f"need {self.config.min_valid_fraction:.0%})")
        if self.valid_frames < self.config.min_valid_frames:
            return self._finish(None, f"only {self.valid_frames}/{self.config.min_valid_frames} "
                                      "frames, try a longer capture")
        assert self._schema is not None
        columns = list(zip(*self._samples, strict=True))
        center = tuple(median(column) for column in columns)
        deviations = [
            median(abs(sample - typical) for sample in column)
            for column, typical in zip(columns, center, strict=True)
        ]
        largest_deviation = max(deviations)
        if largest_deviation > self.config.max_median_deviation:
            name = self._schema.names[deviations.index(largest_deviation)]
            return self._finish(None, f"{name} varied ({largest_deviation:.3f} > "
                                      f"{self.config.max_median_deviation:.3f})")
        return self._finish(
            BaselineProfile(self._schema.fingerprint, center), "baseline saved"
        )

    def _finish(self, profile: BaselineProfile | None, reason: str) -> CalibrationResult:
        self._complete = True
        return CalibrationResult(profile, reason, self.valid_frames, self._total_frames)
