"""Shared still/frame Face Landmarker and gated SynPAIN extraction CLI."""

import argparse
from collections import Counter
import csv
from hashlib import file_digest, sha256
from importlib.metadata import version
from io import BytesIO, StringIO
import json
from math import isfinite
from pathlib import Path
import sqlite3
import sys
from tempfile import NamedTemporaryFile

from .features import (
    EXTRACTOR_VERSION, PREPROCESSING, SCHEMA_VERSION, FeatureSchema, Observation, validate_vector,
)

DEFAULT_ASSET = Path("artifacts/face_landmarker.task")
MP_COEFFICIENT_COUNT = 51


def prepare_rgb(frame, color):
    try:
        import numpy as np
    except ImportError as error:
        raise RuntimeError("NumPy is required for Face Landmarker frame input") from error
    if not isinstance(frame, np.ndarray) or frame.dtype != np.uint8 or frame.ndim != 3:
        raise ValueError("Expected a uint8 image with three color channels")
    if not frame.size or frame.shape[2] != 3:
        raise ValueError("Expected a nonempty image with three color channels")
    if color not in ("BGR", "RGB"):
        raise ValueError("Frame color must be BGR or RGB")
    return np.ascontiguousarray(frame[..., ::-1] if color == "BGR" else frame)


def decode_result(result, width, height, asset_sha256, mediapipe_version, expected_schema=None):
    faces = result.face_landmarks
    if len(faces) != 1:
        return Observation(reason="no face" if not faces else "multiple faces")
    landmarks = tuple((point.x, point.y, point.z) for point in faces[0])
    if len(landmarks) < 400 or any(not all(map(isfinite, point)) for point in landmarks):
        return Observation(reason="unusable landmarks")
    visible = [(x, y) for x, y, _ in landmarks if 0 <= x <= 1 and 0 <= y <= 1]
    if len(visible) < 0.95 * len(landmarks):
        return Observation(reason="face clipped")
    xs, ys = zip(*visible)
    span_x, span_y = max(xs) - min(xs), max(ys) - min(ys)
    if span_x < 0.12 or span_y < 0.12 or min(span_x * width, span_y * height) < 48:
        return Observation(reason="face too small")
    if len(result.face_blendshapes) != 1:
        return Observation(reason="blendshapes unavailable", landmarks=landmarks)
    scores = {}
    for category in result.face_blendshapes[0]:
        name = category.category_name
        if not isinstance(name, str) or not name or name in scores:
            return Observation(reason="invalid blendshape names", landmarks=landmarks)
        scores[name] = category.score
    scores.pop("_neutral", None)
    names = tuple(sorted(scores))
    try:
        schema = FeatureSchema(names, asset_sha256, mediapipe_version)
        values = validate_vector((scores[name] for name in names), MP_COEFFICIENT_COUNT)
    except ValueError:
        return Observation(reason="invalid blendshape values", landmarks=landmarks)
    if expected_schema is not None and schema != expected_schema:
        return Observation(reason="blendshape schema mismatch", landmarks=landmarks)
    return Observation(values, landmarks, "valid", schema)


