"""Prepare the Windows or Fedora x86-64 AAC environments. No runtime downloads."""

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from continuum.aac.runtime import (
    MODEL,
    MODEL_SHA256,
    ROOT,
    SYSTEM,
    WINDOWS,
    interpreter,
)

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)


def run(*args):
    subprocess.run(args, check=True, cwd=ROOT)


def environment(name, version, offline):
    python = interpreter(name)
    folder = ROOT / f".venv-{name}"
    if not python.is_file():
        if folder.exists():
            sys.exit(
                f"{folder} is incomplete or belongs to another OS. Use a clean checkout."
            )
        command = [shutil.which("python" + version)]
        if not WINDOWS and shutil.which("uv"):
            # Managed CPython includes Tk even on Fedora versions with a newer system Python.
            if not offline:
                run("uv", "python", "install", version, "--no-bin")
            command = [
                subprocess.check_output(
                    ["uv", "python", "find", "--offline", "--managed-python", version],
                    text=True,
                ).strip()
            ]
        elif sys.version_info[:2] == tuple(map(int, version.split("."))):
            command = [sys.executable]
        elif WINDOWS and shutil.which("py"):
            command = ["py", "-" + version]
        elif not command[0]:
            sys.exit(f"Install Python {version} or uv first. See AAC_SETUP.md.")
        run(*command, "-m", "venv", folder)
    run(
        python,
        "-I",
        "-c",
        f"import sys; assert sys.version_info[:2] == ({version.replace('.', ',')})",
    )
    return python


def packages(name, python, directory, offline):
    lock = ROOT / directory / (SYSTEM + ".lock")
    wheels = ROOT / "artifacts" / f"{SYSTEM}-{'gaze' if name == 'gaze' else 'audio'}"
    if WINDOWS and offline and not wheels.exists():
        wheels = ROOT / "artifacts" / ("wheels" if name == "gaze" else "audio")
    pip = [python, "-I", "-m", "pip", "--disable-pip-version-check"]
    options = ["--only-binary=:all:", "--require-hashes", "-r", lock]
    if not offline:
        run(*pip, "download", "--dest", wheels, *options)
    run(*pip, "install", "--no-index", "--find-links", wheels, *options)
    run(*pip, "check")


def model(offline):
    if MODEL.exists():
        if hashlib.sha256(MODEL.read_bytes()).hexdigest() != MODEL_SHA256:
            sys.exit(f"Checksum mismatch. Move {MODEL} aside and rerun setup.")
        return
    if offline:
        sys.exit(f"Missing offline model at {MODEL}")
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    with urlopen(MODEL_URL, timeout=60) as response:
        data = response.read(10_000_000)
    if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        sys.exit("Downloaded Face Landmarker failed checksum verification.")
    with tempfile.NamedTemporaryFile(dir=MODEL.parent, delete=False) as temp:
        temp.write(data)
    os.replace(temp.name, MODEL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use only local Python installations, wheels and model",
    )
    parser.add_argument(
        "--no-gaze", action="store_true", help="Prepare buttons and voice only"
    )
    args = parser.parse_args()
    if sys.platform not in ("win32", "linux") or platform.machine().lower() not in (
        "amd64",
        "x86_64",
    ):
        sys.exit("The supplied locks require x86-64 Windows or Linux.")
    audio = environment("aac", "3.12", args.offline)
    packages("aac", audio, "audio-speech", args.offline)
    run(audio, "-I", "-c", "import tkinter,sounddevice,pocketsphinx,espeakng_loader")
    if not args.no_gaze:
        gaze = environment("gaze", "3.13", args.offline)
        packages("gaze", gaze, "eye-gaze", args.offline)
        model(args.offline)
        run(gaze, "-I", "eye-gaze/worker.py", "--smoke")
    print("Ready. Run python run_aac.py")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Setup failed: {exc}. See AAC_SETUP.md for dependencies.")
