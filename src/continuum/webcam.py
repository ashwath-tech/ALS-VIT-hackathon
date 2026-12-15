"""Local webcam demo for facial observations, baseline capture and cue events."""

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time

from .baseline import BaselineProfile, CalibrationConfig, CalibrationSession
from .extractor import FaceExtractor
from .features import Observation, transform, validate_vector
from .policy import CueConfig, CuePolicy, CueState, INSUFFICIENT, POSSIBLE_CUE
from .predictors import MODES, MockPredictor, Predictor, XGBoostPredictor
from .replay import record, start_trace

WINDOW = "Continuum"
PANEL_NAMES = (
    "browDownLeft", "browDownRight", "eyeSquintLeft", "eyeSquintRight",
    "eyeBlinkLeft", "eyeBlinkRight", "noseSneerLeft", "noseSneerRight",
    "jawOpen", "mouthPressLeft", "mouthPressRight",
)


def feature_panel(cv2, np, frame, observation, profile):
    """Append fixed-position coefficient bars and signed changes from calibration."""
    height = max(frame.shape[0], 430)
    width = frame.shape[1]
    canvas = np.full((height, width + 372, 3), (33, 29, 27), dtype=np.uint8)
    canvas[:frame.shape[0], :width] = frame

    def label(text, x, y, color=(235, 233, 225)):
        cv2.putText(canvas, text, (width + x, y), cv2.FONT_HERSHEY_SIMPLEX,
                    0.44, color, 1, cv2.LINE_AA)

    label("Blendshapes", 14, 28)
    label("Value", 252, 28)
    label("Change", 306, 28)
    if observation is None or observation.values is None or observation.schema is None:
        label("Waiting for a well-framed face", 14, 67)
        return canvas
    schema = observation.schema
    baseline = None
    if profile is not None and profile.schema_fingerprint == schema.fingerprint:
        baseline = profile.compatible_values(schema)
    vector = transform(observation.values, baseline)
    for row, name in enumerate(PANEL_NAMES):
        y = 62 + row * 32
        label(name, 14, y)
        if name not in schema.names:
            continue
        index = schema.names.index(name)
        value = vector[index]
        left = width + 158
        cv2.rectangle(canvas, (left, y - 9), (left + 84, y), (66, 60, 55), -1)
        if value > 0:
            cv2.rectangle(canvas, (left, y - 9), (left + round(84 * value), y),
                          (161, 213, 95), -1)
        label(f"{value:.2f}", 252, y)
        if baseline is not None:
            label(f"{vector[len(schema.names) + index]:+.2f}", 306, y)
    label("Change from neutral" if baseline is not None else "Press c to measure change from neutral",
          14, 416, (193, 184, 171))
    return canvas


def score_observation(
    observation: Observation,
    predictor: Predictor | None,
    mode: str,
    baseline: BaselineProfile | None,
    model_error: str = "model unavailable",
) -> tuple[float | None, str]:
    """Score a valid observation with the same transformation used during training."""
    if mode not in MODES:
        raise ValueError(f"Unknown prediction mode: {mode}")
    if observation.values is None or observation.schema is None:
        return None, observation.reason
    if predictor is None:
        return None, model_error
    if (predictor_schema := getattr(predictor, "schema", None)) is not None:
        if predictor_schema.fingerprint != observation.schema.fingerprint:
            return None, "model and extractor schemas differ"
    try:
        expression = validate_vector(observation.values, len(observation.schema.names))
        neutral = None
        if mode == "personalised":
            if baseline is None:
                return None, "personalised baseline required"
            neutral = baseline.compatible_values(observation.schema)
        return predictor.predict(transform(expression, neutral)), ""
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        return None, f"score unavailable ({type(error).__name__})"


def load_predictor(args, mode, schema=None):
    if args.test_mock:
        return MockPredictor(score=0.9), ""
    try:
        return XGBoostPredictor.load(args.models_dir, mode, schema), ""
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        print(f"{mode} model unavailable: {error}", file=sys.stderr)
        return None, "model unavailable or incompatible"


