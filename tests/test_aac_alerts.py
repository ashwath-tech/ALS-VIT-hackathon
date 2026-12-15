import json
from pathlib import Path
from queue import SimpleQueue
import tempfile
import unittest
from unittest.mock import patch

from continuum.alerts import Journal
from continuum.notify import Delivery, MockNotifier, NtfyNotifier


class JournalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "demo.db"
        self.t = 0
        self.open()
        self.provider = MockNotifier()
        self.delivery = Delivery(
            self.path, self.provider, SimpleQueue(), lambda: self.t
        )

    def open(self):
        self.j = Journal(
            self.path, demo=True, remote=True, wall=lambda: self.t, clock=lambda: self.t
        )
        self.addCleanup(self.j.close)

    def test_decline_and_activities(self):
        for digit in (2, 3, 4):
            self.j.select(digit, "Eyes")
        self.j.cue("Voice", score=0.83)
        self.assertIsNone(self.j.cue("Eyes"))
        self.assertEqual(self.j.select(2, "Buttons"), "PROMPT_DECLINED")
        self.assertFalse(self.delivery.once(self.j.db))
        rows = self.j.db.execute("SELECT detail FROM events").fetchall()
        self.assertEqual(len(rows), 5)
        self.assertEqual(json.loads(rows[3][0])["score"], 0.83)

    def test_extension_timeout_restart(self):
        self.j.cue("Eyes")
        self.t = 29
        self.j.select(4, "Buttons")
        self.assertIsNone(self.j.select(4, "Voice"))
        self.assertEqual(self.j.remaining(), 31)
        self.j.close()
        self.t = 60
        self.open()
        self.assertEqual(self.j.select(2, "Eyes"), "CONFIRMATION_TIMEOUT")
        self.assertIsNone(self.j.expire("Eyes"))
        self.assertTrue(self.delivery.once(self.j.db))
        self.assertFalse(self.delivery.once(self.j.db))

    def test_response_and_immediate_help(self):
        for digit in (1, 3):
            self.j.cue("Buttons")
            self.j.select(digit, "Eyes")
        self.j.select(1, "Voice")
        self.j.cue("Eyes")
        self.j.select(1, "Eyes", emergency=True)
        while self.delivery.once(self.j.db):
            pass
        self.assertCountEqual(
            self.provider.calls,
            [
                "DISTRESS_CONFIRMED",
                "DISTRESS_UNSURE",
                "PATIENT_HELP_REQUEST",
                "PATIENT_HELP_REQUEST",
            ],
        )

    def test_retry_and_crash(self):
        self.provider.result = "retry"
        self.j.select(1, "Eyes")
        for self.t in (0, 2, 8):
            self.assertTrue(self.delivery.once(self.j.db))
            self.assertFalse(self.delivery.once(self.j.db))
        self.assertEqual(
            self.j.db.execute("SELECT status FROM outbox").fetchone()[0], "failed"
        )
        self.j.select(1, "Buttons")
        self.j.db.execute("UPDATE outbox SET status='sending' WHERE status='pending'")
        self.delivery.recover(self.j.db)
        self.assertFalse(self.delivery.once(self.j.db))
        self.assertEqual(len(self.provider.calls), 3)

    def test_local_isolation(self):
        with self.assertRaises(ValueError):
            Journal(self.path, remote=True)
        j = Journal(self.path.parent / "local.db")
        self.addCleanup(j.close)
        j.select(1, "Voice")
        self.assertFalse(self.delivery.once(j.db))

    @patch("continuum.notify.http.client.HTTPSConnection")
    def test_ntfy_transport(self, conn):
        with self.assertRaises(ValueError):
            NtfyNotifier("public")
        notifier = NtfyNotifier("a" * 32)
        client = conn.return_value
        client.connect.side_effect = OSError()
        self.assertEqual(notifier.send("PATIENT_HELP_REQUEST"), "retry")
        client.connect.side_effect = None
        for status, expected in (
            (200, "submitted"),
            (429, "retry"),
            (403, "failed"),
            (502, "unknown"),
        ):
            client.getresponse.return_value.status = status
            self.assertEqual(notifier.send("CONFIRMATION_TIMEOUT"), expected)
        client.getresponse.side_effect = TimeoutError()
        self.assertEqual(notifier.send("DISTRESS_CONFIRMED"), "unknown")
        self.assertEqual(client.request.call_args.args[2], b"Demo check-in requested.")


