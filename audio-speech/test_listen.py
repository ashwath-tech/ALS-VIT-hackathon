"""Exercise the one-shot microphone loop with simulated audio and recognizer results."""

import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import listen


class ListenerTests(unittest.TestCase):
    def test_prints_one_digit_then_closes_microphone(self):
        for word, digit in listen.DIGITS.items():
            with self.subTest(word=word):
                audio = MagicMock()
                stream = audio.RawInputStream.return_value.__enter__.return_value
                stream.read.return_value = (bytes(960), False)
                engine = MagicMock()
                endpoint = engine.Endpointer.return_value
                endpoint.frame_bytes = 960
                endpoint.in_speech = False
                endpoint.process.side_effect = [
                    None,
                    b"noise",
                    b"two words",
                    b"outside",
                    b"digit",
                ]
                engine.Decoder.return_value.hyp.side_effect = [
                    None,
                    SimpleNamespace(hypstr="one two"),
                    SimpleNamespace(hypstr="five"),
                    SimpleNamespace(hypstr=word),
                ]
                output = StringIO()
                with (
                    patch.dict(
                        sys.modules, {"sounddevice": audio, "pocketsphinx": engine}
                    ),
                    redirect_stdout(output),
                ):
                    self.assertEqual(listen.main(), 0)
                self.assertEqual(output.getvalue(), digit + "\n")
                audio.RawInputStream.return_value.__exit__.assert_called_once()

    def test_waits_for_final_hypothesis(self):
        stream, endpoint, decoder = MagicMock(), MagicMock(), MagicMock()
        stream.read.return_value = (bytes(960), False)
        endpoint.frame_bytes = 960
        endpoint.process.side_effect = [b"start", b"end"]
        endpoint.in_speech = True
        type(endpoint).in_speech = unittest.mock.PropertyMock(side_effect=[True, False])
        decoder.hyp.return_value.hypstr = "three"
        self.assertEqual(listen.listen(stream, endpoint, decoder), "3")
        decoder.start_utt.assert_called_once()
        decoder.end_utt.assert_called_once()
        decoder.hyp.assert_called_once()
        self.assertEqual(decoder.process_raw.call_count, 2)

    def test_board_waits_for_quiet_before_recognition(self):
        stream, endpoint, decoder = MagicMock(), MagicMock(), MagicMock()
        stream.read.return_value = (bytes(960), False)
        endpoint.frame_bytes = 960
        endpoint.in_speech = False
        endpoint.process.side_effect = [None] * 12 + [b"old"] + [None] * 17 + [b"fresh"]
        decoder.hyp.return_value.hypstr = "two"
        with patch("sys.stderr", new=StringIO()) as errors:
            self.assertEqual(
                listen.listen(stream, endpoint, decoder, preview=True), "2"
            )
            self.assertEqual(errors.getvalue(), "AAC_READY\nAAC_HEARD\n")
        decoder.process_raw.assert_called_once_with(b"fresh", False, False)

    def test_backup_runs_only_for_empty_results(self):
        stream, endpoint, decoder, retry = (
            MagicMock(),
            MagicMock(),
            MagicMock(),
            MagicMock(),
        )
        stream.read.return_value = (bytes(960), False)
        endpoint.frame_bytes = 960
        endpoint.in_speech = False
        endpoint.process.side_effect = [b"sequence", b"short"]
        decoder.hyp.side_effect = [SimpleNamespace(hypstr="one two"), None]
        retry.hyp.return_value.hypstr = "three"
        self.assertEqual(listen.listen(stream, endpoint, decoder, retry=retry), "3")
        retry.hyp.assert_called_once()
        self.assertEqual(retry.end_utt.call_count, 2)
