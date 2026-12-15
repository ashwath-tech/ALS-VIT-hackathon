"""Explicit fixture tests. No MediaPipe inference or SynPAIN processing."""

from dataclasses import replace
from collections import Counter
import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import importlib.util
import json
import unittest
from unittest.mock import patch

from continuum.cache import FeatureCache
from continuum.extractor import decode_result, extract_pair, prepare_rgb, run_dataset, select_smoke_pairs
from continuum.features import FeatureSchema, Observation, transform
from continuum.manifest import load_validated_manifest

FIXTURE_SHA = "a" * 64


class FixtureExtractor:
    def __init__(self, asset_sha256=FIXTURE_SHA):
        self.signature = (asset_sha256, "fixture", 1, 1, "rgb-uint8/mediapipe-image/v1")
        self.schema = None
        self.calls = 0

    def bind_schema(self, schema):
        self.schema = schema

    def observe(self, pixels, color):
        self.calls += 1
        assert color == "RGB"
        self.schema = FeatureSchema(("fixtureA", "fixtureB"), self.signature[0], "fixture")
        return Observation((float(pixels[0, 0, 0]) / 255, 0.5), schema=self.schema)


def fixture_result():
    points = [SimpleNamespace(x=x, y=y, z=0) for x, y in ((0.2, 0.3), (0.7, 0.8))] * 239
    categories = [SimpleNamespace(category_name=f"fixture{i:02}", score=i / 100)
                  for i in reversed(range(51))]
    categories.append(SimpleNamespace(category_name="_neutral", score=0))
    return SimpleNamespace(face_landmarks=[points], face_blendshapes=[categories])


