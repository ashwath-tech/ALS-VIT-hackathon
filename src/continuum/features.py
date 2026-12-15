"""Versioned blendshape ordering and shared training/inference transformations."""

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from math import isfinite
from numbers import Real
import re


SCHEMA_VERSION = 1
EXTRACTOR_VERSION = 1
PREPROCESSING = "rgb-uint8/mediapipe-image/v1"


@dataclass(frozen=True)
class Observation:
    values: tuple[float, ...] | None = None
    landmarks: tuple[tuple[float, float, float], ...] = ()
    reason: str = "valid"
    schema: "FeatureSchema | None" = None


@dataclass(frozen=True)
class FeatureSchema:
    names: tuple[str, ...]
    asset_sha256: str
    mediapipe_version: str
    schema_version: int = SCHEMA_VERSION
    extractor_version: int = EXTRACTOR_VERSION
    preprocessing: str = PREPROCESSING

    def __post_init__(self):
        if (not isinstance(self.names, tuple) or not self.names or
                any(not isinstance(name, str) or not name or name == "_neutral" for name in self.names)
                or tuple(sorted(set(self.names))) != self.names):
            raise ValueError("Expected unique blendshape names in canonical order")
        if (not isinstance(self.asset_sha256, str) or
                not re.fullmatch(r"[0-9a-f]{64}", self.asset_sha256)):
            raise ValueError("Expected a SHA-256 digest for the Face Landmarker asset")
        if not isinstance(self.mediapipe_version, str) or not self.mediapipe_version:
            raise ValueError("Expected a MediaPipe version")
        if (type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION or
                type(self.extractor_version) is not int or self.extractor_version != EXTRACTOR_VERSION or
                self.preprocessing != PREPROCESSING):
            raise ValueError("Unsupported feature schema, extractor version or preprocessing")

    def to_dict(self):
        return {**asdict(self), "names": list(self.names)}

    @classmethod
    def from_dict(cls, data):
        expected = {"names", "asset_sha256", "mediapipe_version", "schema_version",
                    "extractor_version", "preprocessing"}
        if not isinstance(data, dict) or data.keys() != expected or not isinstance(data["names"], list):
            raise ValueError("Malformed feature schema")
        return cls(**{**data, "names": tuple(data["names"])})

    @property
    def fingerprint(self):
        canonical = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return sha256(canonical.encode()).hexdigest()


def validate_vector(values, expected_size):
    try:
        coefficients = tuple(values)
    except TypeError as error:
        raise ValueError("Expected a blendshape vector") from error
    if len(coefficients) != expected_size or not coefficients:
        raise ValueError("Unexpected feature vector length")
    if any(not isinstance(value, Real) or isinstance(value, bool)
           or not isfinite(value) or not 0 <= value <= 1 for value in coefficients):
        raise ValueError("Blendshape coefficients must be finite numbers in [0, 1]")
    return tuple(float(value) for value in coefficients)


def transform(expression, neutral=None):
    """Return E, or E followed by its signed per-coefficient difference from N."""
    try:
        values = tuple(expression)
    except TypeError as error:
        raise ValueError("Expected an expressive blendshape vector") from error
    expressive = validate_vector(values, len(values))
    if neutral is None:
        return expressive
    baseline = validate_vector(neutral, len(expressive))
    return expressive + tuple(value - reference for value, reference in zip(expressive, baseline))
