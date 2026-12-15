"""Controlled microphone fixtures with known RMS levels."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

import numpy as np

from calibration import Calibration
from listen import calibrate, listen, read_level, run


def microphone(levels):
    # 50 ms of a 200 Hz sine at 16 kHz.
    signal = np.sqrt(2) * np.sin(2 * np.pi * 200 * np.arange(800) / 16000)
    stream = MagicMock()
    stream.read.side_effect = (
        ((signal * 10 ** (db / 20)).astype("float32")[:, None], False)
        for db in levels
    )
    return stream


class LoudnessTests(unittest.TestCase):
    def test_guided_uneven_levels_and_saved_profile(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "profile.json"
            levels = [-56] * 40
            for db in (-45, -40, -34, -10):
                levels.extend([db] * 30 + [-56] * 8)
            audio = MagicMock()
            audio.query_devices.return_value = {"default_samplerate": 16000}
            audio.InputStream.return_value.__enter__.return_value = microphone(levels + [-34]*30)
            args = SimpleNamespace(guided=True, seconds=1.5, debug=True)
            with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
                run(args, audio, path)
            self.assertEqual(out.getvalue(), "3\n")
            profile = Calibration.load(path)
            self.assertEqual([profile.digit(x) for x in (-45, -40, -34, -10)], [1, 2, 3, 4])
            self.assertEqual(Calibration(-50, -10).digit(-34), 2)

    def test_guided_rejects_confusing_levels(self):
        with self.assertRaisesRegex(ValueError, "separation"):
            Calibration.guided(-50, [[x]*30 for x in (-45, -44, -30, -15)])
        with self.assertRaisesRegex(ValueError, "overlaps"):
            Calibration.guided(-50, [[-45]*30, [-35]*20 + [-25]*10, [-25]*30, [-15]*30])

    def test_mic_check_reports_below_gate_without_selecting_or_saving(self):
        audio = MagicMock()
        audio.query_devices.return_value = {"default_samplerate": 16000, "name": "test input"}
        audio.InputStream.return_value.__enter__.return_value = microphone([-42.2]*40 + [-43.1]*100)
        args = SimpleNamespace(device=2, check_mic=True, debug=False)
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            run(args, audio, Path(folder) / "calibration.json")
            self.assertEqual(list(Path(folder).iterdir()), [])
            self.assertEqual(out.getvalue(), "")
            self.assertIn("gate -36.2", err.getvalue())
            self.assertIn("-6.9 dB relative to gate", err.getvalue())
            self.assertEqual(audio.InputStream.call_args.kwargs["device"], 2)

    def test_delayed_soft_reference_and_lower_selection(self):
        stream = microphone([-70]*40 + [-70]*80 + [-48]*60 + [-62]*30)
        with redirect_stderr(StringIO()):
            profile = calibrate(stream, 800)
        self.assertEqual(listen(stream, 800, profile, 1.5), 1)

    def test_silent_microphone_reports_peak_and_gate(self):
        with redirect_stderr(StringIO()), self.assertRaisesRegex(ValueError, "Peak .*gate"):
            calibrate(microphone([-100]*340), 800)

    def test_boundaries(self):
        profile = Calibration(-50, -10)
        for db, expected in [(-51, None), (-50, 1), (-40, 2), (-30, 3), (-20, 4), (-5, 4)]:
            self.assertEqual(profile.digit(db), expected)

    def test_first_run_and_saved_profile(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "calibration.json"
            for digit, level in enumerate((-45, -35, -25, -15), 1):
                with self.subTest(digit=digit):
                    # Only the first invocation needs noise, reference, tail and pause.
                    prelude = [-56]*40 + [-10]*60 + [-10]*35 + [-70]*8 if digit == 1 else []
                    stream = microphone(prelude + [-80]*5 + [level]*30)
                    audio = MagicMock()
                    audio.query_devices.return_value = {"default_samplerate": 16000}
                    audio.InputStream.return_value.__enter__.return_value = stream
                    output = StringIO()
                    args = SimpleNamespace(calibrate=False, seconds=1.5, debug=True)
                    with redirect_stdout(output), redirect_stderr(StringIO()):
                        run(args, audio, path)
                    self.assertEqual(output.getvalue(), f"{digit}\n")
                    self.assertEqual(stream.read.call_count, len(prelude) + 35)
                    self.assertAlmostEqual(Calibration.load(path).gate, -50, places=4)
                    audio.InputStream.return_value.__exit__.assert_called_once()

    def test_pause_resets_but_brief_gap_does_not_count(self):
        stream = microphone([-15]*9 + [-80]*4 + [-45]*6 + [-80]*3 + [-35]*4)
        self.assertEqual(listen(stream, 800, Calibration(-50, -10), 0.5), 1)
        self.assertEqual(stream.read.call_count, 26)

    def test_rejects_bad_calibration(self):
        with self.assertRaisesRegex(ValueError, "12 dB"):
            Calibration.measure([-50]*40, [-39]*60)
        with self.assertRaisesRegex(ValueError, "sustained"):
            Calibration.measure([-60]*40, [-60]*59 + [-10])

    def test_isolated_peaks_are_accepted(self):
        samples = np.full((800, 1), 0.1, dtype=np.float32)
        samples[0] = 1
        stream = MagicMock()
        stream.read.return_value = samples, False
        self.assertAlmostEqual(read_level(stream, 800, calibrating=True), -19.49, places=1)

    def test_clipping_recovers_during_guided_level_four(self):
        levels = [-60]*40
        for db in (-46, -35, -22):
            levels.extend([db]*30 + [-60]*8)
        levels.extend([-2]*6 + [-8]*30)
        with redirect_stderr(StringIO()) as log:
            profile = calibrate(microphone(levels), 800, guided=True)
        self.assertIn("Mic saturated", log.getvalue())
        self.assertAlmostEqual(profile.loud, -8, places=3)

    def test_auto_calibration_ignores_clipped_burst(self):
        levels = [-60]*40 + [-12]*20 + [-2]*5 + [-12]*35
        with redirect_stderr(StringIO()):
            profile = calibrate(microphone(levels), 800)
        self.assertAlmostEqual(profile.loud, -12, places=3)

    def test_sustained_clipping_cannot_be_saved(self):
        with redirect_stderr(StringIO()), self.assertRaisesRegex(ValueError, "clipping"):
            calibrate(microphone([-60]*40 + [-2]*300), 800)

    def test_bad_audio_does_not_select(self):
        stream = MagicMock()
        stream.read.return_value = (np.zeros((800, 1)), True)
        with self.assertRaises(RuntimeError):
            listen(stream, 800, Calibration(-50, -10), 1)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "profile.json"
            path.write_text("{}")
            with self.assertRaisesRegex(ValueError, "calibrate"):
                Calibration.load(path)
