"""Offline fixtures for baseline, cue policy, and webcam integration."""

import argparse
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from continuum.baseline import BaselineProfile, CalibrationConfig, CalibrationSession
from continuum.features import FeatureSchema
from continuum.policy import CueConfig, CuePolicy, INSUFFICIENT, NO_CUE, POSSIBLE_CUE
from continuum.replay import demo, replay
from continuum.webcam import feature_panel, main, run_webcam, score_observation


def fixture_schema(asset_hash="a" * 64):
    return FeatureSchema(names=("browDownLeft", "jawOpen"), asset_sha256=asset_hash,
                         mediapipe_version="test-fixture")


class BaselineTests(unittest.TestCase):
    def test_robust_capture_and_profile_round_trip(self):
        schema = fixture_schema()
        session = CalibrationSession(CalibrationConfig(2.0, 4, 0.8), started_at=0)
        self.assertIsNone(session.observe(0.4, (0.10, 0.20), schema))
        self.assertIsNone(session.observe(0.8, (0.10, 0.20), schema))
        self.assertIsNone(session.observe(1.2, None, schema))
        self.assertIsNone(session.observe(1.6, (0.10, 0.20), schema))
        result = session.observe(2.0, (0.99, 0.99), schema)
        self.assertEqual((result.valid_frames, result.total_frames), (4, 5))
        self.assertEqual(result.profile.values, (0.10, 0.20))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            result.profile.save(path)
            self.assertEqual(BaselineProfile.load(path, schema), result.profile)
            with self.assertRaises(ValueError):
                BaselineProfile.load(path, fixture_schema("b" * 64))

    def test_calibration_rejects_sparse_and_unstable_samples(self):
        schema = fixture_schema()
        config = CalibrationConfig(2.0, 2, 0.8)
        sparse = CalibrationSession(config, started_at=0)
        for stamp, values in ((0.5, None), (1.0, (0.4, 0.4)), (1.5, None)):
            self.assertIsNone(sparse.observe(stamp, values, schema))
        self.assertIn("too few valid", sparse.observe(2.0, (0.4, 0.4), schema).reason)

        unstable = CalibrationSession(config, started_at=0)
        for stamp, value in ((0.5, 0.0), (1.0, 0.3), (1.5, 0.7)):
            self.assertIsNone(unstable.observe(stamp, (value, 0.2), schema))
        result = unstable.observe(2.0, (1.0, 0.2), schema)
        self.assertIsNone(result.profile)
        self.assertIn("varied", result.reason)


