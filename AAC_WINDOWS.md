# Continuum for Windows x64

Double-click [start_aac.cmd](scripts/start_aac.cmd) or run `.\scripts\start_aac.cmd` in PowerShell from the repository root. On a fresh checkout, run `python setup_aac.py` first. See [cross-platform setup](AAC_SETUP.md). The launcher never installs anything. Start in Buttons mode with the board in focus.

| Key | Action |
| --- | --- |
| 1 through 4 | Help, Water, Reposition, Yes. The number pad needs Num Lock on. Navigation keys are ignored. |
| F12 | Speak and display Help immediately when the window has focus, including during setup and calibration. Local by default. See the [optional ntfy demo](AAC_SETUP.md#caregiver-alert-demo). |
| F1 | Enter or resume Eyes. Follow the gold dot on first use. Pressing F1 again keeps the calibration. |
| F5 | Start a fresh gaze calibration for a different person or changed setup. |
| Space | After a missed check, retry that dot with the current calibration and keep completed checks. |
| F2 | Stop the sensor and return to buttons. |
| F3 | Listen locally. Wait for Listening and say one English digit. Playback and a quiet interval precede the next utterance. |
| F6 in Voice | Switch to the next Windows microphone on the active audio host. Check the name in the header. If the device disconnects, use F6 after failure to restore the default. |
| F8 | Choose Eyes, Buttons, Voice or Back with 1 through 4. |
| Esc | Leave settings, return to buttons from a sensor, or close from buttons. |

Use one person per app session. A verified calibration stays in memory until the app closes. Switching to Buttons or Voice, opening settings or losing focus releases the camera and cancels any partial hold. When you resume Eyes, the tracker clears its previous predictions and asks you to look at the centre dot. If verification was incomplete, the board repeats verification. No calibration files are saved. A tracker failure, a window or display geometry change, or a new calibration request from EyeGestures can still require more dots. Use F5 after changing seats, adjusting the webcam or if tracking drifts.

Keep other camera and microphone apps closed, including the standalone cue monitor. The board does not launch or control those programs. Focus loss suspends input. Moving or resizing the board starts fresh gaze calibration. Missing devices or model files leave buttons available. The most recent message stays visible even when audio fails. No audio or images are saved by the board.

Voice shows Listening, Hearing speech, or a repeat prompt. Wait for Listening after playback before speaking again. A second local decoder at 120 frames per second can recover short digits when the standard decoder returns no words. Explicit word sequences are ignored.

## Gaze trial

Each new calibration dot gets 850 ms to settle before further training. The engine can revisit positions and request extra points. Watch the point number, then follow five verification prompts. Hold each dot until the progress ring fills. The central oval is always neutral in gaze mode. Each check gets eight seconds plus one automatic retry. If the estimate misses, the header shows the detected area or tracking interruption. Press Space to retry that check or F5 to recalibrate. A stationary dot for more than ten seconds triggers a lighting and positioning hint.

Use preview first with a consenting tester. Verify asymmetric targets, centre and all corners, then look away and check for unintended progress. After checking alignment and device behavior, run `.\scripts\start_aac.cmd --enable-gaze --camera 0` and press F1. The camera index is optional. This enables experimental selection only after calibration, randomized verification and a fresh centre observation. A one-second hold commits. Depart for at least 200 ms before another choice. Tracking loss cancels progress and cannot release a held selection. Use F2 if verification fails or tracking is unreliable.

Use the [plan](AAC_IMPLEMENTATION_PLAN.md) for the pilot. Record failures to calibrate, retries, time, 20 shuffled prompts per input (five per tile), wrong first choices, timeouts, latency and two minutes of rest. Repeat identical prompts with the baseline. Check device removal, glare, glasses, overlapping speech, TV audio and speaker feedback. No participant performance has been established.

## Rebuild on another Windows machine

Use 64-bit CPython 3.12 with Tcl/Tk and 3.13. On a staging computer with those interpreters, prepare the wheels using the two locks. Transfer the reviewed wheels, source and task file to the offline machine. Do not copy virtual environments between machines.

```powershell
py -3.12 -m pip download --only-binary=:all: --require-hashes -r audio-speech/windows.lock -d artifacts/audio
py -3.13 -m pip download --only-binary=:all: --require-hashes -r eye-gaze/windows.lock -d artifacts/wheels
```

Use the [versioned Face Landmarker bundle](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task) at `artifacts/face_landmarker.task`. The worker requires SHA-256 `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff`. Missing or different bytes stop the worker before library import. The worker replaces the upstream finder constructor and sets the local model environment variable. It blocks Python socket and HTTP operations except local hostname lookup.

```powershell
py -3.12 -m venv .venv-aac
py -3.13 -m venv .venv-gaze
.venv-aac\Scripts\python -m pip install --no-index --find-links artifacts/audio --require-hashes -r audio-speech/windows.lock
.venv-gaze\Scripts\python -m pip install --no-index --find-links artifacts/wheels --require-hashes -r eye-gaze/windows.lock
.venv-aac\Scripts\python -m pip check
.venv-gaze\Scripts\python -m pip check
```

## Checks without sensor capture

```powershell
$env:PYTHONPATH = 'src'
.venv-gaze\Scripts\python -I eye-gaze/worker.py --smoke
.venv-aac\Scripts\python -m unittest discover -s tests -p test_aac.py
.venv-aac\Scripts\python -m unittest discover -s audio-speech
.venv-aac\Scripts\python scripts/check_aac_digits.py
.venv-aac\Scripts\python scripts/check_aac.py
```

The final command focuses a test window for about 30 seconds. Leave it focused. It intercepts speaker playback and uses synthetic children for the three-mode Water demonstration.

## Release checklist

The original bell, cup, bed and check vector drawings are authored for Continuum in [view.py](src/continuum/aac/view.py) and dedicated under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). Keep the notices for the locked packages. Before redistribution verify the EyeGestures GPLv3 native build and corresponding source, the task bundle and embedded models, PocketSphinx acoustic model and dictionary, PortAudio, and the eSpeak NG DLL and voice data. The wheel metadata alone cannot clear embedded assets. Both OpenCV distributions are required by upstream dependency metadata and share the cv2 namespace. Rebuild from the locks if either changes. Monitor the parent and all children including native code and loopback while disconnected before claiming zero network attempts. Optional loudness and OptiKey remain outside this build.
