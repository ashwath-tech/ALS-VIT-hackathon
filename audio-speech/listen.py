"""Listen locally for one spoken English digit, then return it to the caller."""

from pathlib import Path
import sys

DIGITS = {"one": "1", "two": "2", "three": "3", "four": "4"}
GRAMMAR = Path(__file__).with_name("digits.gram")


def listen(stream, endpoint, decoder):
    """Decode complete utterances so a sequence like 'one two' can be ignored."""
    active = False
    while True:
        block, overflow = stream.read(endpoint.frame_bytes // 2)
        if overflow:
            raise RuntimeError("Microphone input overflow. Please retry.")
        speech = endpoint.process(bytes(block))
        if speech is None:
            continue
        if not active:
            decoder.start_utt()
            active = True
        decoder.process_raw(speech, False, False)
        if endpoint.in_speech:
            continue
        decoder.end_utt()
        active = False
        hypothesis = decoder.hyp()
        if hypothesis is not None:
            digit = DIGITS.get(hypothesis.hypstr.strip().lower())
            if digit is not None:
                return digit


def main():
    try:
        import sounddevice as sd
        from pocketsphinx import Decoder, Endpointer

        rate = 16000
        decoder = Decoder(jsgf=str(GRAMMAR), samprate=rate, loglevel="ERROR")
        endpoint = Endpointer(sample_rate=rate)
        with sd.RawInputStream(samplerate=rate, channels=1, dtype="int16",
                               blocksize=endpoint.frame_bytes // 2) as stream:
            digit = listen(stream, endpoint, decoder)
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
    sys.exit(main())
