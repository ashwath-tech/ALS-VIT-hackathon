"""Deterministic timing fixtures for the local extraction benchmark."""

from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from continuum.benchmark import frame_source, measure
from continuum.features import Observation


class BenchmarkTests(unittest.TestCase):
    def test_warmup_is_excluded_and_capture_wait_counts_only_toward_throughput(self):
        extractor = Mock()
        extractor.observe.side_effect = [
            Observation(reason="warmup"),
            Observation(values=(0.2,)),
            Observation(reason="no face"),
        ]
        read = Mock(return_value=SimpleNamespace(shape=(480, 640, 3)))
        with (
            patch("continuum.benchmark.perf_counter", side_effect=[0, 0.05, 0.06, 0.08, 0.10, 0.10]),
            patch("continuum.benchmark.process_time", side_effect=[0.0, 0.12]),
        ):
            result = measure(extractor, read, frames=2, warmup=1)
        self.assertEqual(result["quality_counts"], {"valid": 1, "no face": 1})
        self.assertEqual(result["valid_frames"], 1)
        self.assertEqual(result["extract_median_ms"], 15)
        self.assertEqual(result["extract_p95_ms"], 20)
        self.assertEqual(result["frames_per_second"], 20)
        self.assertEqual(result["process_cpu_percent_one_core"], 120)

    def test_camera_released_on_read_failure(self):
        cv2 = Mock()
        capture = cv2.VideoCapture.return_value
        capture.read.return_value = (False, None)
        with patch.dict("sys.modules", {"cv2": cv2}):
            with self.assertRaisesRegex(RuntimeError, "frame unavailable"):
                with frame_source("camera", 0) as read:
                    read()
        capture.release.assert_called_once()

    def test_synpain_images_blocked_before_decode(self):
        cv2 = Mock()
        with patch.dict("sys.modules", {"cv2": cv2}):
            for path in (Path("data/raw/fixture.jpg"), Path("1000012790_NoPain_man_Young.jpg")):
                with self.assertRaisesRegex(ValueError, "gated manifest"):
                    with frame_source("image", path):
                        self.fail("SynPAIN frame reached the benchmark")
        cv2.imread.assert_not_called()
