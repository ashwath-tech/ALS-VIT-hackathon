"""Listen locally for one spoken English digit, then return it to the caller."""

import argparse
import sys
from pathlib import Path

DIGITS = {"one": "1", "two": "2", "three": "3", "four": "4"}
GRAMMAR = Path(__file__).with_name("digits.gram")


def listen(stream, endpoint, decoder, *, preview=False, retry=None):
    """Decode complete utterances so a sequence like 'one two' can be ignored."""
    board = preview
    active = False
    quiet = 0
    while True:
        block, overflow = stream.read(endpoint.frame_bytes // 2)
        if overflow:
            raise RuntimeError("Microphone input overflow. Please retry.")
        speech = endpoint.process(bytes(block))
        if preview:
            quiet = quiet + 1 if speech is None and not endpoint.in_speech else 0
            if quiet * endpoint.frame_bytes >= 16000:
                preview = False
                print("AAC_READY", file=sys.stderr, flush=True)
            continue
        if speech is None:
            continue
        if not active:
            if board:
                print("AAC_HEARD", file=sys.stderr, flush=True)
            decoder.start_utt()
            if retry is not None:
                retry.start_utt()
            active = True
        decoder.process_raw(speech, False, False)
        if retry is not None:
            retry.process_raw(speech, False, False)
        if endpoint.in_speech:
            continue
        decoder.end_utt()
        active = False
        hypothesis = decoder.hyp()
        if retry is not None:
            retry.end_utt()
            # Never reinterpret a sequence or an explicit out-of-grammar result.
            if hypothesis is None or not hypothesis.hypstr.strip():
                hypothesis = retry.hyp()
        if hypothesis is not None:
            digit = DIGITS.get(hypothesis.hypstr.strip().lower())
            if digit is not None:
                return digit
        if board:
            print("AAC_REPEAT", file=sys.stderr, flush=True)


def main(argv=()):
    try:
        import sounddevice as sd
        from pocketsphinx import Decoder, Endpointer

        parser = argparse.ArgumentParser()
        parser.add_argument("--aac", action="store_true")
        parser.add_argument("--mic", type=int)
        args = parser.parse_args(argv)
        rate = 16000
        decoder = Decoder(jsgf=str(GRAMMAR), samprate=rate, loglevel="ERROR")
        retry = None
        if args.aac:
            retry = Decoder(
                jsgf=str(GRAMMAR), samprate=rate, frate=120, loglevel="ERROR"
            )
            info = sd.query_devices(args.mic, "input")
            devices = [
                i
                for i, d in enumerate(sd.query_devices())
                if d["max_input_channels"]
                and d["hostapi"] == info["hostapi"]
                and "Sound Mapper" not in d["name"]
            ]
            index = info["index"]
            following = (
                devices[(devices.index(index) + 1) % len(devices)]
                if index in devices
                else (devices or [index])[0]
            )
            name = info["name"].encode("ascii", "replace").decode().replace("\n", " ")
            print(f"AAC_MIC {following} {name}", file=sys.stderr, flush=True)
        endpoint = Endpointer(sample_rate=rate)
        with sd.RawInputStream(
            device=args.mic,
            samplerate=rate,
            channels=1,
            dtype="int16",
            blocksize=endpoint.frame_bytes // 2,
        ) as stream:
            digit = listen(stream, endpoint, decoder, preview=args.aac, retry=retry)
    except KeyboardInterrupt:
        return 130
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"Speech input unavailable: {error}", file=sys.stderr)
        return 1
    except sd.PortAudioError as error:
        print(f"Microphone unavailable: {error}", file=sys.stderr)
        return 1
    print(digit, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
