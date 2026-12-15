"""Prediction interfaces and loading for a compatible Continuum model."""

from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from typing import Protocol

from .features import FeatureSchema

MODES = ("generic", "personalised")
ARTIFACT_FORMAT = 1
MODEL_FILES = {
    "generic": "generic.json",
    "personalised": "personalised.json",
}


def model_feature_names(schema: FeatureSchema, mode: str) -> tuple[str, ...]:
    """Name the columns in the order returned by the shared transform."""
    if mode not in MODES:
        raise ValueError(f"Unknown model mode: {mode}")
    expression = tuple(f"expression_{name}" for name in schema.names)
    if mode == "generic":
        return expression
    return expression + tuple(f"delta_{name}" for name in schema.names)


class Predictor(Protocol):
    def predict(self, features: Sequence[float]) -> float:
        """Return the positive-class score for a transformed observation."""
        ...


@dataclass(frozen=True)
class MockPredictor:
    """Fixed scores for integration tests and explicitly labelled test demos."""

    score: float = 0.9

    def __post_init__(self):
        if not isfinite(self.score) or not 0 <= self.score <= 1:
            raise ValueError("Mock score must be in [0, 1]")

    def predict(self, features: Sequence[float]) -> float:
        return self.score


class XGBoostPredictor:
    def __init__(self, model, schema: FeatureSchema, mode: str, threshold: float, rounds: int):
        self._model = model
        self.schema = schema
        self.mode = mode
        self.threshold = threshold
        self._rounds = rounds
        self._columns = model_feature_names(schema, mode)

    @classmethod
    def load(
        cls, artifact_dir: Path, mode: str, schema: FeatureSchema | None = None
    ) -> "XGBoostPredictor":
        """Check provenance and the feature contract before importing the runtime."""
        if mode not in MODES:
            raise ValueError(f"Unknown model mode: {mode}")
        artifact_dir = Path(artifact_dir)
        try:
            contract = json.loads((artifact_dir / "feature_schema.json").read_text())
            if contract["artifact_format"] != ARTIFACT_FORMAT:
                raise ValueError("Unsupported model artifact format")
            model_schema = FeatureSchema.from_dict(contract["schema"])
            if schema is not None and schema.fingerprint != model_schema.fingerprint:
                raise ValueError("Model feature schema does not match the extractor")
            model_bytes = (artifact_dir / MODEL_FILES[mode]).read_bytes()
            thresholds_bytes = (artifact_dir / "thresholds.json").read_bytes()
            details = contract["models"][mode]
            if (
                sha256(model_bytes).hexdigest() != details["sha256"]
                or sha256(thresholds_bytes).hexdigest() != contract["thresholds_sha256"]
            ):
                raise ValueError("Model bundle checksums do not match")
            feature_names = model_feature_names(model_schema, mode)
            if list(feature_names) != details["columns"]:
                raise ValueError("Model column order does not match the feature schema")
            threshold = float(json.loads(thresholds_bytes)[mode])
            rounds = details["rounds"]
            if not isfinite(threshold) or not 0 <= threshold <= 1:
                raise ValueError("Invalid model threshold")
            if type(rounds) is not int or rounds < 1:
                raise ValueError("Invalid model boosting-round count")
        except (KeyError, TypeError) as error:
            raise ValueError("Malformed model bundle") from error

        try:
            import xgboost as xgb

            model = xgb.Booster(params={"nthread": 1})
            model.load_model(bytearray(model_bytes))
            if (
                model.attr("continuum_schema") != model_schema.fingerprint
                or model.attr("continuum_mode") != mode
                or model.feature_names != list(feature_names)
                or model.num_features() != len(feature_names)
                or rounds > model.num_boosted_rounds()
            ):
                raise ValueError("Saved booster does not match its feature contract")
        except (ImportError, OSError) as error:
            raise RuntimeError("XGBoost runtime is unavailable") from error
        except xgb.core.XGBoostError as error:
            raise ValueError("Unable to load the saved XGBoost booster") from error
        return cls(model, model_schema, mode, threshold, rounds)

    def predict(self, features: Sequence[float]) -> float:
        values = tuple(float(value) for value in features)
        if len(values) != len(self._columns) or not all(map(isfinite, values)):
            raise ValueError("Invalid transformed feature vector for the model")
        import numpy as np
        import xgboost as xgb

        matrix = xgb.DMatrix(
            np.asarray([values], dtype=np.float32), feature_names=list(self._columns), nthread=1
        )
        try:
            score = float(self._model.predict(matrix, iteration_range=(0, self._rounds))[0])
        except xgb.core.XGBoostError as error:
            raise RuntimeError("XGBoost could not score the observation") from error
        if not isfinite(score) or not 0 <= score <= 1:
            raise ValueError("Model returned an invalid score")
        return score
