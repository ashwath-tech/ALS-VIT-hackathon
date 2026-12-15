"""Portable keyboard and audio tests. No audio devices or display required."""

import io
import sys
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from continuum.aac import desktop, runtime, voice


class DesktopTests(unittest.TestCase):
    def test_linux_keysyms(self):
        with patch.object(desktop, "WINDOWS", False):
            for symbol, code in (
                ("1", 49),
                ("KP_4", 100),
                ("F1", 112),
                ("F12", 123),
                ("KP_End", None),
                ("a", None),
                ("space", 32),
            ):
                event = SimpleNamespace(keysym=symbol, state=16, keycode=99)
                self.assertEqual(desktop.key(event), code)
                self.assertFalse(desktop.modified(event))
            for mask in (1, 4, 8, 64, 128):
                self.assertTrue(desktop.modified(SimpleNamespace(state=mask)))

    def test_windows_keycodes(self):
        with patch.object(desktop, "WINDOWS", True):
            self.assertEqual(desktop.key(SimpleNamespace(keycode=97)), 97)

    def test_platform_interpreters(self):
        for windows, suffix in ((True, "Scripts/python.exe"), (False, "bin/python")):
            with patch.object(runtime, "WINDOWS", windows):
                self.assertEqual(
                    runtime.interpreter("gaze"), runtime.ROOT / ".venv-gaze" / suffix
                )

    def test_portaudio_receives_only_pcm_and_closes(self):
        data = io.BytesIO()
        samples = b"\x01\x02" * 600
        with wave.open(data, "wb") as out:
            out.setparams((1, 2, 22050, 0, "NONE", ""))
            out.writeframes(samples)
        sd = MagicMock()
        with (
            patch.dict(sys.modules, {"sounddevice": sd}),
            patch.object(voice, "WINDOWS", False),
        ):
            voice.play_wav(data.getvalue())
        sd.RawOutputStream.assert_called_once_with(
            samplerate=22050, channels=1, dtype="int16"
        )
        stream = sd.RawOutputStream.return_value
        stream.__enter__.return_value.write.assert_called_once_with(samples)
        stream.__exit__.assert_called_once()