def log_event(path, event, mode, mock, schema=None, score=None, reason=""):
    row = {
        "event": event,
        "time_utc": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "mock": mock,
        "schema": schema.fingerprint if schema else None,
        "score": score,
        "reason": reason,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, allow_nan=False) + "\n")


def draw_overlay(cv2, frame, observation, state, mode, profile, calibration,
                 reason, notice, fps, test_mock):
    height, width = frame.shape[:2]
    if observation is not None and observation.values is not None:
        for x, y, _ in observation.landmarks:
            cv2.circle(frame, (int(x * width), int(y * height)), 1, (80, 215, 130), -1)

    cv2.rectangle(frame, (0, 0), (width, min(173, height)), (27, 29, 33), -1)
    score = "n/a" if state.score is None else f"{state.score:.3f}"
    baseline_state = "ready" if profile is not None else "needed"
    if calibration is not None:
        baseline_state = f"capturing ({calibration.valid_frames} valid frames)"
    mock_label = " | MOCK TEST MODE" if test_mock else ""
    rows = [
        f"Continuum | {mode} | {fps:.1f} FPS{mock_label}",
        f"{state.status} | score {score} | baseline {baseline_state}",
        reason or "Tracked face",
    ]
    if observation is not None and observation.values is not None and observation.schema is not None:
        current = sorted(
            zip(observation.schema.names, observation.values, strict=True), key=lambda item: -item[1]
        )
        rows.append("   ".join(f"{name} {value:.2f}" for name, value in current[:3]))
    else:
        rows.append("Facial coefficients unavailable")
    rows.extend((notice, "c calibrate  r reset  g/p mode  f features  h help  q quit"))
    for index, line in enumerate(rows):
        if line:
            cv2.putText(frame, line, (12, 24 + 27 * index), cv2.FONT_HERSHEY_SIMPLEX,
                        0.49, (220, 220, 230), 1, cv2.LINE_AA)
    if test_mock:
        cv2.putText(frame, "MOCK TEST MODE", (12, max(25, height - 16)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.65, (0, 214, 255), 2, cv2.LINE_AA)


def draw_cue_banner(cv2, frame, state, last_cue, now, mock):
    active = state.status == POSSIBLE_CUE
    if last_cue is None or (not active and now - last_cue >= 6):
        return
    height, width = frame.shape[:2]
    bottom = height - (45 if mock else 10)
    text = "POSSIBLE DISTRESS CUE" if active else "RECENT CUE RECORDED"
    if mock:
        text = "MOCK | " + text
    color = (30, 75, 190) if active else (66, 65, 70)
    cv2.rectangle(frame, (0, bottom - 56), (width, bottom), color, -1)
    scale = min(1.05, width / (len(text) * 23))
    cv2.putText(frame, text, (12, bottom - 17), cv2.FONT_HERSHEY_SIMPLEX,
                scale, (255, 255, 255), 2, cv2.LINE_AA)


def cue_config(args, predictor):
    threshold = args.threshold
    if threshold is None:
        threshold = getattr(predictor, "threshold", 0.65)
    recovery = args.recovery_threshold
    if recovery is None:
        recovery = max(0.0, threshold - 0.10)
    return CueConfig(
        threshold=threshold,
        recovery_threshold=recovery,
        smoothing_seconds=args.smoothing_seconds,
        dwell_seconds=args.dwell_seconds,
        recovery_seconds=args.recovery_seconds,
        cooldown_seconds=args.cooldown_seconds,
        max_frame_gap_seconds=args.max_frame_gap_seconds,
        unavailable_seconds=args.unavailable_seconds,
    )


def run_webcam(args, cv2, np, extractor, calibration_config):
    mode = args.mode
    predictor, model_error = load_predictor(args, mode)
    policy = CuePolicy(cue_config(args, predictor))
    profile, calibration, known_schema = None, None, None
    attempt = 0
    max_attempts = 3
    notice = "Press c when ready to hold a comfortable neutral expression"
    capture = cv2.VideoCapture(args.camera)
    last_at = None
    last_cue = None
    cue_count = 0
    frame_size = (480, 640, 3)
    show_features = getattr(args, "show_features", False)
    trace = None
    try:
        if not capture.isOpened():
            raise RuntimeError(f"could not open camera {args.camera}")
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        if getattr(args, "trace", None):
            trace = start_trace(args.trace, policy.config, mode, args.test_mock)
        while True:
            available, frame = capture.read()
            now = time.monotonic()
            fps = 1 / (now - last_at) if last_at is not None and now > last_at else 0.0
            last_at = now
            observation = None
            if available and frame is not None:
                frame_size = frame.shape
                observation = extractor.observe(frame, color="BGR")
            else:
                frame = np.zeros(frame_size, dtype=np.uint8)

            schema = observation.schema if observation is not None else None
            if known_schema is None and schema is not None:
                known_schema = schema
                if args.profile.is_file():
                    try:
                        profile = BaselineProfile.load(args.profile, known_schema)
                        notice = "Loaded local baseline"
                    except (OSError, ValueError) as error:
                        notice = f"Baseline unavailable: {error}"

            if calibration is not None:
                state = CueState(INSUFFICIENT, None)
                values = observation.values if observation is not None else None
                if observation is None:
                    reason = "camera frame unavailable"
                else:
                    reason = observation.reason if values is None else "Hold a relaxed expression"
                remaining = max(0, calibration_config.duration_seconds - (now - calibration.started_at))
                reason = f"Attempt {attempt}/{max_attempts} - {remaining:.1f}s left - {reason}"
                result = calibration.observe(now, values, schema)
                if result is not None:
                    calibration = None
                    notice = result.reason
                    if result.profile is not None:
                        try:
                            result.profile.save(args.profile)
                        except (OSError, ValueError) as error:
                            notice = f"Baseline could not be saved: {error}"
                        else:
                            profile = result.profile
                    else:
                        print(f"Calibration attempt {attempt} rejected: {notice}", flush=True)
                        if attempt < max_attempts:
                            attempt += 1
                            calibration = CalibrationSession(calibration_config, now)
                            notice = f"Retrying - {notice}"
                        else:
                            notice = f"Press c to retry - {notice}"
            else:
                if observation is None:
                    score, reason = None, "camera frame unavailable"
                else:
                    score, reason = score_observation(observation, predictor, mode, profile, model_error)
                state = policy.observe(now, score)
                if trace:
                    record(trace, kind="sample", at=now, score=score, expected=state.event)
                if state.event:
                    log_event(args.event_log, state.event, mode, args.test_mock, schema, state.score, reason)
                    if state.event == "POSSIBLE_DISTRESS":
                        last_cue = now
                        cue_count += 1
                        notice = f"Cue #{cue_count} recorded locally (score {state.score:.3f})"
                        print(f"{'MOCK ' if args.test_mock else ''}{notice}", flush=True)
                if state.score is not None:
                    reason = f"{policy.progress(now)} | cues this session {cue_count}"

            draw_overlay(cv2, frame, observation, state, mode, profile, calibration,
                         reason, notice, fps, args.test_mock)
            draw_cue_banner(cv2, frame, state, last_cue, now, args.test_mock)
            if show_features:
                frame = feature_panel(cv2, np, frame, observation, profile)
            cv2.imshow(WINDOW, frame)
            key = cv2.waitKey(1 if available else 40) & 0xFF
            if key in (ord("q"), 27):
                return
            try:
                if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                    return
            except cv2.error:
                return
            if key == ord("f"):
                show_features = not show_features
            if key == ord("h"):
                log_event(args.event_log, "PATIENT_HELP_REQUEST", mode, args.test_mock, schema,
                          reason="explicit demo help key")
                notice = "Demo help request recorded locally"
                if trace:
                    record(trace, kind="help", at=now)
            pause = False
            if key == ord("c"):
                attempt = 1
                calibration = CalibrationSession(calibration_config, time.monotonic())
                pause = True
                notice = "Hold a comfortable neutral expression until capture finishes"
            if key == ord("r"):
                try:
                    args.profile.unlink(missing_ok=True)
                except OSError as error:
                    notice = f"Baseline could not be reset: {error}"
                else:
                    profile, calibration = None, None
                    pause = True
                    notice = "Baseline cleared"
            if key in (ord("g"), ord("p")):
                requested = "generic" if key == ord("g") else "personalised"
                if requested != mode:
                    candidate, error = load_predictor(args, requested, known_schema)
                    try:
                        config = cue_config(args, candidate)
                    except ValueError as config_error:
                        notice = str(config_error)
                    else:
                        mode, predictor, model_error = requested, candidate, error
                        policy.config = config
                        pause = True
                        notice = f"Switched to {mode}" if not error else error
            if pause:
                policy.pause()
                if trace:
                    record(trace, kind="pause", mode=mode, config=asdict(policy.config))
    finally:
        if trace:
            trace.close()
        capture.release()
        cv2.destroyAllWindows()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", type=Path, required=True, help="Local Face Landmarker .task file")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--show-features", action="store_true", help="Show live coefficient bars")
    parser.add_argument("--trace", type=Path, help="Write raw scores and timing to a new local JSONL file")
    parser.add_argument("--models-dir", type=Path, default=Path("artifacts"))
    parser.add_argument("--mode", choices=MODES, default="personalised")
    parser.add_argument("--profile", type=Path, help="Local profile (test defaults are under data/testing)")
    parser.add_argument("--event-log", type=Path, help="Local JSONL events (test defaults are under data/testing)")
    parser.add_argument("--test-mock", action="store_true", help="Use labeled simulated scores for integration tests")
    parser.add_argument("--threshold", type=float, help="Override the model's validation-selected threshold")
    parser.add_argument("--recovery-threshold", type=float)
    parser.add_argument("--smoothing-seconds", type=float, default=0.5)
    parser.add_argument("--dwell-seconds", type=float, default=CueConfig.dwell_seconds,
                        help="Seconds the smoothed score must stay above threshold (default %(default)s)")
    parser.add_argument("--recovery-seconds", type=float, default=0.5)
    parser.add_argument("--cooldown-seconds", type=float, default=5.0)
    parser.add_argument("--max-frame-gap-seconds", type=float, default=0.75)
    parser.add_argument("--unavailable-seconds", type=float, default=2.0)
    parser.add_argument("--calibration-seconds", type=float, default=4.0)
    parser.add_argument("--calibration-min-frames", type=int, default=20)
    parser.add_argument("--calibration-valid-fraction", type=float, default=0.8)
    parser.add_argument("--calibration-max-deviation", type=float, default=0.05)
    args = parser.parse_args(argv)
    data_root = Path("data/testing") if args.test_mock else Path("data")
    args.profile = args.profile or data_root / "profiles/default.json"
    args.event_log = args.event_log or data_root / "webcam_events.jsonl"
    if args.trace and args.trace.resolve() in (args.profile.resolve(), args.event_log.resolve()):
        parser.error("Choose a separate file for the replay trace")

    try:
        if not args.asset.is_file():
            raise FileNotFoundError(f"Face Landmarker asset not found: {args.asset}")
        config = CalibrationConfig(
            args.calibration_seconds, args.calibration_min_frames,
            args.calibration_valid_fraction, args.calibration_max_deviation,
        )
        import cv2
        import numpy as np

        if (sys.platform.startswith("linux") and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY"))
                or any(line.strip().startswith("GUI:") and line.split(":", 1)[1].strip() == "NONE"
                       for line in cv2.getBuildInformation().splitlines())):
            raise RuntimeError("A local graphical session and GUI-enabled OpenCV are required")

        try:
            with FaceExtractor(args.asset) as extractor:
                run_webcam(args, cv2, np, extractor, config)
        except cv2.error as error:
            raise RuntimeError(f"OpenCV webcam error: {error}") from error
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        print(f"Webcam unavailable: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
