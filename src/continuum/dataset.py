"""Acquire and validate the pinned SynPAIN still-image release."""

import argparse
import ast
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import file_digest, sha1, sha256
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory

from huggingface_hub import HfApi, hf_hub_download
from huggingface_hub.hf_api import RepoFile
from PIL import Image, ImageDraw

REPO = "TaatiTeam/SynPAIN"
REVISION = "e32588c3590c1d82678b802167ecdfcc0dd7974d"
README = "README.md"
ENCODING = "SynPain/SynPain.txt"
FOLDS = "SynPain/SynPain_folds.txt"
METADATA = (README, ENCODING, FOLDS)
COUNTS = {"SynPain/Images": 5315, "SynPain/Videos": 40}
LABEL_COUNTS = {"Pain": 2736, "NoPain": 2619}
FILENAME = re.compile(
    r"(1[01]{3}[0-4][0-9]{5})_(Pain|NoPain)_(Man|Woman)_(Young|Old)\.jpg",
    re.IGNORECASE,
)
ETHNICITIES = ("Black", "South Asian", "Middle Eastern", "Caucasian", "East Asian")
SPLITS = ("train", "validation", "test")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(value, output, indent=2, sort_keys=True)
            output.write("\n")
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def is_still(path):
    return str(path.parent) in COUNTS and path.suffix.lower() in {".jpg", ".jpeg", ".png"}


def pair_record(path):
    match = FILENAME.fullmatch(path.name)
    require(match, f"Unexpected still-image filename: {path}")
    identity, expression, gender, age = match.groups()
    label = int(identity[1])
    decoded = (
        "Pain" if label else "NoPain",
        "Woman" if identity[2] == "1" else "Man",
        "Old" if identity[3] == "1" else "Young",
    )
    require(tuple(value.lower() for value in (expression, gender, age))
            == tuple(value.lower() for value in decoded), f"Conflicting filename codes: {path}")
    return {
        "pair_id": identity,
        "identity_id": identity,
        "source_path": str(path),
        "label": label,
        "expression": decoded[0],
        "gender": decoded[1],
        "age_group": decoded[2],
        "ethnicity": ETHNICITIES[int(identity[4])],
        "revision": REVISION,
    }


def duplicate_video_stills(files):
    """Only collapse exact same-name LFS copies from the video source directory."""
    copies = {}
    for name, info in files.items():
        path = PurePosixPath(name)
        original = f"SynPain/Images/{path.name}"
        if str(path.parent) == "SynPain/Videos" and original in files:
            checksum = info.get("lfs_sha256")
            require(checksum and checksum == files[original].get("lfs_sha256"),
                    f"Conflicting video source still: {name}")
            copies[name] = original
    return copies


def verify_inventory(inventory):
    require(inventory["repo"] == REPO and inventory["revision"] == REVISION,
            "Inventory revision mismatch")
    files = inventory["files"]
    require(set(METADATA) <= files.keys(), "Required official metadata missing")
    paths = [PurePosixPath(name) for name in files if name not in METADATA]
    require(all(is_still(path) for path in paths), "Inventory contains files outside the still release")
    copies = duplicate_video_stills(files)
    paths = [p for p in paths if str(p) not in copies]
    require(len(paths) == sum(COUNTS.values()) and
            sum(str(p.parent) == "SynPain/Videos" for p in paths) + len(copies) <= 40,
            "Official still counts differ")
    rows = [pair_record(path) for path in sorted(paths)]
    require(len({row["identity_id"] for row in rows}) == len(rows), "Duplicate identity IDs")
    require(len({row["identity_id"][5:] for row in rows}) == len(rows),
            "Duplicate identity serials")
    require(Counter(row["expression"] for row in rows) == LABEL_COUNTS,
            "Label totals differ from the paper")
    require(len({stratum(row) for row in rows}) == 40, "Missing demographic/expression strata")
    return rows