class FeatureTests(unittest.TestCase):
    def test_shared_feature_transform_and_schema(self):
        schema = FeatureSchema(("fixtureA", "fixtureB"), FIXTURE_SHA, "fixture")
        self.assertEqual(FeatureSchema.from_dict(schema.to_dict()), schema)
        self.assertNotEqual(schema.fingerprint,
                            replace(schema, asset_sha256="b" * 64).fingerprint)
        self.assertEqual(transform((0.75, 0.25)), (0.75, 0.25))
        self.assertEqual(transform((0.75, 0.25), (0.25, 0.75)), (0.75, 0.25, 0.5, -0.5))
        for values in ((float("nan"),), (True,), (-0.5,), ()):
            with self.assertRaises(ValueError):
                transform(values)

    def test_adapter_orders_blendshape_output_and_rejects_bad_observations(self):
        result = fixture_result()
        decoded = decode_result(result, 640, 480, FIXTURE_SHA, "fixture")
        self.assertEqual(decoded.values, tuple(i / 100 for i in range(51)))
        self.assertEqual(decoded.schema.names[0], "fixture00")
        self.assertNotIn("_neutral", decoded.schema.names)
        self.assertEqual(decode_result(result, 40, 40, FIXTURE_SHA, "fixture").reason,
                         "face too small")
        result.face_landmarks *= 2
        self.assertEqual(decode_result(result, 640, 480, FIXTURE_SHA, "fixture").reason,
                         "multiple faces")
        result.face_landmarks.clear()
        self.assertIsNone(decode_result(result, 640, 480, FIXTURE_SHA, "fixture").values)

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "NumPy unavailable")
    def test_rgb_still_and_bgr_frame_prepare_identically(self):
        import numpy as np

        rgb = np.asarray([[[12, 40, 91], [5, 3, 1]]], dtype=np.uint8)
        prepared = prepare_rgb(rgb[..., ::-1], "BGR")
        np.testing.assert_array_equal(prepare_rgb(rgb, "RGB"), prepared)
        self.assertTrue(prepared.flags.c_contiguous)
        with self.assertRaises(ValueError):
            prepare_rgb(rgb.astype(float), "RGB")

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "NumPy unavailable")
    def test_fixture_pair_reuses_persisted_vectors_and_invalidates_on_asset_change(self):
        from hashlib import sha256
        from PIL import Image

        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "fixture.png"
            image = Image.new("RGB", (4, 2), (0, 0, 0))
            image.paste((255, 0, 0), (2, 0, 4, 2))
            image.save(path)
            row = {
                "source_path": path.name, "source_sha256": sha256(path.read_bytes()).hexdigest(),
                "neutral_box": "[0,0,2,2]", "expressive_box": "[2,0,4,2]",
            }
            db = root / "features.sqlite3"
            initial = FixtureExtractor()
            with FeatureCache(db, initial) as cache:
                observations = extract_pair(root, row, initial, cache)
                self.assertEqual([obs.values[0] for obs in observations], [0.0, 1.0])
            self.assertEqual(initial.calls, 2)
            fresh = FixtureExtractor()
            with FeatureCache(db, fresh) as cache:
                self.assertIsNone(cache.get(row["source_sha256"], (0, 0, 3, 2)))
                self.assertEqual([obs.values for obs in extract_pair(root, row, fresh, cache)],
                                 [obs.values for obs in observations])
            self.assertEqual(fresh.calls, 0)
            changed = FixtureExtractor("b" * 64)
            with FeatureCache(db, changed) as cache:
                extract_pair(root, row, changed, cache)
            self.assertEqual(changed.calls, 2)

    def test_smoke_selection_covers_full_intersections_and_is_repeatable(self):
        rows = [
            {"pair_id": f"{label}{gender}{age}{race}{repeat}", "label": str(label),
             "gender": str(gender), "age_group": str(age), "ethnicity": str(race),
             "split": split}
            for label in range(2) for gender in range(2) for age in range(2) for race in range(5)
            for repeat, split in enumerate(("train", "validation", "test"))
        ]
        selected = select_smoke_pairs(rows)
        self.assertEqual(len(selected), 50)
        self.assertEqual(len({row["pair_id"][:-1] for row in selected}), 40)
        self.assertEqual(selected, select_smoke_pairs(reversed(rows)))

    def test_manifest_requires_passed_report_and_matching_checksum(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            manifest = root / "manifest.csv"
            report = root / "report.json"
            manifest.write_text("unvalidated")
            report.write_text(json.dumps({"status": "failed"}))
            with self.assertRaisesRegex(ValueError, "M0 has not passed"):
                load_validated_manifest(manifest, report)
            from continuum.dataset import REVISION
            report.write_text(json.dumps({"status": "passed", "revision": REVISION}))
            with self.assertRaisesRegex(ValueError, "does not match"):
                load_validated_manifest(manifest, report)

    def test_manifest_preserves_verified_official_assignments(self):
        from continuum.dataset import REVISION
        from continuum.manifest import REQUIRED_COLUMNS

        with TemporaryDirectory() as folder:
            root = Path(folder)
            manifest, report = root / "manifest.csv", root / "report.json"
            with manifest.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=sorted(REQUIRED_COLUMNS))
                writer.writeheader()
                for fold, split in enumerate(("train", "validation", "test"), 3):
                    for label, expression in enumerate(("NoPain", "Pain")):
                        pair = f"fixture-{fold}-{label}"
                        writer.writerow({
                            "pair_id": pair, "identity_id": pair, "label": str(label),
                            "revision": REVISION, "split": split, "official_fold": str(fold),
                            "expression": expression, "source_path": f"SynPain/Images/{pair}.jpg",
                        })
            report.write_text(json.dumps({
                "status": "passed", "revision": REVISION, "decoded_pairs": 6,
                "manifest_sha256": sha256(manifest.read_bytes()).hexdigest(),
                "split_counts": {split: {"NoPain": 1, "Pain": 1}
                                 for split in ("train", "validation", "test")},
            }))
            with patch("continuum.manifest.COUNTS", {"SynPain/Images": 6}):
                rows = load_validated_manifest(manifest, report)
            self.assertEqual(Counter(row["split"] for row in rows),
                             {"train": 2, "validation": 2, "test": 2})

    def test_full_fixture_export_requires_completed_smoke_and_binds_receipts(self):
        rows = [
            {"pair_id": f"{label}{gender}{age}{race}{repeat}", "label": str(label),
             "gender": str(gender), "age_group": str(age), "ethnicity": str(race), "split": split}
            for label in range(2) for gender in range(2) for age in range(2) for race in range(5)
            for repeat, split in enumerate(("train", "validation", "test"))
        ]

        class FixturePairExtractor(FixtureExtractor):
            def __enter__(self):
                self.schema = FeatureSchema(("fixtureA", "fixtureB"), FIXTURE_SHA, "fixture")
                return self

            def __exit__(self, *args):
                pass

        def observe_pair(raw, row, extractor, cache):
            observation = Observation((0.3, 0.4), schema=extractor.schema)
            return [observation, observation]

        with TemporaryDirectory() as folder:
            root = Path(folder)
            args = SimpleNamespace(
                asset=Path("unused-fixture.task"), manifest=root / "fixture-manifest.csv",
                validation_report=root / "fixture-validation.json", raw_root=root,
                features=root / "fixture-features.csv", cache=root / "fixture-cache.sqlite",
                smoke=False, all=True,
            )
            args.manifest.write_text("explicit fixture")
            with (
                patch("continuum.manifest.load_validated_manifest", return_value=rows),
                patch("continuum.extractor.FaceExtractor", return_value=FixturePairExtractor()),
                patch("continuum.extractor.extract_pair", side_effect=observe_pair),
                patch("builtins.print"),
            ):
                with self.assertRaisesRegex(ValueError, "50-pair smoke"):
                    run_dataset(args)
                args.smoke, args.all = True, False
                run_dataset(args)
                args.smoke, args.all = False, True
                run_dataset(args)
            receipt = json.loads(args.features.with_suffix(".json").read_text())
            self.assertEqual(receipt["status"], "complete")
            self.assertEqual(receipt["accepted_pairs"], 120)
            self.assertEqual(receipt["features_sha256"], sha256(args.features.read_bytes()).hexdigest())
