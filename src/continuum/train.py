"""Train and compare Continuum models using the same validated SynPAIN pairs."""

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
from hashlib import file_digest
from itertools import product
import json
from math import isclose
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .dataset import SPLITS
from .features import FeatureSchema, transform, validate_vector
from .manifest import OFFICIAL_SPLITS, load_validated_manifest
from .predictors import (
    ARTIFACT_FORMAT, MODEL_FILES, MODES, XGBoostPredictor, model_feature_names,
)

@dataclass(frozen=True)
class TrainingPair:
    pair_id: str
    identity_id: str
    split: str
    official_fold: str
    label: int
    neutral: tuple[float, ...]
    expressive: tuple[float, ...]
    age_group: str = ""
    gender: str = ""
    ethnicity: str = ""

    def vector(self, mode: str) -> tuple[float, ...]:
        return transform(self.expressive, self.neutral if mode == "personalised" else None)


@dataclass
class TrainingDataset:
    schema: FeatureSchema
    splits: dict[str, list[TrainingPair]]
    inventory_counts: dict[str, Counter[int]]
    manifest_sha256: str | None = None


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _read_vector(value: str, schema: FeatureSchema) -> tuple[float, ...]:
    vector = json.loads(value)
    if not isinstance(vector, list):
        raise ValueError("Expected a blendshape vector in the feature export")
    return validate_vector(vector, len(schema.names))


def _join_features(
    manifest: list[dict[str, str]], rows: list[dict[str, str]], schema: FeatureSchema
) -> TrainingDataset:
    by_pair = {}
    identity_split = {}
    inventory_counts = {split: Counter() for split in SPLITS}
    uses_official_folds = any(row.get("official_fold") for row in manifest)
    for row in manifest:
        pair_id, identity_id = row["pair_id"], row["identity_id"]
        split, label = row["split"], row["label"]
        fold = row.get("official_fold") or ""
        if not pair_id or not identity_id or pair_id in by_pair:
            raise ValueError("Missing or duplicate identity or pair ID in the manifest")
        if split not in SPLITS or label not in ("0", "1"):
            raise ValueError("Invalid split or label in the manifest")
        if identity_split.setdefault(identity_id, split) != split:
            raise ValueError("Identity appears in multiple splits")
        if uses_official_folds and OFFICIAL_SPLITS.get(fold) != split:
            raise ValueError("Manifest assignment is incompatible with the official folds")
        by_pair[pair_id] = row
        inventory_counts[split][int(label)] += 1

    splits: dict[str, list[TrainingPair]] = {split: [] for split in SPLITS}
    seen = set()
    for row in rows:
        pair_id = row["pair_id"]
        if pair_id not in by_pair or pair_id in seen:
            raise ValueError(f"Unknown or duplicate feature pair: {pair_id}")
        seen.add(pair_id)
        source = by_pair[pair_id]
        splits[source["split"]].append(TrainingPair(
            pair_id=pair_id,
            identity_id=source["identity_id"],
            split=source["split"],
            official_fold=source.get("official_fold") or "",
            label=int(source["label"]),
            neutral=_read_vector(row["neutral"], schema),
            expressive=_read_vector(row["expressive"], schema),
            age_group=source.get("age_group", ""),
            gender=source.get("gender", ""),
            ethnicity=source.get("ethnicity", ""),
        ))
    for split, pairs in splits.items():
        if {pair.label for pair in pairs} != {0, 1}:
            raise ValueError(f"Both classes are required after feature extraction in {split}")
        pairs.sort(key=lambda pair: pair.pair_id)
    return TrainingDataset(schema, splits, inventory_counts)


