"""Render the four phrases in memory once using the bundled local voice."""

import ctypes as ct
import io
import wave

from .runtime import WINDOWS


def play_wav(data):
    if WINDOWS:
        import winsound

        winsound.PlaySound(data, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        return
    import sounddevice as sd

    # Keep playback synchronous on the output thread so listening cannot
    # resume until PortAudio has drained the phrase.
    with wave.open(io.BytesIO(data), "rb") as wav:
        try:
            with sd.RawOutputStream(
                samplerate=wav.getframerate(), channels=1, dtype="int16"
            ) as stream:
                stream.write(wav.readframes(wav.getnframes()))
        except sd.PortAudioError as exc:
            raise RuntimeError("Local output unavailable") from exc


def render(phrases):
    import espeakng_loader as loader

    lib = ct.CDLL(loader.get_library_path())
    rate = lib.espeak_Initialize(2, 0, loader.get_data_path().encode(), 0x8000)
    if rate <= 0 or lib.espeak_SetVoiceByName(b"en-us"):
        raise RuntimeError("Voice unavailable")
    samples = bytearray()

    @ct.CFUNCTYPE(ct.c_int, ct.c_void_p, ct.c_int, ct.c_void_p)
    def collect(ptr, count, events):
        if ptr and count:
            samples.extend(ct.string_at(ptr, count * 2))
        return 0

    lib.espeak_SetSynthCallback(collect)
    lib.espeak_Synth.argtypes = [
        ct.c_char_p,
        ct.c_size_t,
        ct.c_uint,
        ct.c_int,
        ct.c_uint,
        ct.c_uint,
        ct.c_void_p,
        ct.c_void_p,
    ]
    sounds = {}
    try:
        for phrase in phrases:
            samples.clear()
            data = phrase.encode()
            if (
                lib.espeak_Synth(data, len(data) + 1, 0, 1, 0, 1, None, None)
                or not samples
            ):
                raise RuntimeError("Speech synthesis failed")
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wav:
                wav.setparams((1, 2, rate, 0, "NONE", ""))
                wav.writeframes(samples)
            sounds[phrase] = buf.getvalue()
    finally:
        lib.espeak_Terminate()
    return sounds