def fetch_inventory(raw):
    print(f"Listing {REPO} at {REVISION}", flush=True)
    entries = HfApi().list_repo_tree(REPO, repo_type="dataset", token=False,
                                    revision=REVISION, recursive=True)
    files = {}
    for item in entries:
        if not isinstance(item, RepoFile):
            continue
        if item.path in METADATA or is_still(PurePosixPath(item.path)):
            require(item.path not in files, f"Duplicate repository path: {item.path}")
            files[item.path] = {
                "size": item.size,
                "blob_id": item.blob_id,
                "lfs_sha256": item.lfs.sha256 if item.lfs else None,
            }
    inventory = {"repo": REPO, "revision": REVISION, "files": files}
    verify_inventory(inventory)
    write_json(raw / "inventory.json", inventory)
    return inventory


def verify_file(path, info):
    data = path.read_bytes()
    require(len(data) == info["size"], "Byte count differs from repository inventory")
    if info["lfs_sha256"]:
        checksum = sha256(data).hexdigest()
        require(checksum == info["lfs_sha256"], "LFS SHA-256 mismatch")
    else:
        blob = sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False)
        require(blob.hexdigest() == info["blob_id"], "Git blob checksum mismatch")
        checksum = sha256(data).hexdigest()
    return checksum


def local_file_info(source, name):
    """Recover the pinned Git blob or LFS digest from a Hub local_dir download."""
    record = source / ".cache/huggingface/download" / f"{name}.metadata"
    require(record.is_file(), f"Missing Hugging Face metadata for {name}. Supply a pinned inventory.json")
    fields = record.read_text(encoding="utf-8").splitlines()
    require(len(fields) >= 2 and fields[0] == REVISION, f"Wrong or missing revision for {name}")
    etag = fields[1]
    require(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", etag), f"Invalid checksum for {name}")
    return {
        "size": (source / name).stat().st_size,
        "blob_id": etag if len(etag) == 40 else None,
        "lfs_sha256": etag if len(etag) == 64 else None,
    }


def stage_local_file(source, target, info):
    if target.is_file():
        try:
            verify_file(target, info)
            return "reused"
        except ValueError:
            pass
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as folder:
        staged = Path(folder) / target.name
        try:
            staged.hardlink_to(source.resolve(strict=True))
            method = "linked"
        except OSError:
            shutil.copyfile(source, staged)
            method = "copied"
        verify_file(staged, info)
        staged.replace(target)
    return method


def import_local(source, raw):
    """Stage a complete or partial Hub checkout offline. M0 validation still runs separately."""
    require(source.is_dir(), f"Local snapshot directory missing: {source}")
    inventory_path = raw / "inventory.json"
    partial_path = raw / "imported.json"
    trusted = {}
    for path in (inventory_path, source / "inventory.json"):
        if path.is_file():
            inventory = json.loads(path.read_text(encoding="utf-8"))
            verify_inventory(inventory)
            trusted = inventory["files"]
            break

    names = {name for name in METADATA if (source / name).is_file()}
    for folder in COUNTS:
        for path in (source / folder).glob("*"):
            relative = path.relative_to(source)
            if path.is_file() and is_still(relative):
                pair_record(relative)
                names.add(relative.as_posix())
    require(names, f"No SynPAIN stills or metadata found in {source}")
    if trusted:
        require(names <= trusted.keys(), "Local files outside the pinned inventory")
    prior = {}
    if partial_path.is_file():
        partial = json.loads(partial_path.read_text(encoding="utf-8"))
        require(partial["repo"] == REPO and partial["revision"] == REVISION,
                "Partial import revision mismatch")
        prior = partial["files"]

    verified = {}
    methods = Counter()
    for name in sorted(names | (trusted or prior).keys()):
        require(name in METADATA or is_still(PurePosixPath(name)), f"Unexpected path: {name}")
        target = raw / name
        if name not in names and not target.is_file():
            continue
        info = trusted.get(name) or prior.get(name) or local_file_info(source, name)
        try:
            methods[stage_local_file(source / name, target, info)] += 1
        except (ValueError, OSError) as error:
            raise ValueError(f"Import failed for {name}: {error}") from error
        verified[name] = info

    inventory = {"repo": REPO, "revision": REVISION, "files": verified}
    copies = duplicate_video_stills(verified)
    pairs = len(verified.keys() - set(METADATA)) - len(copies)
    missing = sorted(set(METADATA) - verified.keys())
    print(f"Verified {pairs}/{sum(COUNTS.values())} still pairs, "
          f"{len(METADATA) - len(missing)}/{len(METADATA)} metadata files. "
          f"Linked {methods['linked']}, copied {methods['copied']}, reused {methods['reused']}.")
    if pairs < sum(COUNTS.values()) or missing:
        write_json(partial_path, inventory)
        print("Partial import. Rerun --import-local as files arrive.")
        if missing:
            print("Missing metadata:", ", ".join(missing))
        return
    verify_inventory(inventory)
    write_json(inventory_path, inventory)
    partial_path.unlink(missing_ok=True)
    print("Complete local inventory. Run --validate to check image integrity and folds.")


def download(raw, inventory, names, workers):
    def fetch(name):
        path = raw / name
        info = inventory["files"][name]
        try:
            verify_file(path, info)
            return
        except (OSError, ValueError):
            pass
        # A corrupt cached file of the correct size can otherwise be accepted by the Hub.
        hf_hub_download(REPO, name, repo_type="dataset", revision=REVISION, token=False,
                        local_dir=raw, force_download=path.exists())
        verify_file(path, info)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for index, name in enumerate(pool.map(fetch, names), 1):
            if index % 250 == 0 or index == len(names):
                print(f"Verified {index}/{len(names)} downloads", flush=True)


def stratum(row):
    return row["expression"], row["gender"], row["age_group"], row["ethnicity"]


def official_folds(path, identities):
    lines = [line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines()
             if line.strip()]
    require(len(lines) == 10, "Expected five fold headers and five ID lists")
    assigned = {}
    for fold in range(1, 6):
        header, content = lines[2 * (fold - 1):2 * fold]
        require(header == f"fold{fold}", f"Invalid fold heading: {header}")
        members = ast.literal_eval(content)
        require(isinstance(members, list) and members, f"Invalid member list in {header}")
        for identity in members:
            require(isinstance(identity, str) and identity in identities,
                    f"Unknown identity in {header}: {identity!r}")
            require(identity not in assigned, f"Repeated identity in official folds: {identity}")
            assigned[identity] = fold
    require(assigned.keys() == identities, "Official folds do not cover the release")
    return assigned


def assign_splits(rows, folds_path):
    try:
        folds = official_folds(folds_path, {row["identity_id"] for row in rows})
        require(all({stratum(row) for row in rows if folds[row["identity_id"]] == fold}
                    == {stratum(row) for row in rows} for fold in range(1, 6)),
                "Official folds do not cover all strata in each partition")
    except (ValueError, SyntaxError) as error:
        by_stratum = defaultdict(list)
        for row in rows:
            by_stratum[stratum(row)].append(row)
        for group in by_stratum.values():
            group.sort(key=lambda row: sha256(f"synpain-m0:{row['identity_id']}".encode()).digest())
            held_out = max(1, round(len(group) * .15))
            require(len(group) > 2 * held_out, "Too few identities for grouped split")
            for index, row in enumerate(group):
                row["official_fold"] = None
                row["split"] = ("test" if index < held_out else
                                "validation" if index < 2 * held_out else "train")
        return {"strategy": "deterministic identity split by demographic and expression",
                "official_folds_issue": str(error)}

    for row in rows:
        row["official_fold"] = folds[row["identity_id"]]
        row["split"] = {4: "validation", 5: "test"}.get(row["official_fold"], "train")
    return {"strategy": "official folds 1–3 train, 4 validation, 5 test"}


def inspect_pair(path, row):
    with Image.open(path) as image:
        require(image.format in {"PNG", "JPEG"}, "Expected PNG or JPEG content")
        row["image_format"] = image.format
        image.verify()
    with Image.open(path) as image:
        require(image.getexif().get(274, 1) == 1, "Unexpected EXIF orientation")
        image.load()
        width, height = image.size
        require(width > height and width >= 4, f"Unexpected composite dimensions: {image.size}")
        # For odd widths, leave the single center column outside both equal-sized crops.
        neutral = (0, 0, width // 2, height)
        expressive = ((width + 1) // 2, 0, width, height)
        row.update(width=width, height=height, neutral_box=neutral, expressive_box=expressive)
        for role, box in (("neutral", neutral), ("expressive", expressive)):
            crop = image.crop(box).convert("RGB")
            require(any(low != high for low, high in crop.getextrema()), f"Blank {role} crop")
            header = f"RGB {crop.width} {crop.height}\0".encode()
            row[f"{role}_pixel_sha256"] = sha256(header + crop.tobytes()).hexdigest()
        require(row["neutral_pixel_sha256"] != row["expressive_pixel_sha256"],
                "Identical neutral and expressive crops")


def contact_sheet(raw, rows, path):
    samples = {}
    for row in rows:
        samples.setdefault(stratum(row), row)
    samples = [samples[key] for key in sorted(samples)]
    columns, cell_w, cell_h = 4, 286, 158
    sheet = Image.new("RGB", (columns * cell_w, 32 + ((len(samples) + columns - 1) // columns)
                              * cell_h), "#f4f4f4")
    draw = ImageDraw.Draw(sheet)
    draw.text((10, 8), "SynPAIN synthetic pairs | left: neutral | right: expressive", fill="black")
    for index, row in enumerate(samples):
        x, y = (index % columns) * cell_w + 7, (index // columns) * cell_h + 32
        with Image.open(raw / row["source_path"]) as image:
            for offset, role in enumerate(("neutral", "expressive")):
                crop = image.crop(row[f"{role}_box"]).convert("RGB")
                crop.thumbnail((133, 110), Image.Resampling.LANCZOS)
                sheet.paste(crop, (x + offset * 136 + (133 - crop.width) // 2, y))
        draw.text((x, y + 112), f"{row['ethnicity']} | {row['gender']} | {row['age_group']}",
                  fill="black")
        draw.text((x, y + 130), f"{row['pair_id']} | {row['expression']} | {row['split']}",
                  fill="black")
    sheet.save(path)


def write_manifest(path, rows):
    with NamedTemporaryFile(mode="w", newline="", encoding="utf-8", dir=path.parent,
                            delete=False) as output:
        temporary = Path(output.name)
        try:
            writer = csv.DictWriter(output, fieldnames=list(rows[0]))
            writer.writeheader()
            for row in rows:
                writer.writerow({**row, "neutral_box": json.dumps(row["neutral_box"]),
                                 "expressive_box": json.dumps(row["expressive_box"])})
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def validate(raw, inventory, manifest, report, sheet, reviewed_digest):
    rows = verify_inventory(inventory)
    info = {"status": "failed", "revision": REVISION, "inventory_pairs": len(rows), "errors": []}
    errors = info["errors"]
    try:
        info["metadata_sha256"] = {
            path: verify_file(raw / path, inventory["files"][path]) for path in METADATA
        }
        copies = duplicate_video_stills(inventory["files"])
        info["duplicate_video_stills"] = copies
        for name in copies:
            if (raw / name).exists():
                verify_file(raw / name, inventory["files"][name])
        expected_paths = {row["source_path"] for row in rows} | copies.keys()
        local_paths = {
            path.relative_to(raw).as_posix()
            for folder in COUNTS for path in (raw / folder).glob("*")
            if path.is_file() and is_still(PurePosixPath(path.relative_to(raw).as_posix()))
        }
        info["unexpected_local_stills"] = sorted(local_paths - expected_paths)
        require(not info["unexpected_local_stills"], "Local stills absent from the pinned inventory")
        info.update(assign_splits(rows, raw / FOLDS))
        info["split_counts"] = {
            split: dict(Counter(row["expression"] for row in rows if row["split"] == split))
            for split in SPLITS
        }
        info["official_fold_counts"] = {
            str(fold): dict(Counter(row["expression"] for row in rows
                                   if row["official_fold"] == fold)) for fold in range(1, 6)
        }
        info["stratum_counts"] = dict(Counter(" | ".join(stratum(row)) for row in rows))
        info["split_stratum_counts"] = {
            split: dict(Counter(" | ".join(stratum(row)) for row in rows if row["split"] == split))
            for split in SPLITS
        }
        identities_by_split = {
            split: {row["identity_id"] for row in rows if row["split"] == split} for split in SPLITS
        }
        info["identity_counts_by_split"] = {
            split: len(identities) for split, identities in identities_by_split.items()
        }
        info["identities_across_splits"] = sorted(
            identity for identity, count in Counter(
                identity for identities in identities_by_split.values() for identity in identities
            ).items() if count > 1
        )
        require(not info["identities_across_splits"], "Identity split leakage")
        require(all(set(counts) == LABEL_COUNTS.keys() for counts in info["split_counts"].values()),
                "A split lacks one of the two classes")
        blobs, crop_owners = defaultdict(list), defaultdict(list)
        decoded = 0
        for row in rows:
            source = row["source_path"]
            try:
                row["source_sha256"] = verify_file(raw / source, inventory["files"][source])
                inspect_pair(raw / source, row)
                decoded += 1
                blobs[row["source_sha256"]].append(source)
                for role in ("neutral", "expressive"):
                    crop_owners[row[f"{role}_pixel_sha256"]].append((row["pair_id"], role, row["split"]))
            except (OSError, ValueError, Image.DecompressionBombError) as error:
                errors.append({"path": source, "reason": str(error)})
        info["decoded_pairs"] = decoded
        info["image_formats"] = dict(Counter(row["image_format"] for row in rows if "image_format" in row))
        info["decoded_portraits"] = decoded * 2
        info["dimensions"] = dict(Counter(f"{row['width']}x{row['height']}"
                                          for row in rows if "width" in row))
        info["duplicate_files"] = [paths for paths in blobs.values() if len(paths) > 1]
        info["duplicate_portraits"] = [owners for owners in crop_owners.values() if len(owners) > 1]
        info["exact_portrait_duplicates_across_splits"] = sum(
            len({split for _, _, split in owners}) > 1 for owners in info["duplicate_portraits"]
        )
        require(not errors, f"{len(errors)} missing or invalid pairs")
        require(not info["duplicate_files"] and not info["duplicate_portraits"],
                "Exact file or portrait duplicates require investigation")
        sheet.parent.mkdir(parents=True, exist_ok=True)
        contact_sheet(raw, rows, sheet)
        info["contact_sheet_sha256"] = digest(sheet)
        info["status"] = "awaiting_visual_review"
        if reviewed_digest:
            require(reviewed_digest == info["contact_sheet_sha256"], "Contact sheet digest mismatch")
            write_manifest(manifest, rows)
            info["manifest_sha256"] = digest(manifest)
            info["status"] = "passed"
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        errors.append({"reason": str(error)})
        info["status"] = "failed"
    finally:
        write_json(report, info)
    print(f"{info['status']}: see {report}")
    return info["status"] == "passed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--inspect", action="store_true", help="List release files and fetch metadata")
    action.add_argument("--download", action="store_true", help="Fetch all metadata and still pairs")
    action.add_argument("--import-local", type=Path, help="Reuse a local Hub snapshot offline")
    action.add_argument("--validate", action="store_true", help="Check local files and build report")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--reports-dir", type=Path, default=Path("reports"))
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--reviewed-sheet-sha256", help="Contact-sheet digest after visual review")
    args = parser.parse_args()
    if args.workers < 1 or (args.reviewed_sheet_sha256 and not args.validate):
        parser.error("Use positive worker counts and provide a reviewed digest only with --validate")
    raw = args.data_dir / "raw" / "synpain" / REVISION
    inventory_path = raw / "inventory.json"
    manifest = args.data_dir / "manifest.csv"
    report = args.reports_dir / "dataset_validation.json"
    sheet = args.reports_dir / "synpain_contact_sheet.png"

    try:
        if args.import_local is not None:
            import_local(args.import_local, raw)
            return 0
        if args.validate:
            manifest.unlink(missing_ok=True)
            sheet.unlink(missing_ok=True)
            try:
                inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
                return 0 if validate(raw, inventory, manifest, report, sheet,
                                     args.reviewed_sheet_sha256) else 1
            except (OSError, ValueError, KeyError) as error:
                write_json(report, {"status": "failed", "revision": REVISION,
                                    "errors": [{"reason": str(error)}]})
                raise
        inventory = (json.loads(inventory_path.read_text(encoding="utf-8"))
                     if args.download and inventory_path.exists() else fetch_inventory(raw))
        rows = verify_inventory(inventory)
        download(raw, inventory, METADATA, args.workers)
        print(f"Inventory: {len(rows)} pairs, {2 * len(rows)} portraits, {len(METADATA)} metadata files")
        if args.download:
            download(raw, inventory, [row["source_path"] for row in rows], args.workers)
        return 0
    except Exception as error:
        print(f"SynPAIN M0 failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