def load_dataset(manifest: Path, validation_report: Path, features: Path) -> TrainingDataset:
    try:
        manifest_digest = _digest(manifest)
    except OSError as error:
        raise ValueError(f"M0 validation required: {error}") from error
    verified_manifest = load_validated_manifest(manifest, validation_report)
    if _digest(manifest) != manifest_digest:
        raise ValueError("Manifest changed while it was being validated")
    receipt = json.loads(features.with_suffix(".json").read_text(encoding="utf-8"))
    if receipt.get("status") != "complete" or receipt.get("manifest_sha256") != manifest_digest:
        raise ValueError("A complete extraction of the verified manifest is required")
    features_digest = _digest(features)
    if receipt.get("features_sha256") != features_digest:
        raise ValueError("Feature export checksum does not match its extraction report")
    schema = FeatureSchema.from_dict(receipt["schema"])
    with features.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)) or not {"pair_id", "neutral", "expressive"} <= set(columns):
            raise ValueError("Feature export columns are missing or duplicated")
        rows = list(reader)
    if any(None in row or any(value is None for value in row.values()) for row in rows):
        raise ValueError("Malformed feature export row")
    if _digest(features) != features_digest:
        raise ValueError("Feature export changed while it was being read")
    if (
        receipt.get("total_pairs") != len(verified_manifest)
        or receipt.get("accepted_pairs") != len(rows)
    ):
        raise ValueError("Feature extraction pair counts do not match the receipts")
    dataset = _join_features(verified_manifest, rows, schema)
    dataset.manifest_sha256 = manifest_digest
    return dataset


def _threshold(metrics, labels, scores) -> float:
    precision, recall, thresholds = metrics.precision_recall_curve(labels, scores)
    candidates = (
        (2 * p * r / (p + r) if p + r else 0.0, threshold)
        for p, r, threshold in zip(precision, recall, thresholds)
    )
    return float(max(candidates)[1])


def _metrics(metrics, labels, scores, threshold):
    predicted = [int(score >= threshold) for score in scores]
    precision, recall, _ = metrics.precision_recall_curve(labels, scores)
    return {
        "accuracy": float(metrics.accuracy_score(labels, predicted)),
        "balanced_accuracy": float(metrics.balanced_accuracy_score(labels, predicted)),
        "precision": float(metrics.precision_score(labels, predicted, zero_division=0)),
        "recall": float(metrics.recall_score(labels, predicted, zero_division=0)),
        "f1": float(metrics.f1_score(labels, predicted, zero_division=0)),
        "roc_auc": float(metrics.roc_auc_score(labels, scores)),
        "pr_auc": float(metrics.auc(recall, precision)),
        "average_precision": float(metrics.average_precision_score(labels, scores)),
        "confusion_matrix": metrics.confusion_matrix(labels, predicted, labels=[0, 1]).tolist(),
    }


def _subgroups(metrics, pairs, scores, threshold):
    result = {}
    for attribute in ("age_group", "gender", "ethnicity"):
        groups = {}
        for pair, score in zip(pairs, scores, strict=True):
            value = getattr(pair, attribute)
            if value:
                groups.setdefault(value, []).append((pair.label, score))
        result[attribute] = {}
        for name, observations in sorted(groups.items()):
            labels, group_scores = zip(*observations)
            counts = Counter(labels)
            group = {"class_counts": dict(counts)}
            if counts[0] >= 10 and counts[1] >= 10:
                group.update(_metrics(metrics, labels, group_scores, threshold))
            result[attribute][name] = group
    return result


def _train_variant(dataset: TrainingDataset, mode: str, threads: int, seed: int):
    import numpy as np
    from sklearn import metrics
    import xgboost as xgb

    columns = list(model_feature_names(dataset.schema, mode))

    def matrix(split):
        pairs = dataset.splits[split]
        labels = [pair.label for pair in pairs]
        data = np.asarray([pair.vector(mode) for pair in pairs], dtype=np.float32)
        return xgb.DMatrix(data, label=labels, feature_names=columns, nthread=threads), labels

    train, train_labels = matrix("train")
    validation, validation_labels = matrix("validation")
    train_counts = Counter(train_labels)
    parameters = {
        "objective": "binary:logistic",
        "eval_metric": "auc",
        "tree_method": "hist",
        "seed": seed,
        "nthread": threads,
        "scale_pos_weight": train_counts[0] / train_counts[1],
    }
    candidates = []
    for depth, rate in product((3, 5), (0.05, 0.1)):
        selected_parameters = {**parameters, "max_depth": depth, "eta": rate}
        booster = xgb.train(
            selected_parameters,
            train,
            num_boost_round=250,
            evals=[(validation, "validation")],
            early_stopping_rounds=20,
            verbose_eval=False,
        )
        rounds = booster.best_iteration + 1
        scores = booster.predict(validation, iteration_range=(0, rounds))
        auc = float(metrics.roc_auc_score(validation_labels, scores))
        candidates.append((auc, selected_parameters, booster, rounds, scores))
    # The grid order breaks ROC-AUC ties in favor of shallower trees and lower rates.
    _, chosen, booster, rounds, validation_scores = max(candidates, key=lambda result: result[0])
    threshold = _threshold(metrics, validation_labels, validation_scores)

    test, test_labels = matrix("test")
    test_scores = booster.predict(test, iteration_range=(0, rounds))
    results = {
        "parameters": chosen,
        "rounds": rounds,
        "threshold": threshold,
        "validation": _metrics(metrics, validation_labels, validation_scores, threshold),
        "test": _metrics(metrics, test_labels, test_scores, threshold),
        "test_subgroups": _subgroups(metrics, dataset.splits["test"], test_scores, threshold),
    }
    booster.set_attr(continuum_schema=dataset.schema.fingerprint, continuum_mode=mode)
    return booster, results, float(validation_scores[0])


