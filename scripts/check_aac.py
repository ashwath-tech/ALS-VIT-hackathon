"""Desktop acceptance smoke, real Tk and subprocess pipes, no sensors or speakers."""

import subprocess
import sys
import time
import tkinter as tk
from unittest.mock import patch

from continuum.aac.__main__ import Board
from continuum.aac.board import MODES
from continuum.aac.desktop import SYMBOLS, WINDOWS
from continuum.aac.inputs import GAZE, Source


def wait(root, seconds):
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        root.update()
        time.sleep(0.005)


def pipes():
    before = time.perf_counter()
    sample = float(
        subprocess.check_output(
            [GAZE, "-I", "-c", "import time; print(time.perf_counter())"]
        )
    )
    assert before <= sample <= time.perf_counter()
    print("Cross-runtime clock OK")
    for code, expected in [
        ("print(2)", 2),
        ("print(12)", None),
        ("print(2);sys.exit(1)", None),
        ("print(2);print(3)", None),
        ("print(2);time.sleep(20)", None),
    ]:
        real = subprocess.Popen

        def launch(args, real=real, code=code, **kw):
            return real(
                [
                    sys.executable,
                    "-I",
                    "-c",
                    "import sys,time;print('AAC_READY',file=sys.stderr);" + code,
                ],
                **kw,
            )

        with patch("continuum.aac.inputs.subprocess.Popen", launch):
            source = Source(("Voice", 1, 1), (900, 600), 0)
            if "sleep" in code:
                source.stop()
                source.kill()
            deadline = time.perf_counter() + 2
            while not source.done and time.perf_counter() < deadline:
                time.sleep(0.01)
            assert source.done and source.digit == expected
    print("Speech pipe rejection and bounded stop OK")


def water(board, root, key, played):
    """Drive the production pipe reader and UI with synthetic sensor children."""
    popen = subprocess.Popen

    def fixture(args, **kwargs):
        if args[0] == GAZE:
            script = """
import sys, time, importlib.util
from types import SimpleNamespace
sys.argv = sys.argv[1:]
spec = importlib.util.spec_from_file_location("worker",sys.argv[0])
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
frames = iter([-1] + [d for d in [0,1,2,3,4,0,2] for _ in range(29)])
class Camera:
    active = False
    def __init__(self,*args):
        assert not Camera.active
        Camera.active = True
    def read(self):
        time.sleep(.05)
        return True, 1
    def release(self):
        Camera.active = False

class Engine:
    finder = SimpleNamespace(face_landmarker=SimpleNamespace(close=lambda:None))
    def step(self,frame,w,h):
        digit = next(frames,0)
        points = [(w/2,h/2),(w/4,h/4),(3*w/4,h/4),(w/4,3*h/4),(3*w/4,3*h/4)]
        return points[digit],digit<0,points[1]

sys.modules["cv2"] = SimpleNamespace(VideoCapture=Camera,CAP_DSHOW=700,CAP_ANY=0)
worker.tracker = Engine
worker.run(sys.stdout)
"""
            return popen([GAZE, "-I", "-c", script, *args[2:]], **kwargs)
        if "--mic" not in args:
            script = """
import sys
for line in ("AAC_MIC 2 Realtek", "AAC_READY", "AAC_HEARD", "AAC_REPEAT"):
    print(line,file=sys.stderr,flush=True)
sys.stdin.read()
"""
        else:
            assert args[-1] == "2"
            script = "import sys; print('AAC_READY',file=sys.stderr);print(2)"
        return popen([sys.executable, "-I", "-c", script], **kwargs)

    played.clear()
    board.enable_gaze = True
    with (
        patch("continuum.aac.inputs.subprocess.Popen", fixture),
        patch("continuum.aac.gaze.random.sample", return_value=list(range(5))),
    ):
        key(112)
        wait(root, 0.5)
        original = board.source
        key(112)
        assert original is not None and board.source is original
        deadline = time.perf_counter() + 16
        while not played and time.perf_counter() < deadline:
            wait(root, 0.03)
        assert len(played) == 1 and board.c.last["id"] == 2, board.status
        key(113)
        wait(root, 0.6)
        assert board.parked is original and original.paused and original.verified
        key(50)
        assert len(played) == 2
        key(114)
        deadline = time.perf_counter() + 2
        while "Missed" not in board.status and time.perf_counter() < deadline:
            wait(root, 0.03)
        assert board.source.mic_name == "Realtek" and "Missed" in board.status, (
            board.source.mic_name,
            board.status,
            board.source.feedback,
        )
        assert len(played) == 2
        key(117)
        deadline = time.perf_counter() + 2
        while len(played) < 3 and time.perf_counter() < deadline:
            wait(root, 0.03)
        key(113)
        assert played == [len(board.sounds["I would like water."])] * 3, played
        print("Water once per mode, synthetic inputs, real pipes and UI")
        key(112)
        wait(root, 0.55)
        assert board.source is original and board.gaze.phase == "Neutral"
        assert not board.c.ready
        wait(root, 1.2)
        assert board.gaze.phase == "Ready" and len(played) == 3
        key(112)
        assert board.source is original and board.gaze.phase == "Ready"
        key(119)
        wait(root, 0.4)
        assert board.parked is original
        key(119)
        wait(root, 0.55)
        assert board.source is original and board.gaze.phase == "Neutral"
        root.event_generate("<FocusOut>")
        wait(root, 0.35)
        assert board.parked is original and not board.c.ready
        root.event_generate("<FocusIn>")
        wait(root, 0.5)
        assert board.source is original and board.gaze.phase == "Neutral"
        key(116)
        wait(root, 0.7)
        assert original.done and board.source is not original
        assert board.gaze.phase == "Calibrating"
        print("F1 preserved calibration, resume required centre, F5 started fresh")
        replacement = board.source
        key(113)
        wait(root, 0.35)
        assert board.parked is replacement
        root.geometry("960x600")
        wait(root, 0.4)
        assert board.parked is None and replacement.done
        key(112)
        wait(root, 0.6)
        key(113)
        wait(root, 0.4)
        assert board.parked is not None
        print("Focus preserved session, resize discarded it")


