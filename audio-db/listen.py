"""Emit one digit for a sustained microphone level."""

import argparse
from collections import deque
import math
from pathlib import Path
from statistics import median
import sys

import numpy as np

from calibration import Calibration

PROFILE = Path(__file__).resolve().parents[1] / "data/audio-db/calibration.json"
WINDOW_MS = 50
MAX_GAP_MS = 150
CLIPPED_FRACTION = 0.05


def read_level(stream, frames, *, calibrating=False):
    samples, overflow = stream.read(frames)
    if overflow or len(samples) != frames:
        raise RuntimeError("Microphone input interrupted. Please retry.")
    if not np.isfinite(samples).all():
        raise RuntimeError("Invalid microphone samples")
    # Isolated peaks are common. Discard only heavily saturated calibration windows.
    if calibrating and np.count_nonzero(np.abs(samples) >= 0.999) >= samples.size * CLIPPED_FRACTION:
        return None
    rms = math.sqrt(np.mean(np.square(samples), dtype=np.float64))
    return 20 * math.log10(max(rms, 1e-6))


def calibration_windows(stream, frames):
    clipped = 0
    for _ in range(15000 // WINDOW_MS):
        level = read_level(stream, frames, calibrating=True)
        if level is None:
            clipped += 1
            if clipped == 4:
                print("Mic saturated. Ease off slightly and keep holding this level.", file=sys.stderr)
        else:
            clipped = 0
        yield level


def wait_for_pause(stream, frames, gate):
    quiet_ms = 0
    for _ in range(15000 // WINDOW_MS):
        if read_level(stream, frames) < gate:
            quiet_ms += WINDOW_MS
            if quiet_ms >= 400:
                return
        else:
            quiet_ms = 0
    raise ValueError("No quiet pause detected. Check room noise and microphone gain.")


def guided_capture(stream, frames, gate):
    samples = []
    for digit, prompt in enumerate(("soft", "medium-soft", "medium-loud", "loudest comfortable"), 1):
        print(f"Level {digit}: hold a {prompt} sound for 1.5 seconds.", file=sys.stderr)
        group = []
        gap = 0
        for index, level in enumerate(calibration_windows(stream, frames)):
            if level is not None and level >= gate:
                group.append(level)
                gap = 0
            else:
                gap += WINDOW_MS
                if gap > MAX_GAP_MS:
                    group.clear()
            if level is not None and index % 10 == 0:
                print(f"Mic {level:.1f} dBFS | gate {gate:.1f} | held {len(group)*WINDOW_MS/1000:.1f}s",
                      file=sys.stderr)
            if len(group) * WINDOW_MS >= 1500:
                break
        else:
            raise ValueError(f"Level {digit} needs a steady sound above room noise without sustained clipping.")
        samples.append(group)
        print(f"Level {digit} measured {median(group):.1f} dBFS. Pause now.", file=sys.stderr)
        if digit < 4:
            wait_for_pause(stream, frames, gate)
    return Calibration.guided(gate, samples)


def calibrate(stream, frames, debug=False, guided=False):
    print("Stay quiet for 2 seconds while I measure room noise.", file=sys.stderr)
    quiet = []
    for level in calibration_windows(stream, frames):
        if level is not None:
            quiet.append(level)
        if len(quiet) * WINDOW_MS >= 2000:
            break
    else:
        raise ValueError("Could not measure room noise. Check microphone gain.")
    gate = Calibration.noise_gate(quiet)
    if guided:
        return guided_capture(stream, frames, gate)
    print("Set level 4 now. Hold your loudest comfortable sound for 3 seconds.",
          file=sys.stderr)
    # Start timing on sound onset. A short noise or a pause can fall out of the window.
    loud = deque(maxlen=3000 // WINDOW_MS)
    peak = -120.0
    best_range = None
    clipped_windows = 0
    for index, level in enumerate(calibration_windows(stream, frames)):
        if level is None:
            clipped_windows += 1
            if loud:
                loud.append(None)
            continue
        peak = max(peak, level)
        if level >= gate or loud:
            loud.append(level)
        active = [sample for sample in loud if sample is not None and sample >= gate]
        if debug and index % 5 == 0:
            print(f"Mic {level:.1f} dBFS | gate {gate:.1f} | "
                  f"active {len(active) * WINDOW_MS / 1000:.2f}s in last 3s",
                  file=sys.stderr)
        if len(loud) == loud.maxlen and len(active) >= 0.7 * len(loud):
            span = float(np.percentile(active, 90)) - gate
            if span >= 12:
                return Calibration.measure(quiet, active)
            if best_range is None or span > best_range:
                best_range = span
                print(f"Measured {span:.1f} dB of the required 12 dB. "
                      "Try moving the microphone closer.", file=sys.stderr)
    if best_range is not None:
        raise ValueError(f"Best range was {best_range:.1f} dB. Retry in a quieter spot.")
    if clipped_windows >= 2000 // WINDOW_MS:
        raise ValueError("Sustained clipping prevented calibration. Try lower microphone gain.")
    raise ValueError(f"Peak {peak:.1f} dBFS, gate {gate:.1f} dBFS. "
                     "Check the input device and hold a steady sound after the level 4 prompt.")


def listen(stream, frames, profile, seconds, debug=False):
    target_ms = seconds * 1000
    levels = []
    gap_ms = 0
    while True:
        level = read_level(stream, frames)
        if level >= profile.gate:
            levels.append(level)
            gap_ms = 0
        else:
            gap_ms += WINDOW_MS
            if gap_ms > MAX_GAP_MS:
                levels.clear()
        held_ms = len(levels) * WINDOW_MS
        if debug:
            estimate = profile.digit(median(levels)) if levels else "-"
            print(f"{level:6.1f} dBFS | level {estimate} | {held_ms / 1000:.2f}/{seconds:g}s",
                  file=sys.stderr)
        if held_ms >= target_ms:
            return profile.digit(median(levels))


def check_mic(stream, frames):
    print("Stay quiet for 2 seconds.", file=sys.stderr)
    quiet = [read_level(stream, frames) for _ in range(2000 // WINDOW_MS)]
    gate = Calibration.noise_gate(quiet)
    print(f"Room median {median(quiet):.1f} dBFS | gate {gate:.1f} dBFS", file=sys.stderr)
    print("Speak or hum comfortably now for 5 seconds.", file=sys.stderr)
    levels = []
    for index in range(5000 // WINDOW_MS):
        levels.append(read_level(stream, frames))
        if (index + 1) % 5 == 0:
            print(f"Mic {median(levels[-5:]):.1f} dBFS", file=sys.stderr)
    high = float(np.percentile(levels, 90))
    print(f"Upper level {high:.1f} dBFS | {high - gate:+.1f} dB relative to gate "
          "(calibration needs +12 dB)", file=sys.stderr)
    if high < gate:
        print("Very little input above background. Check mute and try --list-devices.", file=sys.stderr)


def run(args, audio, path=PROFILE):
    device = getattr(args, "device", None)
    info = audio.query_devices(device, kind="input")
    if device is not None:
        path = path.with_name(f"calibration-{device}.json")
    rate = int(info["default_samplerate"])
    frames = round(rate * WINDOW_MS / 1000)
    if args.debug or getattr(args, "check_mic", False):
        print(f"Input: {info.get('name', 'default')} at {rate} Hz", file=sys.stderr)
    with audio.InputStream(device=device, samplerate=rate, blocksize=frames,
                           channels=1, dtype="float32") as stream:
        if getattr(args, "check_mic", False):
            check_mic(stream, frames)
            return
        guided = getattr(args, "guided", False)
        profile = None if guided or args.calibrate or not path.exists() else Calibration.load(path)
        if profile is None:
            profile = calibrate(stream, frames, args.debug, guided)
            print("Pause until the listening prompt.", file=sys.stderr)
            wait_for_pause(stream, frames, profile.gate)
            profile.save(path)
            print("Calibration saved.", file=sys.stderr)
        if args.debug:
            starts = (profile.gate, *profile.boundaries)
            print("Band starts (dBFS):", *(f"{x:.1f}" for x in starts), file=sys.stderr)
        print(f"Listening. Hold one sound for {args.seconds:g} seconds.", file=sys.stderr)
        digit = listen(stream, frames, profile, args.seconds, args.debug)
    print(digit, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=1.5, help="Required hold duration in seconds")
    parser.add_argument("--calibrate", action="store_true", help="Remeasure your loudness range")
    parser.add_argument("--debug", action="store_true", help="Show levels and hold progress on stderr")
    parser.add_argument("--device", type=int, help="Microphone index from --list-devices")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--guided", action="store_true", help="Learn four individual loudness levels")
    actions.add_argument("--list-devices", action="store_true", help="List microphone indices")
    actions.add_argument("--check-mic", action="store_true", help="Compare room and voice levels only")
    args = parser.parse_args()
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("--seconds must be positive and finite")
    try:
        import sounddevice as audio
        try:
            if args.list_devices:
                inputs = [(i, d["name"]) for i, d in enumerate(audio.query_devices())
                          if d["max_input_channels"] > 0]
                if not inputs:
                    raise RuntimeError("No microphone input devices found")
                for index, name in inputs:
                    print(f"{index}  {name}", file=sys.stderr)
                return 0
            run(args, audio)
        except audio.PortAudioError as error:
            raise RuntimeError(f"Microphone unavailable: {error}") from error
    except KeyboardInterrupt:
        return 130
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"Audio input stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