class BoardFlow(unittest.TestCase):
    def setUp(self):
        from unittest.mock import MagicMock
        from continuum.aac.__main__ import Board

        self.t = 0
        self.j = Journal(
            ":memory:", demo=True, clock=lambda: self.t, wall=lambda: self.t
        )
        with patch("continuum.aac.__main__.tk.Canvas"), patch.object(Board, "prepare"):
            self.board = Board(MagicMock(), journal=self.j)
        self.addCleanup(self.board.close)
        self.board.focused = True

    def commit(self, digit):
        c = self.board.c
        c.ready = True
        self.board.commit(c.token, digit)

    def test_modes_and_emergency(self):
        b = self.board
        for mode in ("Buttons", "Eyes", "Voice"):
            b.switch(mode)
            self.commit(2)
            old = b.c.token
            b.request_help_prompt(simulated=True)
            b.commit(old, 1)
            self.assertIsNotNone(self.j.prompt)
            self.commit(2)
            self.assertIsNone(self.j.prompt)
            self.assertEqual(b.c.last["id"], 2)
            self.commit(1)
        b.request_help_prompt(simulated=True)
        b.commit(b.c.token, 1, emergency=True)
        self.assertIsNone(self.j.prompt)
        self.assertEqual(
            self.j.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0], 4
        )
        b.poll_alerts(1)
        b.root.bell.assert_called()

    def test_countdown_and_menu(self):
        from continuum.aac.__main__ import MENU

        b = self.board
        b.switch("Buttons", MENU)
        b.request_help_prompt(simulated=True)
        self.assertIsNone(b.menu)
        self.commit(4)
        self.assertEqual(self.j.remaining(), 60)
        b.switch("Voice")
        self.t = 40
        b.poll_alerts(40)
        self.assertIsNotNone(self.j.prompt)
        b.focused = False
        self.t = 61
        b.poll_alerts(61)
        self.assertIsNone(self.j.prompt)
        self.assertEqual(b.menu, MENU)
        self.assertIn("Local alert", b.alert)

    def test_render_prompt_and_keys(self):
        from types import SimpleNamespace

        b = self.board
        b.canvas.winfo_width.return_value = 1120
        b.canvas.winfo_height.return_value = 700
        b.canvas.winfo_rootx.return_value = b.canvas.winfo_rooty.return_value = 0
        with patch("continuum.aac.desktop.WINDOWS", False), patch(
            "continuum.aac.desktop.dpi", return_value=96
        ):
            b.press(SimpleNamespace(keysym="F9", state=0))
            b.tick()
            labels = [
                call.kwargs["text"] for call in b.canvas.create_text.call_args_list
            ]
            self.assertIn("Do you need help?   Alert in 30s", labels)
            for text in ("Yes", "No", "Unsure", "More time"):
                self.assertIn(text, labels)
            b.press(SimpleNamespace(keysym="F12", state=0))
            self.assertIsNone(self.j.prompt)
            self.assertEqual(b.c.last["id"], 1)

    def test_prompt_keeps_verified_gaze_camera(self):
        from threading import Lock
        from unittest.mock import MagicMock
        from continuum.aac.gaze import Gaze

        b = self.board
        b.switch("Eyes")
        b.source = MagicMock(token=b.c.token, done=False, lock=Lock())
        b.gaze = Gaze(b.size)
        b.gaze.phase = "Ready"
        b.gaze.candidate = 2
        b.gaze.progress = 0.9
        old_token = b.c.token
        b.request_help_prompt(simulated=True)

        b.source.pause.assert_not_called()
        self.assertEqual(b.source.token, b.c.token)
        self.assertNotEqual(old_token, b.c.token)
        self.assertEqual(b.gaze.phase, "Neutral")
        self.assertEqual(b.gaze.progress, 0)
        self.assertFalse(b.c.ready)
        b.commit(old_token, 1)
        self.assertIsNotNone(self.j.prompt)
        self.commit(2)
        self.assertIsNone(self.j.prompt)
        self.assertEqual(b.gaze.phase, "Neutral")
        b.source.pause.assert_not_called()

    def test_xgboost_policy_to_prompt(self):
        from unittest.mock import patch
        from continuum.aac.monitor import Monitor

        with patch("continuum.aac.monitor.subprocess.Popen"), patch(
            "continuum.aac.monitor.Thread"
        ):
            monitor = Monitor("generic")
        b = self.board
        b.monitor = monitor
        monitor.results.put(("ready", 0.47, "fixture-schema"))
        for step in range(16):
            stamp = 1 + step / 10
            monitor.results.put((0, stamp, 0.9))
            b.poll_alerts(stamp)
            if step < 15:
                self.assertIsNone(self.j.prompt)
        self.assertIsNotNone(self.j.prompt)
        detail = json.loads(
            self.j.db.execute("SELECT detail FROM events").fetchone()[0]
        )
        self.assertEqual(detail["score"], 0.9)
        self.assertEqual(detail["threshold"], 0.47)


