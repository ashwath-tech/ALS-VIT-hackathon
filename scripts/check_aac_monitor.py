"""Local integration probe. No camera, network, synthetic predictions or notifications."""

import csv
import importlib.util
import json
from pathlib import Path
from queue import SimpleQueue
import subprocess
import sys
from time import perf_counter, sleep

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from continuum.aac.monitor import Monitor
from continuum.aac.runtime import interpreter


def portrait():
    import cv2
    import matplotlib

    spec = importlib.util.spec_from_file_location("worker", ROOT / "eye-gaze/worker.py")
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    engine = worker.tracker()
    image = cv2.imread(
        str(Path(matplotlib.get_data_path()) / "sample_data/grace_hopper.jpg")
    )
    commands = SimpleQueue()

    class Camera:
        def read(self):
            commands.put(b"")
            return True, image

        def release(self):
            pass

    try:
        worker.capture(
            engine, Camera, commands, sys.stdout, "probe", (1280, 720), "--monitor-only"
        )
        engine.finder.vector = None
        assert (
            worker.classify(engine.step(image, 1280, 720), (1280, 720))[0]
            == "calibrating"
        )
        assert engine.finder.vector is not None
    finally:
        engine.finder.face_landmarker.close()


def check(mode, vector):
    monitor = Monitor(mode)
    deadline = perf_counter() + 15
    try:
        while not monitor.policy:
            monitor.poll(perf_counter())
            assert (
                not monitor.failed and perf_counter() < deadline
            ), "Model startup failed"
            sleep(0.01)
        assert vector[0] == monitor.fingerprint
        stamp = perf_counter()
        monitor.feed(stamp, vector)
        while monitor.last < stamp:
            monitor.poll(perf_counter())
            assert not monitor.failed and perf_counter() < deadline
            sleep(0.01)
        assert monitor.status == "no observed cue", monitor.status
        print(mode, "valid model observation from shared detector")
    finally:
        monitor.close()


def check_prompt():
    """Replay held-out coefficients through the real booster and local AAC UI logic."""
    from unittest.mock import MagicMock, patch

    from continuum.aac.__main__ import Board

    manifest = ROOT / "data/manifest.csv"
    features = ROOT / "data/processed/features.csv"
    if not (manifest.is_file() and features.is_file()):
        print("Cue replay skipped: held-out feature cache unavailable")
        return
    with manifest.open(newline="", encoding="utf8") as stream:
        ids = {
            row["pair_id"] for row in csv.DictReader(stream)
            if row["split"] == "test" and row["label"] == "1"
        }
    monitor = Monitor("generic")
    with patch("continuum.aac.__main__.tk.Canvas"), patch.object(Board, "prepare"):
        board = Board(MagicMock(), monitor=monitor)
    try:
        deadline = perf_counter() + 15

        def wait_for(predicate):
            while not predicate():
                board.poll_alerts(perf_counter())
                assert not monitor.failed and perf_counter() < deadline
                sleep(0.01)

        wait_for(lambda: monitor.policy is not None)
        with features.open(newline="", encoding="utf8") as stream:
            for row in csv.DictReader(stream):
                if row["pair_id"] not in ids:
                    continue
                vector = (monitor.fingerprint, json.loads(row["expressive"]))
                at = perf_counter()
                monitor.feed(at, vector)
                wait_for(lambda: monitor.last >= at)
                if monitor.score is not None and monitor.score >= monitor.policy.config.threshold:
                    break
            else:
                raise AssertionError("No above-threshold held-out fixture")
        monitor.reset()
        while board.journal.prompt is None:
            assert perf_counter() < deadline, "Sustained replay did not open prompt"
            at = perf_counter()
            monitor.feed(at, vector)
            wait_for(lambda: monitor.last >= at)
            sleep(0.05)
        board.c.ready = True
        board.commit(board.c.token, 1)
        assert board.journal.prompt is None
        assert board.journal.db.execute("SELECT kind,status FROM outbox").fetchall() == [
            ("DISTRESS_CONFIRMED", "local")
        ]
        print("Held-out replay: real XGBoost cue opened AAC prompt; Yes queued one local alert")
    finally:
        board.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["--portrait"]:
        portrait()
    else:
        packet = json.loads(
            subprocess.check_output([interpreter("gaze"), "-I", __file__, "--portrait"])
        )
        vector = packet["features"]
        assert len(vector[1]) == 51
        check("generic", vector)
        if (ROOT / "data/profiles/default.json").exists():
            check("personalised", vector)
        check_prompt()
