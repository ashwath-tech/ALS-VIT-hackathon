import json
import unittest

from continuum.aac.board import MODES, Controller, hit
from continuum.aac.gaze import Gaze
from continuum.aac.protocol import classify, decode

SIZE = (1280, 720)
POINTS = [(640, 360), (320, 180), (960, 180), (320, 540), (960, 540)]


class Replay(unittest.TestCase):
    def setUp(self):
        self.g = Gaze(SIZE)
        self.i = 0

    def tick(self, digit, n=1):
        outputs = []
        for _ in range(n):
            self.i += 1
            t = self.i / 10
            self.g.watch(t)
            d = self.g.feed(
                (
                    self.i,
                    t,
                    "tracking" if digit is not None else "lost",
                    POINTS[digit] if digit is not None else None,
                ),
                t,
            )
            if d:
                outputs.append(d)
        return outputs

    def arm(self):
        self.tick(0)
        for digit in self.g.prompts[:]:
            self.assertEqual(self.tick(digit, 12), [])
        self.tick(0)
        self.assertEqual(self.g.phase, "Ready")

    def test_repeat(self):
        self.arm()
        for d in range(1, 5):
            self.assertEqual(self.tick(d, 24), [d])
            self.tick(None, 5)
            self.assertFalse(self.tick(d, 15))
            self.tick(0, 5)

    def test_jump_loss_and_watchdog(self):
        self.arm()
        self.tick(2, 10)
        self.assertFalse(self.tick(1, 10))
        self.tick(None)
        self.assertFalse(self.tick(1, 10))
        self.g.watch(self.g.last + 0.251)
        self.assertEqual(self.g.progress, 0)
        self.assertFalse(self.tick(1, 10))
        self.g.feed(
            (self.i + 1, self.g.last + 0.1, "tracking", POINTS[1]), self.g.last + 0.4
        )
        self.assertEqual(self.g.progress, 0)

    def test_recalibration(self):
        self.arm()
        for p in POINTS:
            self.g.feed(
                (self.g.seq + 1, self.g.last + 0.1, "calibrating", p), self.g.last + 0.1
            )
            self.assertEqual(self.g.target, p)
        self.assertFalse(self.tick(2, 16))
        self.assertEqual(self.g.phase, "Verifying")
        self.g.watch(self.g.deadline)
        self.g.watch(self.g.deadline)
        self.assertEqual(self.g.phase, "Failed")

    def test_geometry(self):
        self.assertEqual([hit(SIZE, p) for p in POINTS], list(range(5)))
        for p in [(0, 0), (640, 180), (320, 360), (960, 704)]:
            self.assertFalse(hit(SIZE, p))

    def test_protocol(self):
        for result in [
            (1, 2),
            ([1, 2], 1, [4, 5]),
            (None, None, None),
            ([float("nan"), 2], False, None),
            ([0, -1], False, None),
        ]:
            self.assertEqual(classify(result, SIZE)[0], "lost")
        data = {
            "seq": 1,
            "time": 1,
            "session": "a",
            "size": SIZE,
            "state": "tracking",
            "point": [2, 3],
            "target": None,
        }

        def packet(**updates):
            return json.dumps(data | updates).encode() + b"\n"

        self.assertEqual(decode(packet(), "a", SIZE)[3], [2, 3])
        for line in [
            packet(session="b"),
            packet(size=[4, 5]),
            packet(point=[1281, 2]),
            packet(time=float("inf")),
            packet(seq=True),
            b"x" * 1025,
        ]:
            with self.assertRaises(ValueError):
                decode(line, "a", SIZE)

    def test_modes(self):
        for start in MODES:
            for end in MODES:
                c = Controller()
                c.switch(start)
                old = c.token
                self.assertIsNone(c.try_select(old, 1, 2, True))
                c.ready = True
                self.assertEqual(
                    c.try_select(old, 2, 2, True)["phrase"], "I would like water."
                )
                self.assertIsNone(c.try_select(old, 2, 2, True))
                c.switch(end)
                self.assertIsNone(c.try_select(old, 3, 1, True))
                self.assertEqual(c.last["id"], 2)
                self.assertIsNone(c.try_select(c.token, 1, 2, False))
                self.assertEqual(
                    c.try_select(c.token, 2, 1, True, emergency=True)["id"], 1
                )

    def test_delayed_calibration_and_dropped_frame(self):
        self.arm()
        self.tick(4, 10)
        self.i += 1
        self.assertFalse(self.tick(4, 3))
        self.g.feed(
            (self.i + 1, self.g.last + 0.1, "calibrating", POINTS[2]), self.g.last + 0.5
        )
        self.assertEqual(self.g.phase, "Calibrating")
        self.assertFalse(self.tick(4, 15))

    def test_key_release_and_chords(self):
        from continuum.aac.inputs import Keys

        keys = Keys()
        for k in (49, 97):
            keys.down(k, False, "a", 0)
            self.assertEqual(keys.poll(0.1), ("a", 1))
            keys.down(k, False, "b", 0.2)
            self.assertIsNone(keys.poll(0.4))
            keys.held.remove(k)
        keys.down(50, True, "b", 0.5)
        self.assertIsNone(keys.poll(0.6))
        keys.held.clear()
        keys.down(51, False, "b", 1)
        keys.down(52, False, "b", 1.01)
        self.assertIsNone(keys.poll(1.1))

    def test_blinks_and_ambiguous_faces(self):
        from importlib.util import module_from_spec, spec_from_file_location
        from types import SimpleNamespace as Obj

        from continuum.aac.inputs import ROOT

        spec = spec_from_file_location("worker", ROOT / "eye-gaze/worker.py")
        worker = module_from_spec(spec)
        spec.loader.exec_module(worker)
        landmarks = [Obj(x=0.3, y=0.5)] * 478
        scores = [
            Obj(category_name="eyeBlink" + side, score=0.1)
            for side in ("Left", "Right")
        ]
        result = Obj(face_landmarks=[landmarks], face_blendshapes=[scores])
        self.assertTrue(worker.visible(result))
        scores[1].score = 0.8
        self.assertFalse(worker.visible(result))
        scores[1].score = 0.1
        result.face_landmarks.append(landmarks)
        self.assertFalse(worker.visible(result))

    def test_board_rejects_unknown_actions(self):
        from unittest.mock import Mock

        from continuum.aac.board import load

        revision, tiles = load()
        for change in [
            {"id": 2},
            {"row": 1},
            {"icon": "missing"},
            {"action": "unknown"},
        ]:
            path = Mock()
            path.read_text.return_value = json.dumps(
                {"revision": revision, "tiles": [tiles[0] | change, *tiles[1:]]}
            )
            with self.assertRaises(ValueError):
                load(path)

    def test_dot_settles_before_engine_learns_again(self):
        from importlib.util import module_from_spec, spec_from_file_location
        from unittest.mock import Mock

        from continuum.aac.inputs import ROOT

        spec = spec_from_file_location("worker", ROOT / "eye-gaze/worker.py")
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        pace = module.PacedCalibration()
        engine = Mock()
        engine.step.side_effect = [
            (None, True, POINTS[1]),
            (None, True, POINTS[2]),
            (POINTS[3], False, None),
        ]
        for stamp in (0, 0.4, 0.84):
            self.assertEqual(pace.step(engine, None, SIZE, stamp)[2], POINTS[1])
        for stamp in (0.9, 1.25, 1.7):
            self.assertEqual(pace.step(engine, None, SIZE, stamp)[2], POINTS[2])
        self.assertEqual(pace.step(engine, None, SIZE, 1.8)[0], "tracking")
        self.assertEqual(engine.step.call_count, 3)

    def test_blink_keeps_dot_without_progress(self):
        for i, state in enumerate(["calibrating", "lost", "calibrating"], 1):
            self.g.feed((i, i / 10, state, None if i == 2 else POINTS[1]), i / 10)
            self.assertEqual(self.g.target, POINTS[1])
            self.assertEqual(self.g.steps, 1)
            self.assertEqual(self.g.progress, 0)

    def test_centre_offset_and_neutral_safety(self):
        g = Gaze((1120, 700))
        point = (582, 369)
        self.assertEqual(hit(g.size, point), 0)
        g.feed((1, 0, "tracking", point), 0)
        g.prompts = [0, 1, 2, 3, 4]
        for i in range(1, 38):
            t = i / 30
            self.assertIsNone(g.feed((i + 1, t, "tracking", point), t))
        self.assertEqual(g.prompts, [1, 2, 3, 4])
        g.phase = "Neutral"
        for i in range(38, 100):
            t = i / 30
            self.assertIsNone(g.feed((i + 1, t, "tracking", point), t))
        self.assertEqual(g.phase, "Ready")

    def test_retry_keeps_passed_checks(self):
        self.tick(0)
        self.g.prompts = [1, 2, 3, 4, 0]
        self.tick(1, 12)
        self.assertFalse(self.tick(3, 165))
        self.assertEqual(self.g.phase, "Failed")
        self.assertEqual(self.g.failure, "Sees tile 3")
        self.g.retry_check(self.i / 10)
        self.assertEqual(self.g.prompts, [2, 3, 4, 0])
        self.assertFalse(self.tick(2, 12))
        self.assertEqual(self.g.prompts, [3, 4, 0])

    def test_redraw_does_not_erase_observed_hold(self):
        from continuum.aac.inputs import Continuity

        for interruption in ("steady", "lost", "wrong", "missing", "late"):
            g = Gaze(SIZE)
            reader = Continuity(SIZE)
            for i in range(1, 39):
                if interruption == "missing" and i == 19:
                    continue
                t = i / 30
                state = "lost" if interruption == "lost" and i == 19 else "tracking"
                digit = 3 if interruption == "wrong" and i == 19 else 2
                sample = (i, t, state, POINTS[digit])
                first = reader.observe(
                    sample, t + (0.3 if interruption == "late" and i == 19 else 0)
                )
                if i == 1 or i % 2 == 0:
                    self.assertIsNone(g.feed(sample, t, first=first))
                    if i == 1:
                        g.prompts = [2, 0, 1, 3, 4]
            self.assertEqual(
                len(g.prompts), 4 if interruption == "steady" else 5, interruption
            )