class FaceExtractor:
    def __init__(self, asset_path):
        asset = Path(asset_path)
        if not asset.is_file():
            raise FileNotFoundError(f"Face Landmarker .task asset missing: {asset}")
        try:
            import mediapipe as mp
        except ImportError as error:
            raise RuntimeError("MediaPipe is required for real face extraction") from error
        with asset.open("rb") as stream:
            self.asset_sha256 = file_digest(stream, "sha256").hexdigest()
        self.mediapipe_version = version("mediapipe")
        self.schema = None
        self._mp = mp
        options = mp.tasks.vision.FaceLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(asset)),
            running_mode=mp.tasks.vision.RunningMode.IMAGE,
            num_faces=2,
            output_face_blendshapes=True,
        )
        self._landmarker = mp.tasks.vision.FaceLandmarker.create_from_options(options)

    @property
    def signature(self):
        return (self.asset_sha256, self.mediapipe_version, EXTRACTOR_VERSION,
                SCHEMA_VERSION, PREPROCESSING)

    def bind_schema(self, schema):
        if (schema.asset_sha256 != self.asset_sha256 or
                schema.mediapipe_version != self.mediapipe_version or
                (self.schema is not None and schema != self.schema)):
            raise ValueError("Feature schema does not match this Face Landmarker")
        self.schema = schema

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._landmarker.close()

    def observe(self, frame, color="BGR"):
        try:
            rgb = prepare_rgb(frame, color)
        except ValueError:
            return Observation(reason="malformed frame")
        try:
            image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
            result = self._landmarker.detect(image)
        except (ValueError, RuntimeError):
            return Observation(reason="Face Landmarker failed")
        observation = decode_result(result, rgb.shape[1], rgb.shape[0],
                                    self.asset_sha256, self.mediapipe_version, self.schema)
        if observation.schema is not None:
            self.bind_schema(observation.schema)
        return observation


def select_smoke_pairs(rows):
    def rank(row):
        return sha256(f"synpain-m1:{row['pair_id']}".encode()).digest()

    ordered = sorted(rows, key=rank)
    groups = {}
    for row in ordered:
        key = (row["label"], row["gender"], row["age_group"], row["ethnicity"])
        groups.setdefault(key, row)
    if len(groups) != 40:
        raise ValueError("The 50-pair smoke run requires all 40 documented strata")
    selected = list(groups.values())
    selected_ids = {row["pair_id"] for row in selected}
    observed = Counter((row["split"], row["label"]) for row in selected)
    remaining = [row for row in ordered if row["pair_id"] not in selected_ids]
    while len(selected) < 50:
        index = min(range(len(remaining)),
                    key=lambda i: observed[remaining[i]["split"], remaining[i]["label"]])
        row = remaining.pop(index)
        selected.append(row)
        observed[row["split"], row["label"]] += 1
    return selected


def extract_pair(raw, row, extractor, cache):
    import numpy as np
    from PIL import Image

    boxes = [tuple(json.loads(row[f"{role}_box"])) for role in ("neutral", "expressive")]
    checksum = row["source_sha256"]
    observations = [cache.get(checksum, box) for box in boxes]
    if not all(observation is not None for observation in observations):
        source = raw / row["source_path"]
        contents = source.read_bytes()
        if sha256(contents).hexdigest() != checksum:
            raise ValueError(f"Validated image has changed: {row['source_path']}")
        with Image.open(BytesIO(contents)) as image:
            for index, box in enumerate(boxes):
                if observations[index] is not None:
                    continue
                pixels = np.asarray(image.crop(box).convert("RGB"))
                observed = extractor.observe(pixels, color="RGB")
                observations[index] = observed
                if observed.values is not None:
                    cache.put(checksum, box, observed)
    return observations


def write_features(path, pairs):
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(("pair_id", "neutral", "expressive"))
    for pair_id, neutral, expressive in pairs:
        writer.writerow((pair_id, json.dumps(neutral), json.dumps(expressive)))
    contents = buffer.getvalue().encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(contents)
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return sha256(contents).hexdigest()