class PolicyTests(unittest.TestCase):
    def test_default_dwell_restarts_after_tracking_loss(self):
        policy = CuePolicy(CueConfig(0.7, 0.5))
        for stamp in (0, 0.5, 1, 1.49):
            self.assertIsNone(policy.observe(stamp, 0.9).event)
        self.assertEqual(policy.observe(1.5, None).status, INSUFFICIENT)
        for stamp in (2, 2.5, 3, 3.49):
            self.assertIsNone(policy.observe(stamp, 0.9).event)
        self.assertEqual(policy.observe(3.5, 0.9).event, "POSSIBLE_DISTRESS")

    def test_face_loss_breaks_dwell_and_clears_scores(self):
        policy = CuePolicy(CueConfig(0.7, 0.5, smoothing_seconds=0, dwell_seconds=1))
        self.assertEqual(policy.observe(0, 0.9).status, NO_CUE)
        self.assertEqual(policy.observe(0.5, 0.9).status, NO_CUE)
        lost = policy.observe(0.75, None)
        self.assertEqual(lost.status, INSUFFICIENT)
        self.assertIsNone(lost.score)
        self.assertIsNone(policy.observe(1.0, 0.9).event)
        self.assertIsNone(policy.observe(1.5, 0.9).event)
        self.assertEqual(policy.observe(2.0, 0.9).event, "POSSIBLE_DISTRESS")
        self.assertEqual(policy.observe(2.5, 0.9).status, POSSIBLE_CUE)
        self.assertEqual(policy.observe(2.75, None).status, INSUFFICIENT)
        self.assertEqual(policy.observe(3.0, 0.9).status, NO_CUE)
        self.assertEqual(policy.observe(3.5, 0.9).status, NO_CUE)
        resumed = policy.observe(4.0, 0.9)
        self.assertEqual(resumed.status, POSSIBLE_CUE)
        self.assertIsNone(resumed.event)

    def test_requires_recovery_and_cooldown_before_rearming(self):
        policy = CuePolicy(CueConfig(
            0.7, 0.5, smoothing_seconds=0, dwell_seconds=0.5,
            recovery_seconds=0.5, cooldown_seconds=2.0,
        ))
        events = [
            policy.observe(stamp, score).event
            for stamp, score in [
                (0.0, 0.9), (0.5, 0.9), (1.0, 0.9), (1.5, 0.2), (2.0, 0.2),
                (2.25, 0.9), (2.75, 0.9),
            ]
        ]
        self.assertEqual(events.count("POSSIBLE_DISTRESS"), 2)

    def test_smoothing_discontinuity_and_single_unavailable_event(self):
        policy = CuePolicy(CueConfig(0.7, 0.5, smoothing_seconds=0.5, unavailable_seconds=1))
        self.assertEqual(policy.observe(0, 0.1).score, 0.1)
        self.assertAlmostEqual(policy.observe(0.25, 0.9).score, 0.5)
        self.assertEqual(policy.observe(1.25, 0.9).score, 0.9)
        self.assertIsNone(policy.observe(1.5, None).event)
        self.assertEqual(policy.observe(2.5, None).event, "MONITORING_UNAVAILABLE")
        self.assertIsNone(policy.observe(3.5, None).event)


