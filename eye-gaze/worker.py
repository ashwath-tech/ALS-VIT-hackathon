"""EyeGestures 4 worker. No camera access in --smoke."""

import hashlib
from importlib.metadata import version
import json
import os
import sys
import time
from pathlib import Path
from queue import SimpleQueue
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from continuum.aac.protocol import classify
from continuum.extractor import decode_result
from continuum.aac.runtime import MODEL, MODEL_SHA256, WINDOWS


def visible(result):
    if (
        not result
        or len(result.face_landmarks) != 1
        or len(result.face_blendshapes) != 1
    ):
        return False
    points = result.face_landmarks[0]
    scores = {s.category_name: s.score for s in result.face_blendshapes[0]}
    return (
        len(points) == 478
        and all(0 <= p.x <= 1 and 0 <= p.y <= 1 for p in points)
        and all(
            0 <= scores.get("eyeBlink" + side, 1) < 0.35 for side in ("Left", "Right")
        )
    )


def tracker():
    if hashlib.sha256(MODEL.read_bytes()).hexdigest() != MODEL_SHA256:
        raise ValueError("Unverified Face Landmarker")
    os.environ["EYEGESTURES_FACE_LANDMARKER_MODEL"] = str(MODEL)
    import eyeGestures as eg
    from eyeGestures import face

    if eg.VERSION != "4.0.0" or not eg.RustEyeGesturesEngine:
        raise RuntimeError("Expected EyeGestures 4.0.0 native engine")
    if face._resolve_model_asset_path(None) != str(MODEL):
        raise RuntimeError("Local model override ignored")

    mp_version = version("mediapipe")

    class CheckedFinder(face.FaceFinder):
        collect = False
        vector = None

        def __init__(self):
            options = face.vision.FaceLandmarkerOptions(
                base_options=face.python.BaseOptions(model_asset_path=str(MODEL)),
                num_faces=2,
                output_face_blendshapes=True,
            )
            self.face_landmarker = face.vision.FaceLandmarker.create_from_options(
                options
            )

        def find(self, image):
            result = super().find(image)
            if self.collect and result:
                obs = decode_result(
                    result, image.shape[1], image.shape[0], MODEL_SHA256, mp_version
                )
                if obs.values is not None:
                    self.vector = (obs.schema.fingerprint, obs.values)
            if not visible(result):
                raise ValueError("tracking unavailable")
            return result

    # Replace the factory before construction. Never use its download fallback.
    eg.FaceFinder = CheckedFinder
    return eg.EyeGestures_v4()


def smoke(engine):
    from unittest.mock import patch

    import cv2
    import matplotlib
    import numpy as np

    detector = engine.finder.face_landmarker
    frame = np.full((480, 640, 3), (7, 11, 23), dtype=np.uint8)
    with patch.object(detector, "detect", wraps=detector.detect) as detect:
        assert classify(engine.step(frame, 1280, 720), (1280, 720))[0] == "lost"
        assert detect.call_args.args[0].numpy_view()[0, 0].tolist() == [23, 11, 7]
    portrait = cv2.imread(
        str(Path(matplotlib.get_data_path()) / "sample_data/grace_hopper.jpg")
    )
    result = engine.step(portrait, 1280, 720)
    print("Native fixture", result, "blank rejected, BGR verified")
    assert classify(result, (1280, 720))[0] == "calibrating"
    assert (
        classify(engine.step(np.hstack([portrait, portrait]), 1280, 720), (1280, 720))[
            0
        ]
        == "lost"
    )


class PacedCalibration:
    """Drain the camera while the user moves to each new target."""

    def __init__(self):
        self.target = None
        self.resume = 0

    def step(self, engine, frame, size, stamp):
        if self.target is not None and stamp < self.resume:
            return "calibrating", None, self.target
        state, point, target = classify(engine.step(frame, *size), size)
        if state == "calibrating":
            # The native engine learns on every call, including saccades.
            # Give a new target 850 ms to settle and cap training at 25 Hz.
            self.resume = stamp + (0.85 if target != self.target else 0.04)
            self.target = target
        elif state == "tracking":
            self.target = None
        return state, point, target


def capture(engine, open_camera, commands, pipe, session, size, monitor=None):
    """Pause at a frame boundary and acknowledge only after releasing the device."""
    pace = PacedCalibration()
    seq = 0
    warmup = 0
    while True:
        cap = open_camera()
        try:
            while commands.empty():
                ok, frame = cap.read()
                stamp = time.perf_counter()
                seq += 1
                if monitor:
                    engine.finder.collect = True
                    engine.finder.vector = None
                if not ok:
                    state, point, target = "lost", None, None
                    warmup = 20
                elif monitor == "--monitor-only":
                    try:
                        engine.finder.find(frame)
                    except ValueError:
                        pass  # No usable gaze. Facial scoring uses its own quality checks.
                    state, point, target = "lost", None, None
                else:
                    state, point, target = pace.step(engine, frame, size, stamp)
                # The native engine averages the last 20 predictions. Flush the
                # pre-pause history before accepting even a neutral observation.
                if warmup and state == "tracking":
                    warmup -= 1
                    state, point = "lost", None
                packet = {
                    "session": session,
                    "size": size,
                    "seq": seq,
                    "time": stamp,
                    "state": state,
                    "point": point,
                    "target": target,
                }
                if monitor:
                    packet["features"] = (
                        engine.finder.vector if state != "calibrating" else None
                    )
                print(json.dumps(packet, allow_nan=False), file=pipe, flush=True)
                del frame
                if not ok:
                    # Preserve the native engine when the device drops or is still reopening.
                    cap.release()
                    time.sleep(0.25)
                    cap = open_camera()
        finally:
            cap.release()
        if commands.get() != b"P":
            return
        print("PAUSED", file=pipe, flush=True)
        if commands.get() != b"R":
            return
        warmup = 20


def run(pipe):
    engine = tracker()
    try:
        if sys.argv[1:] == ["--smoke"]:
            return smoke(engine)
        import cv2

        session, w, h, camera, *options = sys.argv[1:]
        size = int(w), int(h)
        commands = SimpleQueue()

        def read_commands():
            while True:
                command = os.read(0, 1)
                commands.put(command)
                if not command:
                    return

        Thread(target=read_commands, daemon=True).start()
        capture(
            engine,
            lambda: cv2.VideoCapture(
                int(camera), cv2.CAP_DSHOW if WINDOWS else cv2.CAP_ANY
            ),
            commands,
            pipe,
            session,
            size,
            options[0] if options else None,
        )
    finally:
        engine.finder.face_landmarker.close()


if __name__ == "__main__":
    attempts = []

    def offline(event, args):
        if event != "socket.gethostname" and event.startswith(
            ("socket.", "urllib.", "http.client.")
        ):
            attempts.append(event)
            raise PermissionError("Offline worker")

    sys.addaudithook(offline)
    with os.fdopen(os.dup(1), "w", encoding="ascii") as output:
        os.dup2(2, 1)
        sys.stdout = sys.stderr
        try:
            run(output)
        finally:
            if attempts:
                raise RuntimeError("Blocked network events", attempts)
