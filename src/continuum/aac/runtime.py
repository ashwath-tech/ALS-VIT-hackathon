"""Paths shared by the offline launcher, setup and worker."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WINDOWS = sys.platform == "win32"
SYSTEM = "windows" if WINDOWS else "linux"
MODEL = ROOT / "artifacts/face_landmarker.task"
MODEL_SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"


def interpreter(name):
    return ROOT / f".venv-{name}" / ("Scripts/python.exe" if WINDOWS else "bin/python")