def _write_json(path: Path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n",
                    encoding="utf-8")


def train_models(
    dataset: TrainingDataset,
    artifacts: Path,
    *,
    manifest_sha256: str,
    evaluation_source: str,
    threads: int = 1,
    seed: int = 42,
) -> None:
    """Train both variants and publish the bundle after both models can be reloaded."""
    artifacts.mkdir(parents=True, exist_ok=True)
    metrics = {
        "manifest_sha256": manifest_sha256,
        "evaluation": evaluation_source,
        "splits": {},
        "models": {},
    }
    for split, pairs in dataset.splits.items():
        inventory = dataset.inventory_counts[split]
        rejected = inventory.total() - len(pairs)
        metrics["splits"][split] = {
            "manifest_class_counts": dict(inventory),
            "accepted_class_counts": dict(Counter(pair.label for pair in pairs)),
            "rejected_pairs": rejected,
            "rejection_rate": rejected / inventory.total(),
        }

    with TemporaryDirectory(prefix=".continuum-train-", dir=artifacts) as staging:
        output = Path(staging)
        contract = {
            "artifact_format": ARTIFACT_FORMAT,
            "schema": dataset.schema.to_dict(),
            "models": {},
        }
        thresholds = {}
        verification_scores = {}
        for mode in MODES:
            booster, results, verification_scores[mode] = _train_variant(dataset, mode, threads, seed)
            model_path = output / MODEL_FILES[mode]
            booster.save_model(model_path)
            contract["models"][mode] = {
                "sha256": _digest(model_path),
                "rounds": results["rounds"],
                "columns": list(model_feature_names(dataset.schema, mode)),
            }
            thresholds[mode] = results["threshold"]
            metrics["models"][mode] = results
        _write_json(output / "thresholds.json", thresholds)
        contract["thresholds_sha256"] = _digest(output / "thresholds.json")
        _write_json(output / "feature_schema.json", contract)
        _write_json(output / "metrics.json", metrics)
        with (output / "split_manifest.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("pair_id", "identity_id", "split", "official_fold", "label"))
            for pairs in dataset.splits.values():
                writer.writerows(
                    (pair.pair_id, pair.identity_id, pair.split, pair.official_fold, pair.label)
                    for pair in pairs
                )

        for mode in MODES:
            predictor = XGBoostPredictor.load(output, mode, dataset.schema)
            score = predictor.predict(dataset.splits["validation"][0].vector(mode))
            if not isclose(score, verification_scores[mode], rel_tol=1e-6, abs_tol=1e-7):
                raise ValueError(f"{mode} model score changed after serialization")

        for path in output.iterdir():
            if path.name != "feature_schema.json":
                path.replace(artifacts / path.name)
        # The contract is the completion marker, and binds both models and thresholds by digest.
        (output / "feature_schema.json").replace(artifacts / "feature_schema.json")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("data/manifest.csv"))
    parser.add_argument("--validation-report", type=Path, default=Path("reports/dataset_validation.json"))
    parser.add_argument("--features", type=Path, default=Path("data/processed/features.csv"))
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args(argv)
    if args.threads < 1:
        parser.error("--threads must be positive")
    try:
        dataset = load_dataset(args.manifest, args.validation_report, args.features)
        train_models(
            dataset,
            args.artifacts,
            manifest_sha256=dataset.manifest_sha256,
            evaluation_source="held-out SynPAIN synthetic expressions",
            threads=args.threads,
        )
    except (OSError, ValueError, RuntimeError, ImportError, KeyError, TypeError) as error:
        print(f"Continuum training failed: {error}", file=sys.stderr)
        return 1
    print(f"Saved both model variants and held-out metrics to {args.artifacts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