class WorkerChecks(unittest.TestCase):
    def test_subprocess_submission_with_blocked_network(self):
        """Use a real publisher process and SQLite, replacing HTTPS before startup."""
        import subprocess
        from continuum.aac.inputs import DemoPublisher

        script = """
import sys
def offline(event, args):
    if event.startswith("socket."):
        raise AssertionError("No network in tests")
sys.addaudithook(offline)
import http.client, runpy
from unittest.mock import MagicMock
http.client.HTTPSConnection = MagicMock()
http.client.HTTPSConnection.return_value.getresponse.return_value.status = 200
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
        launch = subprocess.Popen

        def mock_transport(args, **kwargs):
            return launch([*args[:2], "-c", script, *args[2:]], **kwargs)

        with tempfile.TemporaryDirectory() as folder:
            j = Journal(Path(folder) / "alerts.db", demo=True, remote=True)
            events = SimpleQueue()
            with patch("continuum.aac.inputs.subprocess.Popen", mock_transport):
                publisher = DemoPublisher(j.path, "e" * 32, events)
            try:
                j.select(1, "Voice")
                self.assertEqual(events.get(timeout=5), "submitted")
                self.assertEqual(
                    j.db.execute("SELECT status FROM outbox").fetchone()[0], "submitted"
                )
            finally:
                publisher.close()
                j.close()
            self.assertEqual(publisher.process.returncode, 0)

    def test_camera_handoff(self):
        from unittest.mock import MagicMock
        from continuum.aac.__main__ import Board

        with patch("continuum.aac.__main__.tk.Canvas"), patch.object(Board, "prepare"):
            b = Board(MagicMock(), monitor=MagicMock())
        self.addCleanup(b.close)
        b.focused = True
        b.monitor.failed = False
        with patch("continuum.aac.__main__.Source") as source:
            b.update_input(1)
            old = b.face_source
            old.done = False
            self.assertEqual(source.call_count, 1)
            b.switch("Eyes")
            b.start_at = 0
            b.update_input(2)
            old.kill.assert_called_once()
            self.assertEqual(source.call_count, 1)
            old.done = True
            b.update_input(3)
            self.assertEqual(source.call_count, 2)
            self.assertIsNone(b.face_source)
            self.assertIs(source.call_args.kwargs["monitor"], b.monitor)

    def test_shared_observation_pipe(self):
        import subprocess
        from unittest.mock import Mock
        from continuum.aac.inputs import Source
        import time

        launch = subprocess.Popen

        def fake_engine(args, **kwargs):
            self.assertEqual(args[-1], "--share")
            packet = dict(
                session=args[3],
                seq=1,
                time=2.0,
                size=[800, 600],
                state="tracking",
                point=[1, 2],
                target=None,
                features=["schema", [0.5] * 51],
            )
            import sys

            return launch(
                [sys.executable, "-I", "-c", f"print({json.dumps(packet)!r})"], **kwargs
            )

        monitor = Mock()
        with patch("continuum.aac.inputs.subprocess.Popen", fake_engine):
            source = Source(("Eyes", 1, 1), (800, 600), 0, monitor=monitor)
        deadline = time.monotonic() + 4
        while not source.done and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(source.done)
        monitor.feed.assert_called_once_with(2.0, ["schema", [0.5] * 51])
        self.assertEqual(source.take()[0][2], "tracking")


class TopicTests(unittest.TestCase):
    def test_topic_is_stable_and_backwards_compatible(self):
        from continuum.notify import demo_topic

        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "testing/topic.txt"
            with self.assertRaises(ValueError):
                demo_topic(path)
            saved = demo_topic(path, create=True)
            self.assertRegex(saved, r"^aac(-[a-z0-9]{4}){4}$")
            self.assertEqual(demo_topic(path, create=True), saved)
            self.assertEqual(demo_topic(path, "a" * 40), "a" * 40)
            self.assertEqual(demo_topic(path), saved)
            for invalid in ("aac", "aac-1234", "a" * 40 + "/test", "a" * 40 + "\n"):
                with self.assertRaises(ValueError):
                    demo_topic(path, invalid)

    def test_status_is_local_and_topic_scoped(self):
        from continuum.aac import __main__ as app
        from contextlib import redirect_stdout
        from hashlib import sha256
        from io import StringIO

        with tempfile.TemporaryDirectory() as tmp, patch.object(app, "ROOT", Path(tmp)), \
                patch.dict("os.environ", {"CONTINUUM_NTFY_TOPIC": ""}), \
                patch.object(app, "DemoPublisher") as publisher:
            def run(option):
                out = StringIO()
                with patch("sys.argv", ["run_aac.py", option]), redirect_stdout(out):
                    app.main()
                return out.getvalue().strip()

            topic = run("--ntfy-topic")
            self.assertIn("No alerts", run("--ntfy-status"))
            db = Path(tmp) / "data/testing" / ("demo-" + sha256(topic.encode()).hexdigest() + ".db")
            j = Journal(db, demo=True, remote=True)
            j.select(1, "Buttons")
            Delivery(db, MockNotifier(), SimpleQueue()).once(j.db)
            j.close()
            status = run("--ntfy-status")
            self.assertIn("PATIENT_HELP_REQUEST | submitted | 1", status)
            self.assertNotIn(topic, status)
            publisher.assert_not_called()
