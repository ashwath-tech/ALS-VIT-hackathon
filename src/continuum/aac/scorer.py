"""Isolated local XGBoost inference. Reads coefficients only, never opens a camera."""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
from continuum.baseline import BaselineProfile
from continuum.features import Observation
from continuum.predictors import XGBoostPredictor
from continuum.webcam import score_observation


def run(mode):
    predictor = XGBoostPredictor.load(ROOT / "artifacts", mode)
    baseline = None
    if mode == "personalised":
        baseline = BaselineProfile.load(
            ROOT / "data/profiles/default.json", predictor.schema
        )
    print(json.dumps([predictor.threshold, predictor.schema.fingerprint]), flush=True)
    for line in sys.stdin:
        fingerprint, values = json.loads(line)
        if fingerprint != predictor.schema.fingerprint:
            raise ValueError("Incompatible feature schema")
        score, _ = score_observation(
            Observation(values, schema=predictor.schema), predictor, mode, baseline
        )
        print(json.dumps(score, allow_nan=False), flush=True)


if __name__ == "__main__":
    run(sys.argv[1])
