# Continuum eye selection

Close the distress webcam app before starting. This standalone board uses the existing
`.venv-live` environment, `artifacts/face_landmarker.task` and one camera.
It prints one digit per selection to stdout. It does not send caregiver requests.

```bash
./eye-gaze/run.sh
./eye-gaze/run.sh --tiles 6 --dwell 1.3
./eye-gaze/run.sh --pointer --once
```

1. Choose a comfortable position with both eyes visible. Keep the camera, window and head position steady. Press Space when ready.
2. Look at the gold dot through the centre and each numbered location, about two seconds each. If tracking is sparse, keep looking at the same dot while more frames are collected.
3. Follow the second set of dots to verify the mapping. Every target needs at least 60% matching valid samples. The terminal prints fractions per target with 0 for centre. These are calibration checks, not selection accuracy. The tracker may adjust for a consistent offset and hold the centre dot longer to verify the change. Press Space to recheck only unverified dots. Press C for fresh calibration if the same dots keep failing or your position changes.
4. Look back at the centre to enable selection. The gold ring smooths small movements and responds faster to larger shifts. Selection requires the latest reading and smoothed ring to agree on the tile. Hold on a tile for one second. Highlight starts after 200 ms, included in dwell. Look away to another tile or the gap for at least 200 ms before repeating. Tracking loss cancels progress and cannot rearm a held tile.
5. Press P for click or number-key input, G to return to gaze setup, Q or Escape to quit. Starting with `--pointer` skips camera setup entirely and accepts normal clicks, including clicks from an external pointer. OptiKey compatibility has not been tested.

Use `--camera 1` for an alternate device, `--windowed` for a resizable window and `--once` to exit on the first digit. Four and six tiles have separate profiles. Only verified mapping parameters and compatibility metadata are saved under `data/eye-gaze/`. Space rechecks an existing profile on launch. Use C when changing users. No images or recordings are saved.

For a first trial, prompt each of the four tiles five times in mixed order. Record first selections, misses, unintended activations during rest and time to selection. Test looking away and closing the eyes. Check vertical accuracy before trying six tiles. Webcam estimates are sensitive to head motion and lighting.

```bash
PYTHONPATH=src .venv-live/bin/python -m unittest discover -s eye-gaze/tests -v
```
