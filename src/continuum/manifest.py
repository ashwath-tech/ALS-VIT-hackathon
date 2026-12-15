"""Read the dataset contract only after a successful M0 validation."""

from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path, PurePosixPath

from .dataset import COUNTS, REVISION, SPLITS

REQUIRED_COLUMNS = {
    "pair_id", "identity_id", "source_path", "source_sha256", "label", "expression",
    "revision", "official_fold", "split", "gender", "age_group", "ethnicity",
    "neutral_box", "expressive_box",
}
OFFICIAL_SPLITS = {"1": "train", "2": "train", "3": "train", "4": "validation", "5": "test"}


def load_validated_manifest(manifest_path, report_path):
    """Return authoritative pair rows with no split generation or repair."""
    try:
        report = json.loads(Path(report_path).read_text(encoding="utf-8"))
        if not isinstance(report, dict) or report.get("status") != "passed":
            raise ValueError("M0 has not passed")
        contents = Path(manifest_path).read_bytes()
        if (report.get("revision") != REVISION or
                report.get("manifest_sha256") != sha256(contents).hexdigest()):
            raise ValueError("Manifest does not match the passed M0 report")
    except (OSError, ValueError) as error:
        raise ValueError(f"M0 validation required: {error}") from error

    reader = csv.DictReader(StringIO(contents.decode("utf-8"), newline=""))
    columns = reader.fieldnames or []
    if len(columns) != len(set(columns)) or not REQUIRED_COLUMNS.issubset(columns):
        raise ValueError("M0 manifest columns are missing or duplicated")
    rows = list(reader)
    if len(rows) != sum(COUNTS.values()) or report.get("decoded_pairs") != len(rows):
        raise ValueError("M0 manifest must contain the complete validated still release")

    seen_pairs, seen_paths = set(), set()
    identity_splits = {}
    label_counts = {split: Counter() for split in SPLITS}
    for row in rows:
        if None in row or any(value is None for value in row.values()):
            raise ValueError("Malformed M0 manifest row")
        pair, identity, split = row["pair_id"], row["identity_id"], row["split"]
        path = PurePosixPath(row["source_path"])
        if (not pair or pair in seen_pairs or not identity or path in seen_paths or
                str(path.parent) not in COUNTS or split not in SPLITS or row["revision"] != REVISION):
            raise ValueError(f"Invalid or duplicate M0 manifest record: {pair!r}")
        if identity_splits.setdefault(identity, split) != split:
            raise ValueError(f"Identity leakage in manifest: {identity}")
        label = {"0": "NoPain", "1": "Pain"}.get(row["label"])
        if label is None or row["expression"] != label:
            raise ValueError(f"Conflicting manifest labels for {pair}")
        fold = row["official_fold"]
        if fold and OFFICIAL_SPLITS.get(fold) != split:
            raise ValueError(f"Official fold disagrees with manifest split for {pair}")
        seen_pairs.add(pair)
        seen_paths.add(path)
        label_counts[split][label] += 1
    if label_counts != report.get("split_counts") or any(
            counts.keys() != {"Pain", "NoPain"} for counts in label_counts.values()):
        raise ValueError("M0 manifest split counts do not match validation report")
    if len({bool(row["official_fold"]) for row in rows}) != 1:
        raise ValueError("Manifest mixes official and fallback splits")
    return rows
