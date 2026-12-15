"""Pipeline plumbing tests using only explicitly artificial numeric rows."""

import csv
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from continuum.features import FeatureSchema
from continuum.predictors import MockPredictor, XGBoostPredictor, model_feature_names
from continuum.train import _join_features, load_dataset, train_models


FIXTURE_SCHEMA = FeatureSchema(("brow", "jaw"), "f" * 64, "fixture")


def fixture_rows(copies=1):
    manifest, features = [], []
    for split, fold in (("train", "1"), ("validation", "4"), ("test", "5")):
        for label in ("0", "1"):
            for index in range(copies):
                pair_id = f"fixture-{split}-{label}-{index}"
                manifest.append({
                    "pair_id": pair_id,
                    "identity_id": pair_id,
                    "label": label,
                    "split": split,
                    "official_fold": fold,
                })
                neutral = 0.15 + (index % 20) * 0.005
                expressive = neutral + (0.5 if label == "1" else 0.0)
                features.append({
                    "pair_id": pair_id,
                    "neutral": json.dumps([neutral, neutral]),
                    "expressive": json.dumps([expressive, neutral]),
                })
    return manifest, features


class TrainingTests(unittest.TestCase):
    def test_shared_pairs_and_variant_column_order(self):
        manifest, features = fixture_rows()
        dataset = _join_features(manifest, list(reversed(features)), FIXTURE_SCHEMA)
        positive = dataset.splits["validation"][1]
        self.assertEqual(positive.pair_id, "fixture-validation-1-0")
        self.assertEqual(positive.vector("generic"), (0.65, 0.15))
        self.assertEqual(positive.vector("personalised"), (0.65, 0.15, 0.5, 0.0))
        self.assertEqual(model_feature_names(FIXTURE_SCHEMA, "personalised"),
                         ("expression_brow", "expression_jaw", "delta_brow", "delta_jaw"))

    def test_fold_mismatch_and_identity_leakage_are_rejected(self):
        manifest, features = fixture_rows()
        manifest[0]["official_fold"] = "4"
        with self.assertRaisesRegex(ValueError, "official folds"):
            _join_features(manifest, features, FIXTURE_SCHEMA)
        manifest[0]["official_fold"] = "1"
        manifest[-1]["identity_id"] = manifest[0]["identity_id"]
        with self.assertRaisesRegex(ValueError, "multiple splits"):
            _join_features(manifest, features, FIXTURE_SCHEMA)

    def test_invalid_and_incomplete_pairs_fail_before_training(self):
        manifest, features = fixture_rows()
        with self.assertRaisesRegex(ValueError, "Both classes"):
            _join_features(manifest, features[:-1], FIXTURE_SCHEMA)
        with self.assertRaisesRegex(ValueError, "duplicate feature pair"):
            _join_features(manifest, [*features, features[0]], FIXTURE_SCHEMA)
        features[0]["neutral"] = "[0, true]"
        with self.assertRaisesRegex(ValueError, "coefficients"):
            _join_features(manifest, features, FIXTURE_SCHEMA)

    def test_production_loader_requires_passed_m0(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.csv"
            manifest.write_text("pair_id\nfixture\n", encoding="utf-8")
            report = root / "report.json"
            report.write_text('{"status": "awaiting_visual_review"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "M0 validation required"):
                load_dataset(manifest, report, root / "features.csv")

    def test_feature_receipt_binds_complete_export_to_manifest(self):
        fixture_manifest, fixture_features = fixture_rows()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.csv"
            manifest.write_text("explicit numerical fixture manifest", encoding="utf-8")
            features = root / "features.csv"
            with features.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(fixture_features[0]))
                writer.writeheader()
                writer.writerows(fixture_features)
            receipt = {
                "status": "complete",
                "manifest_sha256": sha256(manifest.read_bytes()).hexdigest(),
                "features_sha256": sha256(features.read_bytes()).hexdigest(),
                "schema": FIXTURE_SCHEMA.to_dict(),
                "total_pairs": len(fixture_manifest),
                "accepted_pairs": len(fixture_features),
            }
            report = features.with_suffix(".json")
            report.write_text(json.dumps(receipt), encoding="utf-8")
            with patch("continuum.train.load_validated_manifest", return_value=fixture_manifest):
                loaded = load_dataset(manifest, root / "m0.json", features)
                self.assertEqual(loaded.manifest_sha256, receipt["manifest_sha256"])
                receipt["status"] = "smoke"
                report.write_text(json.dumps(receipt), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "complete extraction"):
                    load_dataset(manifest, root / "m0.json", features)
                receipt["status"] = "complete"
                report.write_text(json.dumps(receipt), encoding="utf-8")
                with features.open("a", encoding="utf-8") as stream:
                    stream.write("\n")
                with self.assertRaisesRegex(ValueError, "checksum"):
                    load_dataset(manifest, root / "m0.json", features)

    def test_predictor_rejects_incompatible_schema_before_loading_runtime(self):
        other_schema = FeatureSchema(("eye", "jaw"), "f" * 64, "fixture")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "feature_schema.json").write_text(json.dumps({
                "artifact_format": 1,
                "schema": FIXTURE_SCHEMA.to_dict(),
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "feature schema"):
                XGBoostPredictor.load(root, "generic", other_schema)

    def test_mock_predictor_has_explicit_fixed_score(self):
        self.assertEqual(MockPredictor(0.25).predict((0.0,)), 0.25)
        with self.assertRaises(ValueError):
            MockPredictor(float("nan"))

    @unittest.skipUnless(all(importlib.util.find_spec(name) for name in ("xgboost", "sklearn", "numpy")),
                         "Native fixture round trip requires XGBoost, scikit-learn and NumPy")
    def test_native_artifacts_reload_in_fresh_process(self):
        manifest, features = fixture_rows(copies=20)
        dataset = _join_features(manifest, features, FIXTURE_SCHEMA)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            digest = sha256(b"fixture manifest").hexdigest()
            train_models(dataset, root, manifest_sha256=digest,
                         evaluation_source="artificial numeric fixture")
            for mode in ("generic", "personalised"):
                predictor = XGBoostPredictor.load(root, mode, FIXTURE_SCHEMA)
                vector = dataset.splits["validation"][0].vector(mode)
                result = subprocess.check_output([
                    sys.executable, "-c",
                    "import json, sys; from pathlib import Path; "
                    "from continuum.predictors import XGBoostPredictor; "
                    "model = XGBoostPredictor.load(Path(sys.argv[1]), sys.argv[2]); "
                    "print(model.predict(json.loads(sys.argv[3])))",
                    directory, mode, json.dumps(vector),
                ], text=True)
                self.assertAlmostEqual(float(result), predictor.predict(vector))
            receipt = json.loads((root / "metrics.json").read_text())
            self.assertEqual(receipt["manifest_sha256"], digest)
            self.assertEqual(receipt["evaluation"], "artificial numeric fixture")
            self.assertEqual(receipt["splits"]["test"]["accepted_class_counts"], {"0": 20, "1": 20})
            (root / "generic.json").write_text("corrupted", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "checksums"):
                XGBoostPredictor.load(root, "generic", FIXTURE_SCHEMA)
