"""Python 3.12 decoder comparison with synthetic in-memory input."""

import audioop
import io
import sys
import wave
from pathlib import Path

from pocketsphinx import Decoder, Endpointer

from continuum.aac.voice import render

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio-speech"))
import listen


class Clip:
    def __init__(self, data):
        self.stream = io.BytesIO(bytes(32000) + data + bytes(48000))

    def read(self, n):
        frame = self.stream.read(2 * n)
        if len(frame) != 2 * n:
            raise EOFError
        return frame, False


def main():
    sounds = render(listen.DIGITS)
    for backup in (False, True):
        scores = {"correct": 0, "wrong": 0, "missed": 0}
        config = {"jsgf": str(listen.GRAMMAR), "samprate": 16000, "loglevel": "FATAL"}
        for rate in (16000, 12800, 11200):
            for gain in (1, 0.08):
                for word, wav in sounds.items():
                    with wave.open(io.BytesIO(wav)) as reader:
                        pcm = reader.readframes(reader.getnframes())
                        scaled = audioop.ratecv(
                            pcm, 2, 1, reader.getframerate(), rate, None
                        )[0]
                    stream = Clip(audioop.mul(scaled, 2, gain))
                    retry = Decoder(**config, frate=120) if backup else None
                    try:
                        digit = listen.listen(
                            stream,
                            Endpointer(sample_rate=16000),
                            Decoder(**config),
                            retry=retry,
                        )
                    except EOFError:
                        scores["missed"] += 1
                    else:
                        scores[
                            "correct" if digit == listen.DIGITS[word] else "wrong"
                        ] += 1
        print("Dual" if backup else "Original", scores)


if __name__ == "__main__":
    main()