def ui():
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args)
    board = Board(root)
    played = []

    def key(k, release=True):
        symbol = next(symbol for symbol, code in SYMBOLS.items() if code == k)
        event = (
            {"keycode": k}
            if WINDOWS
            else {"keysym": symbol, "state": 16 if symbol.startswith("KP_") else 0}
        )
        root.event_generate("<KeyPress>", **event)
        if release:
            root.event_generate("<KeyRelease>", **event)
        wait(root, 0.09)

    with (
        patch("continuum.aac.__main__.play_wav", lambda data: played.append(len(data))),
        patch("continuum.aac.__main__.Source", side_effect=OSError) as unavailable,
    ):
        root.focus_force()
        wait(root, 0.7)
        assert board.c.ready and board.sounds
        key(50, False)
        key(50)
        assert len(played) == 1 and board.c.last["id"] == 2
        key(100)
        assert board.c.last["id"] == 4
        key(119)
        key(49)
        wait(root, 0.25)
        assert board.failed and board.c.mode == "Eyes"
        assert board.c.last["id"] == 4
        key(123)
        assert board.c.last["id"] == 1
        for mode in (114, 113, 112, 113, 114, 112, 114, 113):
            key(mode)
            wait(root, 0.22)
            assert board.c.mode == MODES[mode - 112]
            assert board.c.last["id"] == 1
        assert board.c.ready
        key(51)
        assert board.c.last["id"] == 3
        assert len(played) == 4, played
        assert not errors, errors
        print("Desktop UI input, fallback, four local WAVs (bytes)", played)
        unavailable.side_effect = Source
        water(board, root, key, played)
        assert not errors, errors
        paused = board.parked
        board.close()
        assert paused.process.poll() is not None
        print("Paused worker exited with the window")


if __name__ == "__main__":
    pipes()
    ui()