def run_dataset(args):
    from .cache import FeatureCache
    from .dataset import REVISION, SPLITS, digest, write_json
    from .manifest import load_validated_manifest

    # Bind the exact CSV checked by the M0 gate to the feature set.
    manifest_hash = digest(args.manifest) if args.manifest.is_file() else None
    rows = load_validated_manifest(args.manifest, args.validation_report)
    if manifest_hash != digest(args.manifest):
        raise ValueError("Manifest changed during extraction setup")

    raw = args.raw_root or args.manifest.parent / "raw" / "synpain" / REVISION
    smoke_file = args.features.with_name(f"{args.features.stem}_smoke.csv")
    smoke_report = smoke_file.with_suffix(".json")
    if args.smoke:
        rows = select_smoke_pairs(rows)
    output = smoke_file if args.smoke else args.features
    pairs, rejections = [], []
    groups = Counter()
    with FaceExtractor(args.asset) as extractor, FeatureCache(args.cache, extractor) as cache:
        if args.all:
            try:
                receipt = json.loads(smoke_report.read_text(encoding="utf-8"))
                if (receipt.get("status") != "smoke_passed" or
                        receipt.get("manifest_sha256") != manifest_hash or
                        receipt.get("extractor_signature") != list(extractor.signature)):
                    raise ValueError("Smoke run receipt does not match this manifest and extractor")
            except (OSError, ValueError) as error:
                raise ValueError(f"Run the 50-pair smoke extraction first: {error}") from error
        for index, row in enumerate(rows, 1):
            observations = extract_pair(raw, row, extractor, cache)
            if all(obs.values is not None for obs in observations):
                pairs.append((row["pair_id"], *(obs.values for obs in observations)))
                groups[row["split"], row["label"]] += 1
            else:
                rejections.append({
                    "pair_id": row["pair_id"], "split": row["split"], "label": row["label"],
                    "gender": row["gender"], "age_group": row["age_group"],
                    "ethnicity": row["ethnicity"],
                    "reasons": {role: obs.reason for role, obs in zip(("neutral", "expressive"),
                                                                     observations)
                                if obs.values is None},
                })
            if index % 250 == 0 or index == len(rows):
                print(f"Processed {index}/{len(rows)} pairs, accepted {len(pairs)}", flush=True)
        complete = all(groups[split, label] for split in SPLITS for label in ("0", "1"))
        report = {
            "status": ("smoke_passed" if args.smoke else "complete") if complete else "failed",
            "manifest_sha256": manifest_hash, "extractor_signature": list(extractor.signature),
            "schema": extractor.schema.to_dict() if extractor.schema else None,
            "total_pairs": len(rows), "accepted_pairs": len(pairs), "rejections": rejections,
            "accepted_by_split_and_label": {split: {label: groups[split, label]
                                                   for label in ("0", "1")} for split in SPLITS},
            "features_sha256": write_features(output, pairs),
        }
        write_json(output.with_suffix(".json"), report)
    if not complete:
        raise ValueError("Extraction has no usable pairs for one or more split/label combinations")


def run_image(args):
    from .dataset import FILENAME
    known_raw_root = (args.manifest.parent / "raw").resolve()
    if args.image.resolve().is_relative_to(known_raw_root) or FILENAME.fullmatch(args.image.name):
        raise ValueError("Use gated manifest extraction for SynPAIN stills")
    with FaceExtractor(args.asset) as extractor:
        import numpy as np
        from PIL import Image, ImageOps
        with Image.open(args.image) as image:
            rgb = np.asarray(ImageOps.exif_transpose(image).convert("RGB"))
        observed = extractor.observe(rgb, color="RGB")
        print(json.dumps({"reason": observed.reason, "landmarks": len(observed.landmarks),
                          "coefficients": dict(zip(observed.schema.names, observed.values))
                          if observed.values is not None else None}))
    return 0 if observed.values is not None else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--image", type=Path, help="One local non-SynPAIN image")
    actions.add_argument("--smoke", action="store_true", help="Extract 50 verified pairs")
    actions.add_argument("--all", action="store_true", help="Extract all verified pairs")
    parser.add_argument("--asset", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--manifest", type=Path, default=Path("data/manifest.csv"))
    parser.add_argument("--validation-report", type=Path, default=Path("reports/dataset_validation.json"))
    parser.add_argument("--raw-root", type=Path)
    parser.add_argument("--features", type=Path, default=Path("data/processed/features.csv"))
    parser.add_argument("--cache", type=Path, default=Path("data/processed/blendshapes.sqlite3"))
    args = parser.parse_args(argv)
    try:
        if args.image is not None:
            return run_image(args)
        run_dataset(args)
        return 0
    except (ImportError, OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        print(f"Extraction stopped: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
