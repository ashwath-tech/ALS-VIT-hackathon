from io import StringIO
import importlib.util
import json
from pathlib import Path
from queue import SimpleQueue
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from continuum.aac import __main__ as app, demo
from continuum.aac.gaze import Gaze


class HackathonTests(unittest.TestCase):
    def test_launch_arms_all_demo_inputs(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "ROOT", Path(tmp)), (
            patch.dict("os.environ", {"CONTINUUM_NTFY_TOPIC": ""})
        ), patch.object(app.tk, "Tk") as tk_root, patch.object(app, "Monitor") as monitor, (
            patch.object(app, "Board")
        ) as board, patch.object(demo, "DemoControls") as controls, (
            patch("sys.argv", ["run_aac.py", "--hackathon"])
        ):
            app.main()
            tk_root.return_value.attributes.assert_called_once_with("-fullscreen", True)
            monitor.assert_called_once_with("generic")
            self.assertTrue(board.call_args.args[2])
            journal = board.call_args.kwargs["journal"]
            self.addCleanup(journal.close)
            self.assertTrue(journal.demo and journal.remote)
            controls.assert_called_once_with(board.return_value, board.call_args.kwargs["provider"].topic)

    def test_mode_round_trip_preserves_verified_worker(self):
        with patch.object(app.tk, "Canvas"), patch.object(app.Board, "prepare"):
            board = app.Board(MagicMock(), enable_gaze=True)
        self.addCleanup(board.close)
        board.focused = True
        board.switch("Eyes")
        original = MagicMock(token=board.c.token, eyes=True, done=False)
        board.source = original
        board.gaze = Gaze(board.size)
        board.gaze.phase = "Ready"

        def pause(verified):
            original.pausing = original.paused = True
            original.verified = verified

        def resume(token):
            original.token = token
            original.pausing = original.paused = False
            return True

        original.pause.side_effect = pause
        original.resume.side_effect = resume
        with patch.object(app, "Source") as new_source:
            board.switch("Buttons")
            board.update_input(board.start_at + 1)
            self.assertIs(board.parked, original)
            self.assertTrue(board.c.ready)
            board.switch("Voice")
            board.update_input(board.start_at + 1)
            voice = new_source.return_value
            voice.eyes = False
            voice.done = True
            voice.digit = None
            board.switch("Eyes")
            board.update_input(board.start_at + 1)
            self.assertIs(board.source, original)
            self.assertEqual(board.gaze.phase, "Neutral")
            self.assertFalse(board.c.ready)
            new_source.assert_called_once()

    def test_camera_retry_keeps_native_engine(self):
        path = Path(__file__).resolve().parents[1] / "eye-gaze/worker.py"
        spec = importlib.util.spec_from_file_location("test_gaze_worker", path)
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        commands, output = SimpleQueue(), StringIO()
        reads = iter([(True, 1), (False, None), *([(True, 1)] * 20), (True, 2)])

        def read():
            ok, frame = next(reads)
            if frame == 2:
                commands.put(b"")
            return ok, frame

        camera = MagicMock(read=read)
        engine = SimpleNamespace(step=MagicMock(return_value=([560, 350], False, [0, 0])))
        factory = MagicMock(return_value=camera)
        with patch.object(worker.time, "sleep"):
            worker.capture(engine, factory, commands, output, "demo", (1120, 700))
        states = [json.loads(line)["state"] for line in output.getvalue().splitlines()]
        self.assertEqual(states, ["tracking", *(["lost"] * 21), "tracking"])
        self.assertEqual(factory.call_count, 2)
        self.assertEqual(engine.step.call_count, 22)

    def test_saved_key_scoped_to_report_worker(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(demo, "ROOT", Path(tmp)), (
            patch.dict("os.environ", {"GEMINI_API_KEY": ""})
        ):
            envfile = Path(tmp) / ".env.gemini"
            envfile.write_text("UNRELATED=value\nGEMINI_API_KEY=fixture-key\n", encoding="utf-8")
            env = demo.report_env()
            self.assertEqual(env["GEMINI_API_KEY"], "fixture-key")
            self.assertNotIn("UNRELATED", env)
