"""Continuum gaze board. Only committed digits go to stdout."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import sys
import time

import cv2
import numpy as np

from continuum.extractor import DEFAULT_ASSET, FaceExtractor
from calibration import Mapping, Session, at_center
from dwell import Dwell
from gaze import GazeFilter, boxes, features, hit, targets

TITLE = 'Continuum | Eye selection'
W, H = 1280, 720
WHITE, MINT, GOLD = (244, 246, 248), (174, 232, 76), (72, 201, 255)


def pixel(point):
    return round(point[0]*W), round(point[1]*H)


def label(img, text, xy, size=.78, color=WHITE):
    thickness = max(1, round(2 * size))
    font = cv2.FONT_HERSHEY_SIMPLEX
    (w, h), _ = cv2.getTextSize(text, font, size, thickness)
    cv2.putText(img, text, (xy[0]-w//2, xy[1]+h//2), font, size, color,
                thickness, cv2.LINE_AA)


def draw(count, title, hint, prompt=None, point=None, active=None, progress=0, selected=None):
    img = np.full((H, W, 3), (32, 22, 15), np.uint8)
    label(img, title, (W//2, 29))
    label(img, hint, (W//2, H-26), .68, MINT)
    for i, box in enumerate(boxes(count), 1):
        a, b = pixel(box[:2]), pixel(box[2:])
        fill = (77, 53, 37) if i != active else (118, 92, 30)
        if i == selected:
            fill = (78, 121, 30)
        cv2.rectangle(img, a, b, fill, -1)
        if prompt == i:
            cv2.rectangle(img, a, b, GOLD, 5)
        else:
            label(img, str(i), pixel(targets(count)[i]), 3, WHITE if prompt is None else (134,120,109))
        if i == active:
            cv2.rectangle(img, (a[0], b[1]-13), (a[0]+int(progress*(b[0]-a[0])), b[1]), MINT, -1)
    if prompt is not None:
        center = pixel(targets(count)[prompt])
        cv2.circle(img, center, 24, GOLD, 3, cv2.LINE_AA)
        cv2.circle(img, center, 9, WHITE, -1, cv2.LINE_AA)
    elif point is not None:
        cv2.circle(img, pixel(point), 11, GOLD, 3, cv2.LINE_AA)
    return img


class Board:
    def __init__(self, count, seconds):
        self.count = count
        self.seconds = seconds
        self.reset()

    def reset(self):
        self.dwell = Dwell(self.seconds)
        self.filter = GazeFilter()
        self.point = None

    def observe(self, now, sample, model):
        raw = model.predict(sample) if sample is not None else None
        self.point = self.filter.update(now, raw)
        tile = hit(self.point, self.count) if self.point is not None else None
        # A smoothed cursor can trail a deliberate move. Never commit the old tile.
        agrees = raw is not None and hit(raw, self.count) == tile
        return self.dwell.update(now, tile, can_commit=agrees)


def run(args, stack):
    count = args.tiles
    board = Board(count, args.dwell)
    mode = 'pointer' if args.pointer else 'ready'
    path = Path(f'data/eye-gaze/camera-{args.camera}-{count}.json')
    model = None
    if not args.pointer:
        extractor = stack.enter_context(FaceExtractor(DEFAULT_ASSET))
        camera = cv2.VideoCapture(args.camera)
        stack.callback(camera.release)
        if not camera.isOpened():
            raise RuntimeError('Camera unavailable. Close other webcam apps or use --pointer.')
        key = ['gaze-v1', count, args.camera, extractor.asset_sha256, extractor.mediapipe_version]
        model = Mapping.load(path, key)

    cv2.namedWindow(TITLE, cv2.WINDOW_NORMAL)
    stack.callback(cv2.destroyAllWindows)
    cv2.resizeWindow(TITLE, W, H)
    if not args.windowed:
        cv2.setWindowProperty(TITLE, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
    clicks = []

    def mouse(event, x, y, flags, userdata):
        if event == cv2.EVENT_LBUTTONDOWN:
            clicks.append(hit((x/W, y/H), count))

    cv2.setMouseCallback(TITLE, mouse)
    selected, until = None, 0
    message = ''
    retry = None
    while True:
        sample = None
        reason = 'Camera unavailable'
        if mode != 'pointer':
            ok, frame = camera.read()
            if ok:
                obs = extractor.observe(frame)
                sample = features(obs, frame.shape)
                reason = obs.reason if obs.values is None else 'Open eyes and face camera'
        now = time.monotonic()
        prompt = choice = None
        hint = 'P   Pointer mode      Q   Quit'
        if mode == 'ready':
            title = message or ('Hold head steady' if sample is not None else reason)
            hint = ('Space   Verify saved profile     ' if model else 'Space   Start     ') + 'C   Calibrate     ' + hint
            if retry:
                hint = 'Space   Recheck dots     C   Start over     P   Pointer mode     Q   Quit'
        elif mode == 'session':
            prompt = session.queue[0]
            phase = 'Verify' if session.model is not None else 'Calibrate'
            title = f'{phase}     {len(session.queue)} left     Look at the gold dot'
            if session.adjusted and prompt == 0 and not session.results:
                title = 'Tracker adjusted     Keep looking at the centre dot'
            if session.extending:
                title = 'Keep looking at the dot     Collecting more frames'
            hint = (reason if sample is None else 'Keep your head still') + '      C   Restart     ' + hint
            session.update(now, sample)
            if not session.queue:
                print('Verification valid-frame hit fractions', session.results, file=sys.stderr)
                if session.failed:
                    missed = ', '.join(str(i) if i else 'centre' for i in session.failed)
                    message = f'Tracker could not verify {missed}. Press Space to recheck.'
                    retry = session
                    mode = 'ready'
                else:
                    model = session.model
                    model.save(path, key)
                    mode = 'arm'
        elif mode == 'arm':
            title = 'Verification passed. Look at the centre to begin.' if sample is not None else reason
            hint = 'C   Recalibrate     ' + hint
            prompt = 0
            if sample is not None:
                point = model.predict(sample)
                if at_center(point):
                    mode = 'live'
        elif mode == 'live':
            choice = board.observe(now, sample, model)
            hint = 'C   Calibrate     ' + hint
            title = f'Gaze     Hold for {args.dwell:g} s'
            if board.point is None:
                title = 'Insufficient evidence     ' + (reason if sample is None else 'Return to calibrated position')
            elif board.dwell.locked:
                title = f'Selected {board.dwell.locked}     Look away to rearm'
        else:
            title = 'Pointer mode     Click a tile or press its number'
            hint = 'Q   Quit' if args.pointer else 'G   Return to gaze     Q   Quit'
            if clicks:
                choice = clicks[-1]
        clicks.clear()
        if choice:
            print(choice, flush=True)
            selected, until = choice, now + .65
            if args.once:
                return
        progress = board.dwell.progress
        img = draw(count, title, hint, prompt, board.point,
                   board.dwell.candidate if progress else None, progress,
                   selected if now < until else None)
        cv2.imshow(TITLE, img)
        k = cv2.waitKey(15) & 255
        if k in (27, ord('q')) or cv2.getWindowProperty(TITLE, cv2.WND_PROP_VISIBLE) == 0:
            return
        if k == ord('p') or (mode == 'pointer' and k == ord('g') and not args.pointer):
            mode = 'pointer' if k == ord('p') else 'ready'
            board.reset()
            message = ''
            retry = None
            clicks.clear()
        elif mode == 'pointer':
            if 1 <= k - 48 <= count:
                clicks.append(k - 48)
        elif k == ord('c') or (mode == 'ready' and k == 32):
            if retry and k == 32:
                session = retry
                session.retry_missed()
            else:
                session = Session(count, model if k == 32 else None)
            retry = None
            mode = 'session'
            board.reset()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tiles', type=int, choices=[4, 6], default=4)
    parser.add_argument('--camera', type=int, default=0)
    parser.add_argument('--dwell', type=float, default=1., help='Seconds, minimum 0.3')
    parser.add_argument('--once', action='store_true', help='Exit after one selection')
    parser.add_argument('--pointer', action='store_true', help='Clicks and digit keys only, camera off')
    parser.add_argument('--windowed', action='store_true')
    args = parser.parse_args()
    if not np.isfinite(args.dwell) or args.dwell < .3:
        parser.error('Dwell must be at least 0.3 seconds')
    try:
        with ExitStack() as stack:
            run(args, stack)
    except (RuntimeError, OSError, cv2.error) as error:
        sys.exit(f'Gaze board stopped: {error}')


if __name__ == '__main__':
    main()
