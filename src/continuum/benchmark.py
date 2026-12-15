"""Measure local Face Landmarker extraction latency, process CPU and throughput."""

import argparse
from collections import Counter
from contextlib import contextmanager
import json
from math import ceil
from pathlib import Path
from statistics import median
import sys
from time import perf_counter, process_time

from .extractor import DEFAULT_ASSET, FaceExtractor


@contextmanager
def frame_source(kind, source):
    if kind == "blank":
        import numpy as np

        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        yield lambda: frame
        return

    import cv2

    if kind == "image":
        from .dataset import FILENAME

        path = source.resolve()
        if (path.is_relative_to(Path("data/raw").resolve()) or FILENAME.fullmatch(path.name)
                or FILENAME.fullmatch(source.name)):
            raise ValueError("Use gated manifest extraction for SynPAIN stills")
        frame = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("Cannot decode the local image")
        yield lambda: frame
        return

    capture = cv2.VideoCapture(source)
    try:
        if not capture.isOpened():
            raise RuntimeError(f"Could not open camera {source}")

        def read():
            success, frame = capture.read()
            if not success or frame is None:
                raise RuntimeError("Camera frame unavailable")
            return frame

        yield read
    finally:
        capture.release()


def measure(extractor, read, frames, warmup):
    """Exclude initialization and warmup. Throughput includes camera capture."""
    for _ in range(warmup):
        extractor.observe(read(), color="BGR")

    latency_ms = []
    quality = Counter()
    valid = 0
    cpu_start = process_time()
    start = perf_counter()
    for _ in range(frames):
        frame = read()
        before = perf_counter()
        observation = extractor.observe(frame, color="BGR")
        latency_ms.append((perf_counter() - before) * 1000)
        quality[observation.reason] += 1
        if observation.values is not None:
            valid += 1
    elapsed = perf_counter() - start
    cpu_elapsed = process_time() - cpu_start
    return {
        "width": frame.shape[1],
        "height": frame.shape[0],
        "frames": frames,
        "warmup_frames": warmup,
        "valid_frames": valid,
        "quality_counts": dict(quality),
        "wall_seconds": round(elapsed, 6),
        "frames_per_second": round(frames / elapsed, 2),
        "process_cpu_percent_one_core": round(100 * cpu_elapsed / elapsed, 2),
        "extract_median_ms": round(median(latency_ms), 3),
        "extract_p95_ms": round(sorted(latency_ms)[ceil(frames * 0.95) - 1], 3),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blank", action="store_true", help="Use a 640x480 black frame")
    parser.add_argument("--image", type=Path, help="Repeat a local non-SynPAIN image")
    parser.add_argument("--camera", type=int, help="Use a local camera index")
    parser.add_argument("--frames", type=int, default=100)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--asset", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--output", type=Path, default=Path("reports/benchmark.json"))
    args = parser.parse_args(argv)
    if args.frames < 1 or args.warmup < 0:
        parser.error("Use a positive frame count and nonnegative warmup")
    sources = {}
    if args.blank:
        sources["blank"] = None
    if args.image:
        sources["image"] = args.image
    if args.camera is not None:
        sources["camera"] = args.camera
    if not sources:
        parser.error("Select at least one of --blank, --image or --camera")

    try:
        from .dataset import write_json

        results = {}
        with FaceExtractor(args.asset) as extractor:
            for kind, source in sources.items():
                with frame_source(kind, source) as read:
                    results[kind] = measure(extractor, read, args.frames, args.warmup)
            report = {
                "mediapipe_version": extractor.mediapipe_version,
                "asset_sha256": extractor.asset_sha256,
                "schema_fingerprint": extractor.schema.fingerprint if extractor.schema else None,
                "coefficient_count": len(extractor.schema.names) if extractor.schema else None,
                "sources": results,
            }
        write_json(args.output, report)
        print(json.dumps(report, indent=2))
        if any("Face Landmarker failed" in result["quality_counts"] for result in results.values()):
            return 1
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"Benchmark unavailable: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
