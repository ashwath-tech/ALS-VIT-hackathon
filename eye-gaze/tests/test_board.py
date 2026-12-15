import contextlib
import io
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import interface
from calibration import Mapping, Session
from dwell import Dwell
from gaze import GazeFilter, features, hit, targets


def fixture(count, index):
    x, y = targets(count)[index]
    return np.array([.6 - .2*x, .35 + .3*y, 0, .45, .5, .4, .25])


def prompt(session, t, valid=True):
    idx = session.queue[0]
    for i in range(21):
        session.update(t + i/10, fixture(session.count, idx) if valid else None)


class TestBoard(unittest.TestCase):
    def test_grid_and_render(self):
        for n in [4, 6]:
            for i, p in enumerate(targets(n)):
                self.assertEqual(hit(p, n), i)
                img = interface.draw(n, 'test', 'hint', prompt=i)
                x, y = interface.pixel(p)
                self.assertTupleEqual(tuple(img[y, x]), interface.WHITE)

    def test_fit_verify_and_reload(self):
        for n in [4, 6]:
            s = Session(n)
            prompt(s, 0, False)
            self.assertEqual(s.queue[0], 0)
            for step in range(2*(n+1)):
                prompt(s, 3*(step+1))
            self.assertFalse(s.queue)
            self.assertFalse(s.failed)
            self.assertEqual(len(s.results), n+1)
            with tempfile.TemporaryDirectory() as root:
                path = Path(root) / 'p.json'
                s.model.save(path, [n])
                model = Mapping.load(path, [n])
                self.assertIsNone(Mapping.load(path, [99]))
                for i in range(n+1):
                    self.assertEqual(hit(model.predict(fixture(n, i)), n), i)
                path.write_text('bad')
                self.assertIsNone(Mapping.load(path, [n]))

    def test_no_eye_movement_fails(self):
        s = Session(4)
        for i in range(210):
            s.update(i/10, fixture(4, 0))
        self.assertEqual(sorted(s.failed), [1,2,3,4])

    def test_closed_or_missing_eyes(self):
        p = np.full((478,3), .5)
        for j, ids in enumerate([(33,133,159,145,468), (362,263,386,374,473)]):
            x = .3 + .4*j
            p[list(ids),:2] = [[x-.05,.5],[x+.05,.5],[x,.48],[x,.52],[x,.5]]
        obs = SimpleNamespace(values=(1,), landmarks=p)
        self.assertIsNotNone(features(obs, (480,640)))
        p[159] = p[145]
        self.assertIsNone(features(obs, (480,640)))
        obs.landmarks = p[:468]
        self.assertIsNone(features(obs, (480,640)))

    def test_lost_tracking_gap_and_tile_change(self):
        d = Dwell(1)
        for i in range(10):
            self.assertIsNone(d.update(i/10, 1))
        for t, tile in [(1,None),(1.1,1),(1.2,2),(1.6,2),(1.7,2),(1.8,0)]:
            self.assertIsNone(d.update(t, tile))
            self.assertEqual(d.progress, 0)

    def test_single_event_and_rearm(self):
        model = Mapping.fit([[fixture(4, i)] for i in range(5)])
        b = interface.Board(4, 1)
        events = []
        for i, tile in enumerate([2]*25 + [None]*6 + [2]*20 + [0]*8 + [2]*20 + [3]*20):
            event = b.observe(i/10, None if tile is None else fixture(4, tile), model)
            if event:
                events.append(event)
        self.assertEqual(events, [2,2,3])
        self.assertIsNone(b.observe(10, fixture(4, 4)+1, model))
        self.assertIsNone(b.point)

    def test_pointer_without_camera(self):
        args = SimpleNamespace(camera=0, pointer=True, tiles=6, dwell=1, once=True, windowed=True)
        out = io.StringIO()
        with patch.object(interface, 'cv2') as cv, patch.object(interface, 'draw'), \
                contextlib.redirect_stdout(out), contextlib.ExitStack() as stack:
            def click(_):
                callback = cv.setMouseCallback.call_args.args[1]
                callback(cv.EVENT_LBUTTONDOWN, *interface.pixel(targets(6)[5]), 0, None)
                return 255
            cv.waitKey.side_effect = [255, ord('q')]
            cv.imshow.side_effect = lambda *_: click(None)
            interface.run(args, stack)
            cv.VideoCapture.assert_not_called()
        self.assertEqual(out.getvalue(), '5\n')

    def test_simulated_camera_to_stdout(self):
        args = SimpleNamespace(camera=0, pointer=False, tiles=4, dwell=1, once=True, windowed=True)
        class FakeExtractor:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            asset_sha256 = 'fixture'
            mediapipe_version = 'test'

            def observe(self, frame):
                return SimpleNamespace(values=(1,))

        clock = iter(range(300))
        times = []
        def tick():
            times.append(next(clock))
            return times[-1]/10

        samples = [0] + [i for i in [0,1,2,3,4,0,4,2,1,3] for _ in range(21)] + [0] + [3]*20
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            root = stack.enter_context(tempfile.TemporaryDirectory())
            stack.enter_context(contextlib.chdir(root))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            stack.enter_context(patch.object(interface, 'FaceExtractor', return_value=FakeExtractor()))
            stack.enter_context(patch.object(interface, 'features', side_effect=[fixture(4,i) for i in samples]))
            stack.enter_context(patch.object(interface, 'time', SimpleNamespace(monotonic=tick)))
            stack.enter_context(patch.object(interface, 'draw'))
            cv = stack.enter_context(patch.object(interface, 'cv2'))
            cv.VideoCapture.return_value.read.return_value = True, np.zeros((1,1))
            cv.waitKey.side_effect = lambda _: 32 if len(times)==1 else 255
            interface.run(args, stack)
            self.assertTrue(Path('data/eye-gaze/camera-0-4.json').is_file())
        self.assertEqual(out.getvalue(), '3\n')

    def test_sparse_capture_keeps_progress(self):
        s = Session(4)
        for i in range(21):
            s.update(i/10, fixture(4, 0) if i >= 13 else None)
        self.assertTrue(s.extending)
        for i in range(21, 26):
            s.update(i/10, fixture(4, 0))
        self.assertEqual(s.queue[0], 1)

    def test_retry_only_missed_target(self):
        model = Mapping.fit([[fixture(4, i)] for i in range(5)])
        s = Session(4, model)
        for step, idx in enumerate(s.order()):
            for i in range(21):
                s.update(step*3+i/10, fixture(4, 1 if idx == 3 else idx))
        s.retry_missed()
        self.assertEqual(s.queue, [3])
        prompt(s, 16)
        self.assertFalse(s.queue or s.failed)
        self.assertEqual(len(s.results), 5)
        self.assertIs(s.model, model)

    def test_fixation_and_jump(self):
        smoother = GazeFilter()
        noise = np.random.default_rng(7).normal(0, .05, (180, 2))
        raw = noise + .25
        filtered = [smoother.update(i/30, p) for i, p in enumerate(raw)]
        old = [np.median(raw[max(0,i-4):i+1], axis=0) for i in range(len(raw))]
        def jitter(points):
            return np.linalg.norm(np.diff(points[30:], axis=0), axis=1).mean()
        self.assertLess(jitter(filtered), .4*jitter(old))
        for i in range(9):
            point = smoother.update(6+i/30, np.array([.75, .75]))
        self.assertEqual(hit(point, 4), 4)
        self.assertIsNone(smoother.update(6.3, None))
        np.testing.assert_allclose(smoother.update(6.4, raw[0]), raw[0])

    def test_no_commit_while_pointer_trails(self):
        model = Mapping.fit([[fixture(4, i)] for i in range(5)])
        board = interface.Board(4, 1)
        for i in range(37):
            sample = fixture(4, 1 if i < 30 else 4)
            self.assertIsNone(board.observe(i/30, sample, model))

    def test_consistent_offset_requires_new_verification(self):
        for count in (4, 6):
            original = Mapping.fit([[fixture(count, i)] for i in range(count+1)])
            s = Session(count, original)
            offset = np.array([0, .055, 0, 0, 0, 0, 0])
            for step in range(count+2):
                idx = s.queue[0]
                for i in range(21):
                    s.update(step*3+i/10, fixture(count, idx) + offset)
                if step == 0:
                    self.assertTrue(s.adjusted)
                    self.assertEqual(s.queue[0], 0)
                    self.assertFalse(s.results)
                    self.assertIsNot(s.model, original)
            self.assertFalse(s.queue or s.failed)
            self.assertEqual(len(s.results), count+1)

    def test_no_adjustment_for_unstable_or_extreme_offset(self):
        model = Mapping.fit([[fixture(4, i)] for i in range(5)])
        self.assertIsNone(model.recentered([fixture(4, 1)]*12))
        samples = [fixture(4, 0) for _ in range(12)]
        for i, sample in enumerate(samples):
            sample[1] += .04
            sample[0] += .03 if i % 2 else -.03
        self.assertIsNone(model.recentered(samples))

    def test_delayed_shift_does_not_contaminate_verification(self):
        model = Mapping.fit([[fixture(4, i)] for i in range(5)])
        s = Session(4, model)
        prompt(s, 0)
        for i in range(61):
            s.update(3+i/30, fixture(4, 0 if i < 30 else 4))
        self.assertGreaterEqual(s.results[4], .6)