class WebcamIntegrationTests(unittest.TestCase):
    def test_replay_checks_cooldown_tracking_loss_and_recorded_events(self):
        rows = list(demo())
        summary = replay(rows)
        self.assertEqual([e["at"] for e in summary["events"]], [1.5, 6.5, 9.5, 14])
        self.assertEqual(summary["events"][2]["event"], "MONITORING_UNAVAILABLE")
        rows[1]["expected"] = "POSSIBLE_DISTRESS"
        with self.assertRaisesRegex(ValueError, "Event mismatch"):
            replay(rows)

    def test_live_panel_uses_signed_changes_and_clears_lost_tracking(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("Requires OpenCV and NumPy for offline rendering")
        from continuum.features import Observation

        schema = fixture_schema()
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        baseline = BaselineProfile(schema.fingerprint, (0.5, 0.25))
        observation = Observation((0.25, 0.5), schema=schema)
        with patch.object(cv2, "putText", wraps=cv2.putText) as draw:
            result = feature_panel(cv2, np, frame, observation, baseline)
            labels = [call.args[1] for call in draw.call_args_list]
            self.assertIn("-0.25", labels)
            self.assertIn("+0.25", labels)
            self.assertTrue(np.array_equal(result[:, :640], frame))
            draw.reset_mock()
            feature_panel(cv2, np, frame, None, baseline)
            self.assertNotIn("+0.25", [call.args[1] for call in draw.call_args_list])

    def test_opencv_error_has_a_clear_startup_message(self):
        class CvError(Exception):
            pass

        with TemporaryDirectory() as directory:
            asset = Path(directory) / "fixture.task"
            asset.touch()
            cv2 = Mock(error=CvError)
            cv2.getBuildInformation.return_value = "  GUI: GTK"
            stderr = StringIO()
            with (
                redirect_stderr(stderr),
                patch.dict(sys.modules, {"cv2": cv2, "numpy": Mock()}),
                patch.dict("os.environ", {"DISPLAY": ":test"}),
                patch("continuum.webcam.FaceExtractor"),
                patch("continuum.webcam.run_webcam", side_effect=CvError("camera access denied")),
            ):
                self.assertEqual(main(["--asset", str(asset)]), 1)
            self.assertIn("Webcam unavailable: OpenCV webcam error: camera access denied", stderr.getvalue())

    def test_mock_cli_isolates_default_paths_and_respects_overrides(self):
        with TemporaryDirectory() as directory:
            asset = Path(directory) / "fixture.task"
            asset.touch()
            cv2 = Mock()
            cv2.getBuildInformation.return_value = "  GUI: GTK"
            with (
                patch.dict(sys.modules, {"cv2": cv2, "numpy": Mock()}),
                patch.dict("os.environ", {"DISPLAY": ":test"}),
                patch("continuum.webcam.FaceExtractor"),
                patch("continuum.webcam.run_webcam") as run,
            ):
                self.assertEqual(main(["--asset", str(asset), "--test-mock"]), 0)
                settings = run.call_args.args[0]
                self.assertEqual(settings.dwell_seconds, 1.5)
                self.assertEqual(settings.profile, Path("data/testing/profiles/default.json"))
                self.assertEqual(settings.event_log, Path("data/testing/webcam_events.jsonl"))
                self.assertEqual(main([
                    "--asset", str(asset), "--test-mock",
                    "--profile", "explicit.json", "--event-log", "explicit.jsonl",
                ]), 0)
                settings = run.call_args.args[0]
                self.assertEqual(settings.profile, Path("explicit.json"))
                self.assertEqual(settings.event_log, Path("explicit.jsonl"))

    def test_observation_contract_uses_exact_generic_and_personalised_vectors(self):
        schema = fixture_schema()
        predictor = Mock(schema=schema)
        predictor.predict.return_value = 0.75
        observation = SimpleNamespace(schema=schema, values=(0.75, 0.25), reason="")
        self.assertEqual(score_observation(observation, predictor, "generic", None), (0.75, ""))
        predictor.predict.assert_called_once_with((0.75, 0.25))
        predictor.reset_mock()
        self.assertEqual(
            score_observation(
                observation, predictor, "personalised", BaselineProfile(schema.fingerprint, (0.25, 0.5))
            ),
            (0.75, ""),
        )
        predictor.predict.assert_called_once_with((0.75, 0.25, 0.5, -0.25))
        predictor.reset_mock()
        self.assertIsNone(score_observation(observation, predictor, "personalised", None)[0])
        lost = SimpleNamespace(schema=schema, values=None, reason="no face")
        self.assertEqual(score_observation(lost, predictor, "generic", None), (None, "no face"))
        predictor.predict.assert_not_called()

    def test_mock_overlay_and_local_events(self):
        schema = fixture_schema()
        observation = SimpleNamespace(
            schema=schema, values=(0.5, 0.75), reason="", landmarks=((0.5, 0.5, 0.0),)
        )
        extractor = Mock()
        extractor.observe.return_value = observation
        cv2 = Mock()
        cv2.getWindowProperty.return_value = 1
        cv2.waitKey.side_effect = [ord("h"), 255, 255, 255, 255, ord("q")]
        cv2.VideoCapture.return_value.read.return_value = (True, SimpleNamespace(shape=(480, 640, 3)))
        with TemporaryDirectory() as directory:
            args = argparse.Namespace(
                camera=0, mode="generic", test_mock=True, threshold=None, recovery_threshold=None,
                trace=Path(directory) / "scores.jsonl",
                smoothing_seconds=0.5, dwell_seconds=2.0, recovery_seconds=0.5,
                cooldown_seconds=5.0, max_frame_gap_seconds=0.75, unavailable_seconds=2.0,
                profile=Path(directory) / "baseline.json", event_log=Path(directory) / "events.jsonl",
            )
            with patch("continuum.webcam.time.monotonic", side_effect=[0, 0.5, 1, 1.5, 2, 2.5]):
                run_webcam(args, cv2, Mock(), extractor, CalibrationConfig())
            records = [json.loads(line) for line in args.event_log.read_text().splitlines()]
            self.assertEqual([row["event"] for row in records], ["PATIENT_HELP_REQUEST", "POSSIBLE_DISTRESS"])
            self.assertTrue(all(row["mock"] for row in records))
            summary = replay(json.loads(line) for line in args.trace.read_text().splitlines())
            self.assertEqual([row["event"] for row in summary["events"]],
                             [row["event"] for row in records])
            self.assertTrue(any("MOCK TEST MODE" in call.args[1] for call in cv2.putText.call_args_list))
            labels = [call.args[1] for call in cv2.putText.call_args_list]
            self.assertIn("MOCK | POSSIBLE DISTRESS CUE", labels)
            self.assertTrue(any("1.5s to cue" in label for label in labels))
            self.assertTrue(any("Rearm" in label and "session 1" in label for label in labels))
            cv2.VideoCapture.return_value.release.assert_called_once()

    def test_personalised_capture_and_tracking_loss_with_opencv_rendering(self):
        """Exercise the full loop using generated frames and fixture observations."""
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("Requires OpenCV and NumPy for offline rendering")
        from continuum.features import Observation

        schema = fixture_schema()
        tracked = Observation((0.25, 0.5), ((0.5, 0.5, 0.0),), "valid", schema)
        extractor = Mock()
        lost = Observation(reason="no face")
        # A bumpy first window fails. A steady second window must succeed without another key.
        extractor.observe.side_effect = [tracked] + [lost] * 20 + [tracked] * 33 + [lost] * 12
        display = Mock(wraps=cv2)
        display.VideoCapture = Mock()
        display.VideoCapture.return_value.read.side_effect = lambda: (
            True, np.zeros((480, 640, 3), dtype=np.uint8)
        )
        display.namedWindow = Mock()
        display.imshow = Mock()
        display.destroyAllWindows = Mock()
        display.getWindowProperty = Mock(return_value=1)
        display.waitKey = Mock(side_effect=[ord("c")] + [255] * 64 + [ord("q")])
        display.FONT_HERSHEY_SIMPLEX = cv2.FONT_HERSHEY_SIMPLEX
        display.LINE_AA = cv2.LINE_AA
        display.WINDOW_NORMAL = cv2.WINDOW_NORMAL
        display.WND_PROP_VISIBLE = cv2.WND_PROP_VISIBLE
        with TemporaryDirectory() as folder:
            args = argparse.Namespace(
                camera=0, mode="personalised", test_mock=True, threshold=None,
                trace=Path(folder) / "scores.jsonl", show_features=True,
                recovery_threshold=None, smoothing_seconds=0.5, dwell_seconds=2.0,
                recovery_seconds=0.5, cooldown_seconds=5.0, max_frame_gap_seconds=0.75,
                unavailable_seconds=2.0, profile=Path(folder) / "baseline.json",
                event_log=Path(folder) / "events.jsonl",
            )
            timestamps = [0, 0] + [index / 5 for index in range(1, 66)]
            with patch("continuum.webcam.time.monotonic", side_effect=timestamps):
                run_webcam(args, display, np, extractor, CalibrationConfig())
            self.assertEqual(BaselineProfile.load(args.profile, schema).values, tracked.values)
            self.assertTrue(any("Retrying - too few valid" in call.args[1]
                                for call in display.putText.call_args_list))
            events = [json.loads(line) for line in args.event_log.read_text().splitlines()]
            self.assertEqual([event["event"] for event in events],
                             ["POSSIBLE_DISTRESS", "MONITORING_UNAVAILABLE"])
            self.assertTrue(all(event["mock"] for event in events))
            summary = replay(json.loads(line) for line in args.trace.read_text().splitlines())
            self.assertEqual([event["event"] for event in summary["events"]],
                             [event["event"] for event in events])
            self.assertTrue(np.any(display.imshow.call_args.args[1]))
            statuses = [call.args[1] for call in display.putText.call_args_list
                        if " | score " in call.args[1]]
            self.assertIn("insufficient evidence", statuses[-1])
            self.assertTrue(any(call.args[1] == "MOCK | RECENT CUE RECORDED"
                                for call in display.putText.call_args_list[-15:]))
