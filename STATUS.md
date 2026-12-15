# Continuum status

The main AAC board displays Bathroom with a toilet pictogram on tile 4. This display-only change preserves the existing selection and confirmation actions. The render check and all 39 AAC tests passed.

## Final hackathon desktop UI

`python3 run_aac.py --hackathon` opens the fullscreen demo with gaze, keyboard and voice controls, live generic cue scoring, assistance confirmation, the fictional ntfy publisher, a report and activity window, and Gemini commentary using the saved key and fictional fixtures. The user previously verified ntfy phone receipt. The app uses one camera owner. Changing input modes preserves the verified gaze worker and asks for a fresh centre observation. Temporary camera read failures retry capture within the existing worker.

`PYTHONPATH=src .venv-live/bin/python -m unittest discover -s tests` passed 83 tests, including demo startup configuration, Eyes to Buttons to Voice to Eyes using the same worker, camera reopening without reinstantiating the engine, and key isolation. `.venv-aac/bin/python scripts/check_aac_monitor.py` passed both model probes and held-out cue replay. `.venv-gaze/bin/python -I eye-gaze/worker.py --smoke` passed. `git diff --check` passed. An accessible desktop and camera were unavailable in this session. No notifications were sent and Gemini live execution remains unverified here. See [final demo steps](AAC_SETUP.md#final-hackathon-demo).

## Activity logging and caregiver reports

Added local caregiver-confirmed activity entry, camera monitoring coverage intervals, daily and monthly JSON and printable HTML, report snapshots in SQLite, and startup and day-rollover catch-up. The synthetic report database uses 10 events across two days with local alert outcomes. The live journal and ntfy demo outboxes were untouched.

`python3 run_reports.py --demo report`, `python3 run_reports.py --demo report 2026-12` and `python3 run_reports.py --demo catch-up` generated local reports. The monthly fixture had two water requests, one confirmed 150 mL intake, two possible distress cue episodes, one unanswered prompt, and three local alerts. Missing-key Gemini execution returned an error and retained the local report. The Gemini HTTPS response is tested with a mock and live execution awaits a key. The 79-test core suite passed. See [caregiver report commands](README.md#caregiver-activity-and-reports).

## Combined facial cue and AAC verification

The user confirmed ntfy phone delivery. Verified gaze now stays on the same camera stream when opening or resolving the assistance prompt. The selection generation changes and gaze requires a fresh centre observation. The board shows the smoothed cue score and threshold while evidence is available.

`.venv-aac/bin/python scripts/check_aac_monitor.py` passed native Face Landmarker to XGBoost scoring with both models. Replayed cached held-out coefficients through the real generic booster and cue policy, opening the AAC prompt and recording exactly one local alert after Yes with a mocked desktop. The 35-test AAC suite passed, including prompt rearming without pausing camera capture. This session has no camera device or accessible display. Live concurrent gaze, scoring, speech, and alert behavior still needs the [combined desktop test](AAC_SETUP.md#combined-camera-and-aac-test).

## Short ntfy demo topics

`python3 run_aac.py --ntfy-topic` created a Git-ignored topic under `data/testing/` with Linux mode 0600. Repeated calls returned the same value. `python3 run_aac.py --ntfy-status` reported no alerts for this new topic. The older environment override still works. See [phone setup and verification](AAC_SETUP.md#optional-phone-notification).

`PYTHONPATH=src .venv-aac/bin/python -m unittest discover -s tests -p 'test_aac*.py'` passed 34 tests. `PYTHONPATH=src .venv-live/bin/python -m unittest discover -s tests` passed 75 including the AAC subset. No live message was sent. Next verify F12 and the timed F9 responses on the subscribed phone.

## AAC event journal, assistance prompt and optional demo alerts

The [caregiver demo instructions](AAC_SETUP.md#caregiver-alert-demo) cover both platforms. Start with `python3 run_aac.py --demo --response-seconds 10` and F9. Routine AAC use stays offline. Only `--demo-ntfy` launches a separate HTTPS publisher for fixed fictional messages. No live messages were sent during development.

- `src/continuum/alerts.py` records activity and cue events, one durable prompt with a configurable 30-second deadline and one extension, and an episode-keyed outbox. Help and focused F12 bypass the prompt. Yes, Unsure and timeout request a check-in. No records a decline. The board preserves the previous phrase and rejects stale input after transitions.
- `src/continuum/notify.py` and the isolated publisher record attempts, retry confirmed transient failures and preserve ambiguous results as unknown. Local fallback requests the system bell and displays status. Submission is not proof of delivery. An unresolved deadline is processed on reopening the same database. There is no always-on service.
- Optional `--monitor generic` or `--monitor personalised` uses the existing validation-selected threshold and 1.5-second persistence. The gaze worker shares schema-bound coefficients with the isolated .venv-live scorer. Buttons and Voice use monitor-only capture, waiting for release before Eyes. Calibration, loss of focus and camera changes can interrupt monitoring. The standalone webcam app must stay closed.
- `PYTHONPATH=src .venv-live/bin/python -m unittest discover -s tests` passed 73 tests. `PYTHONPATH=src .venv-aac/bin/python -m unittest discover -s tests -p 'test_aac*.py'` separately passed the 32-test AAC subset including 13 new tests. These cover prompt rendering and inputs with mocked Tk, durable timeout, retry, mode changes, camera handoff, stale input, and a real publisher process with mocked HTTPS and sockets blocked.
- `.venv-aac/bin/python -m unittest discover -s audio-speech` passed 4, `.venv-gaze/bin/python -m unittest discover -s audio-db` passed 14, and `PYTHONPATH=src .venv-gaze/bin/python -m unittest discover -s eye-gaze/tests` passed 15. Total 106 distinct tests.
- `.venv-aac/bin/python scripts/check_aac_monitor.py` ran the local portrait through the shared detector and verified 51 coefficients with both trained models. `.venv-gaze/bin/python -I eye-gaze/worker.py --smoke` passed native calibration, blank, multiple-face and BGR checks. `python3 run_aac.py --help` and `git diff --check` passed.
- No webcam or accessible display here. The sandbox blocked the temporary desktop session's D-Bus socket. Windows, live camera and microphone transitions, alarm audibility, real network loss and phone receipt remain unverified. Next run the focused local rehearsal, then a fictional ntfy demonstration with a subscribed phone on mobile data.

## Gaze calibration verification

Calibration prefers the settled final second when coverage permits. A stable centre offset can trigger one automatic adjustment followed by fresh verification of every target. The interface describes tracking uncertainty and retains the 60% check.

`PYTHONPATH=src .venv-live/bin/python -m unittest discover -s eye-gaze/tests` passed 15 tests. The same command with `-s tests` passed 41. The existing four-tile profile loaded against the installed asset and MediaPipe version. No webcam was exposed. Next step is a live check with `./eye-gaze/run.sh` and Space.

## Gaze stability update

Adaptive smoothing now runs during verification and live use. Sparse captures extend in place. Space retries only missed verification targets with the same mapping. Existing profiles and the 60% per-target check are preserved.

`PYTHONPATH=src .venv-live/bin/python -m unittest discover -s eye-gaze/tests -v` passed all 12 tests. On the seeded 30 FPS synthetic fixation in `test_fixation_and_jump`, mean frame-to-frame displacement at 1280 by 720 fell from 18.05 to 2.25 pixels after warmup. This measures simulated jitter only. Live stability and retry frequency still need a desktop trial with `./eye-gaze/run.sh`.

## Standalone eye selection prototype

Run `./eye-gaze/run.sh` and press Space. The [board instructions](eye-gaze/README.md) cover four or six tiles, saved calibration, verification, dwell, pointer fallback and desktop trials. This is a standalone digit input. AAC confirmation and distress integration remain pending.

- `PYTHONPATH=src .venv-live/bin/python -m unittest discover -s eye-gaze/tests -v` passed 8 tests including simulated camera-to-digit flow, tracking loss, repeat prevention, profile validation and click input.
- `PYTHONPATH=src .venv-live/bin/python -m unittest discover -s tests` passed 41 tests. `.venv-live/bin/python -m unittest discover -s audio-db` passed 14 and the same command with `-s audio-speech` passed 2.
- The existing FaceExtractor returned 478 landmarks on Matplotlib's local grace_hopper.jpg. The gaze adapter produced seven finite features. Rendered the board offscreen and inspected the calibration view. `bash -n eye-gaze/run.sh` and `./eye-gaze/run.sh --help` passed.
- `./eye-gaze/run.sh` reported camera unavailable. No video device or accessible desktop display here. Live gaze accuracy, latency, false activations and external pointer compatibility remain unmeasured. Next step is a prompted four-tile desktop trial.

## Standalone loudness input

Calibration now tolerates isolated peaks and recovers from short clipping bursts during the current step. All 14 controlled tests passed with `.venv-live/bin/python -m unittest discover -s audio-db`. Live microphone behavior remains unverified.

Added `./audio-db/run.sh --guided --debug` to measure four separate loudness references. All 10 controlled tests passed with `.venv-live/bin/python -m unittest discover -s audio-db`. Live accuracy remains unmeasured because this session exposes no input device.

Added `--check-mic`, `--list-devices` and `--device INDEX` for diagnosing below-gate signals. The microphone check prints measurements to stderr without saving audio or selecting a digit.

Calibration now waits for sound onset, retries rolling windows within 15 seconds, and reports microphone levels and noise gate in debug mode. All seven tests passed with `.venv-live/bin/python -m unittest discover -s audio-db -v`, including delayed soft calibration followed by a level 1 selection. Live microphone response remains unverified.

`./audio-db/run.sh --debug` calibrates the microphone, then selects one digit by sustained RMS loudness. Use `--seconds` for the hold duration and `--calibrate` to replace a saved profile. Five controlled audio tests passed via `.venv-live/bin/python -m unittest discover -s audio-db -v`. The launcher rejected zero duration and passed shell syntax validation. The live attempt stopped with PortAudio device -1 unavailable. Desktop microphone testing is pending.

## Standalone audio input

`./audio-speech/run.sh` sets up an isolated environment and listens for one English digit from one through four. Two simulated recognition tests passed with `.venv-live/bin/python -m unittest discover -s audio-speech -v`. Launcher syntax passed. First-run installation stopped at PyPI DNS resolution and this session exposes no audio input devices. Real recognition still requires a desktop microphone test.

## M3 cue timing

The webcam now requires 1.5 continuous seconds at or above the threshold after smoothing. Tracking loss resets the timer. With `PYTHONPATH=src`, `.venv-live/bin/python -m unittest discover -s tests` passed 41 tests and `.venv-live/bin/python -m continuum.replay --demo` triggered the first simulated cue at 1.5 seconds. Live testing is pending.

## M3 webcam feedback

The local personalised session logged one real-model cue after an initial missing-baseline event. Per-frame scores were unavailable for that session. Added a visible cue banner, six-second recent-event indicator, dwell countdown, rearm and cooldown feedback, session count and terminal notice. All 40 tests passed via `PYTHONPATH=src .venv-live/bin/python -m unittest discover -s tests`. The updated overlay was tested with simulated observations and OpenCV rendering. Live visibility still needs a desktop check.

## M2 complete — held-out synthetic expression evaluation

Ran `PYTHONPATH=src .venv-live/bin/python -m continuum.train --manifest data/manifest.csv --features data/processed/features.csv --artifacts artifacts`. Both CPU XGBoost 3.4.1 models use identical accepted pairs from official folds 1–3, 4 and 5. The validation ROC-AUC selected depth and learning rate with early stopping. Validation F1 selected each threshold. The test fold contains 541 Pain and 521 NoPain samples.

| Variant | Inputs | Depth | Rate | Rounds | Threshold | Validation F1 | Test accuracy | Precision | Recall | F1 | ROC-AUC | PR-AUC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Generic | 51 | 5 | 0.10 | 247 | 0.470274 | 0.9491 | 0.9548 | 0.9540 | 0.9575 | 0.9557 | 0.9906 | 0.9907 |
| Personalised | 102 | 5 | 0.05 | 249 | 0.295035 | 0.9500 | 0.9444 | 0.9213 | 0.9741 | 0.9470 | 0.9910 | 0.9911 |

Generic TN/FP/FN/TP were 496/25/23/518. Personalised counts were 476/45/14/527. See [metrics and subgroup results](artifacts/metrics.json). The synthetic paired baseline differs from a live calibration. These results exclude rejected pairs and do not establish clinical or webcam performance.

Saved generic.json, personalised.json, feature_schema.json, thresholds.json, metrics.json and split_manifest.csv under artifacts. Reloaded both in a fresh process through the webcam scoring function. All validation and test metrics and confusion matrices matched, and the split export matched the accepted IDs. All 40 automated tests passed, including 8 training tests rerun after fitting. Pinned the live environment in requirements-live.txt. Next step is local webcam testing with `./scripts/check_webcam.sh --show-features` and explicit neutral capture.

## M1 complete

With `PYTHONPATH=src`, ran `.venv-live/bin/python -m continuum.extractor --smoke --asset artifacts/face_landmarker.task` and then the same command with `--all`. MediaPipe 1.4.0 produced 51 finite coefficients per valid face. All 50 smoke pairs passed across all 40 strata, with 25 pairs per label. The full pass accepted 5,303/5,355 pairs (99.03%). The 10,656 successful portrait vectors are cached in `data/processed/blendshapes.sqlite3`. Verified all paired vectors in `features.csv` against the cache and all 50 smoke outputs, with full manifest reconciliation.

The 52 rejected pairs include 40/2,736 Pain and 12/2,619 NoPain. Among 54 failed portraits, 41 had no face detected and 13 had multiple faces detected. Of rejected pairs, 46 were in the older group and 34 in the Black group. See `data/processed/features.json` for individual reasons. Accepted counts for both variants are 3,182 train, 1,059 validation and 1,062 test.

## M0 passed — complete local release

Ran `PYTHONPATH=src .venv-live/bin/python -m continuum.dataset --import-local data/raw/SynPAIN` and `PYTHONPATH=src .venv-live/bin/python -m continuum.dataset --validate --reviewed-sheet-sha256 90022b008eb21d2bd6b56d46eba6f360523dd8912aa2b524c4c0c0ef54f6cb37`. Both succeeded after handling 40 exact video-source copies and PNG content in .jpg files. All 5,355 unique pairs decoded, with zero duplicate crops or identity overlap across splits. The production loader accepted all 5,355 manifest rows. Six dataset tests passed. See [inspection report](reports/synpain_inspection.md). 

## Earlier offline import, benchmark, live features and replay

- `PYTHONPATH=src .venv-live/bin/python -m continuum.dataset --import-local data/raw/SynPAIN` verified 870 of 5,355 pairs and the README at the pinned revision. The first run created 871 hard links. The second reused all 871. M0 awaits 4,485 still pairs, SynPain.txt, SynPain_folds.txt and full validation. No downloads, SynPAIN extraction or training ran.
- `PYTHONPATH=src .venv-live/bin/python -m continuum.benchmark --blank --image .venv-live/lib/python3.12/site-packages/matplotlib/mpl-data/sample_data/grace_hopper.jpg` measured 100 frames per input after 10 warmups. MediaPipe 1.4.0 produced 51 coefficients on 100/100 repeated portrait frames at 91.31 FPS, 10.782 ms median, 12.443 ms p95 and 101.49% of one CPU core. All 100 blank frames returned no face. See [benchmark results](reports/benchmark.json). Live camera performance remains unmeasured.
- Rendered and inspected the feature panel with the bundled portrait. All 11 selected names were present. Automated tests checked signed deltas, tracking loss and trace replay through calibration and explicit help.
- `PYTHONPATH=src .venv-live/bin/python -m continuum.replay --demo` replayed 33 simulated scores and missing observations. Cue events occurred at 2, 7 and 14.5 seconds, with monitoring unavailable at 9.5 seconds. The existing mock event log opened as history.
- `PYTHONPATH=src .venv-live/bin/python -m unittest discover -s tests` passed 38/38 tests. The headless environment passed 37 with one native XGBoost skip. See [README](README.md) for live benchmarking and replay commands.

## Calibration retry update

Press `c` once for up to three independent four-second attempts. The overlay shows the countdown and the last rejection reason. Each window still needs 20 valid frames, 80% tracking and a maximum per-coefficient median absolute deviation of 0.05. A failed window contributes no samples to the next one.

`PYTHONPATH=src .venv-live/bin/python -m unittest discover -s tests` passed all 30 tests, including the native XGBoost fixture round trip and a simulated tracking loss followed by successful recalibration. MediaPipe 1.4.0 initialized the local asset and returned `no face` on a blank frame. No camera was exposed here to verify live bus conditions.

## Initial M0 acquisition attempt

Environment checked on 2026-12-14. The workspace is on Fedora 45 x86_64 with 170 GiB available when checked. The system default is Python 3.15.2. The project `.venv` uses Python 3.12.16. `git status` returned “not a git repository” in this workspace. Existing instructions were preserved and the handoff's sampling directions were updated for the full release.

| Command or check | Observed result |
| --- | --- |
| `python3.12 -m venv .venv` | Created an isolated Python 3.12.16 environment |
| Offline dependency install from cached packages and `.venv/bin/python -m pip check` | Pillow 12.2.0 and huggingface-hub 1.33.0 imported. No broken requirements. Tested versions recorded in `requirements.txt`. |
| `curl -fsSL --max-time 20 https://huggingface.co/api/datasets/TaatiTeam/SynPAIN` | Exit 6, could not resolve `huggingface.co` |
| `PYTHONPATH=src .venv/bin/python -m continuum.dataset --inspect` | Exit 1, `ConnectError: [Errno -3] Temporary failure in name resolution` |
| `PYTHONPATH=src .venv/bin/python -m continuum.dataset --download` | Exit 1, same DNS error before inventory or download |
| `PYTHONPATH=src .venv/bin/python -m continuum.dataset --validate` | Exit 1, pinned local `inventory.json` missing. Wrote `reports/dataset_validation.json` with status `failed`. |
| `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v` | 4 passed |
| `.venv/bin/python -m compileall -q src tests` | Passed |
| Parsed the publicly rendered official fold lists in Python | 5,355 distinct IDs and 5,355 distinct identity serials. Each fold contains 1,071 IDs, both expression labels and all 40 demographic/expression combinations. Totals match the paper's 2,736 Pain and 2,619 NoPain. |
| Temporary offline JPEG fixtures | Verified checksums, decoded 200 fixture pairs, generated a fixture contact sheet, checked that manifest creation requires visual review, verified split counts, and rejected a corrupted file. The temporary fixture directory was removed. |

The code pins SynPAIN at `e32588c3590c1d82678b802167ecdfcc0dd7974d`. Official fold assignments will be used after they reconcile to the downloaded inventory. The fixed split is folds 1–3 for train, 4 for validation and 5 for test, with 3,213 / 1,071 / 1,071 published pair IDs. [Published folds](https://huggingface.co/datasets/TaatiTeam/SynPAIN/blob/main/SynPain/SynPain_folds.txt) · [Paper](https://arxiv.org/html/2507.19673v1#S4)

Local results are **0 acquired image pairs and 0 validated image pairs**. The original metadata files, final manifest and official-image contact sheet are pending. The documentation inspection is in [reports/synpain_inspection.md](reports/synpain_inspection.md). The acquisition and validation entry point is `src/continuum/dataset.py`, with instructions in [README.md](README.md).

The next runnable M0 step requires local access to Hugging Face. Run the pinned inspect, download and validation commands, then review the official-image contact sheet. M1 remains gated. The first M1 run will cover 50 representative pairs, with persistent feature caching and one shared split manifest for both XGBoost variants. Feature extraction and training have not started.

## Offline implementation — M1, M2, M3 and M4

The offline implementation is in place. Dataset acquisition was skipped in this pass. The existing manual-download directory contains 870 JPEGs and remains untouched. The official M0 receipt still reports `failed`, and the validated manifest is absent.

| Area | Completed |
| --- | --- |
| M1 perception | Shared RGB preparation, MediaPipe Tasks IMAGE adapter, face and landmark quality checks, canonical coefficient ordering, schema fingerprint, a SQLite portrait cache, and manifest-driven 50-pair and full extraction commands. |
| M2 training | Shared accepted pairs and official manifest splits, CPU XGBoost grid, validation-only hyperparameter and threshold selection, held-out metric reporting, artifact serialization, and schema and checksum checks on loading. |
| M3 webcam | OpenCV overlay with tracking and current coefficients, generic and personalised mode switches, explicitly labeled mock test mode, score smoothing, dwell and recovery, cooldown, and metadata-only local events. |
| M4 baseline | Explicit neutral capture with median aggregation and sample quality checks, local schema-bound profile save and load, reset, and the shared baseline-relative feature transform. |

### Actual offline checks

| Command or check | Result |
| --- | --- |
| `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v` | 29 tests discovered, 28 passed, 1 skipped. Covers schema and transform parity, RGB/BGR, fixture observations, caching and extraction receipts, fold integrity, calibration, and the mock webcam and event flow. |
| `.venv/bin/python -m compileall -q src tests` | Passed. |
| `.venv/bin/python -m pip check` | No broken requirements. NumPy 2.2.6 and OpenCV headless 4.12.0.88 imported from the local cache. |
| `PYTHONPATH=src .venv/bin/python -m continuum.extractor --image <explicit-fixture.png>` | Exit 1, local Face Landmarker asset missing. No real inference ran. |
| `PYTHONPATH=src .venv/bin/python -m continuum.extractor --smoke` and `--all` | Both exited 1 at the M0 gate before reading any SynPAIN images. |
| `PYTHONPATH=src .venv/bin/python -m continuum.train` | Exit 1 at the M0 gate. No model artifacts or evaluation output. |
| `PYTHONPATH=src .venv/bin/python -m continuum.webcam --asset artifacts/face_landmarker.task` | Exit 1, local asset missing. The environment also has headless OpenCV and no `/dev/video*` device. |

The native XGBoost fixture train/save/load test was skipped because XGBoost and scikit-learn are unavailable. The MediaPipe package and local `face_landmarker.task` asset are also unavailable. A live webcam smoke test requires GUI-enabled OpenCV and a camera. No measured SynPAIN extraction, held-out metrics or live-camera results are available.

### Commands after successful M0 validation

Use the setup and contact-sheet steps in [README.md](README.md). Once the local validation receipt reports `passed`, run:

```bash
export PYTHONPATH=src
.venv/bin/python -m continuum.extractor --smoke --asset artifacts/face_landmarker.task
# Review data/processed/features_smoke.json for coverage and rejected observations.
.venv/bin/python -m continuum.extractor --all --asset artifacts/face_landmarker.task
.venv/bin/python -m continuum.train --manifest data/manifest.csv --features data/processed/features.csv --artifacts artifacts
.venv/bin/python -m continuum.webcam --asset artifacts/face_landmarker.task --models-dir artifacts --camera 0 --mode personalised
```

## CPU setup and camera check

`./scripts/check_webcam.sh --with-training --test-mock` now installs binary wheels including `xgboost-cpu` in `.venv-live`, checks imports, runs fixture tests and starts the webcam with simulated scores. This session stopped at PyPI DNS resolution. The model host also failed to resolve, and no camera was exposed. No package, asset or SynPAIN downloads completed. `bash -n scripts/check_webcam.sh` passed. The existing offline environment ran 30 tests with 29 passes and one skipped XGBoost round trip.

## Earlier webcam readiness follow-up

- `./scripts/check_webcam.sh --test-mock` created an isolated Python 3.12 desktop environment. Package installation stopped at PyPI DNS resolution. The official model host also failed DNS resolution. MediaPipe, the task asset, GUI OpenCV, XGBoost and scikit-learn remain unavailable here. The webcam entry point imports independently of M0 packages.
- OpenCV 4.12.0 reported `VideoCapture(0).isOpened() == False`. No camera device was exposed to this session. Live tracking and real neutral calibration remain unverified.
- `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests` ran 30 tests, 29 passed and the native XGBoost test skipped. The new integration test used 46 generated frames, fixture landmarks and coefficients, real OpenCV drawing, and a mock predictor. It verified profile capture and reload, a simulated cue, and monitoring loss.
- On the desktop, run `./scripts/check_webcam.sh --test-mock` with camera and network access. Press `c` to calibrate and `q` to exit. Omit the flag to use the ordinary profile. The launcher only installs webcam dependencies. Training setup remains separate.

## Windows AAC 1 — worker proof

Windows x64, about 40 GB free. Created .venv-aac with Python 3.12.0 and .venv-gaze with Python 3.13.11 (local NuGet Python after uv download failed). Both pip check commands passed after local --require-hashes installs from artifacts/audio and artifacts/wheels. See audio-speech/windows.lock and eye-gaze/windows.lock for hashes and preliminary package licence metadata. The wheel wrapper and face.py match upstream b60a14c by LF-normalized git blob hash. Native build provenance and asset redistribution rights remain open.

.venv-gaze\Scripts\python -I eye-gaze\worker.py --smoke exited 0. Real Rust step on Matplotlib's bundled Grace Hopper portrait gave calibration target [320,180] at 1280x720. Blank and duplicated portrait rejected, detector RGB [23,11,7] verified. The Python audit hook allows local gethostname and observed no socket creation or HTTP events in this run. Native network activity is unverified. No camera opened. Next test protocol and selection cancellation.

## Windows AAC 2 — replay

Added board.json, board.py, protocol.py, gaze.py and tests/test_aac.py. With PYTHONPATH=src, .venv-aac\Scripts\python -m unittest discover -s tests -p test_aac.py passed 6/6. Synthetic coordinates exercised centre and tile dwell, cancellation, renewed calibration, stale samples, duplicate prevention and all six directed generation changes. Next run the Windows board in preview. Participant testing and optical alignment remain pending.

## Windows AAC 3–4 — desktop preview and input parity

The live participant trial remains pending. Implemented input parity against simulated sensors in the meantime. Start with scripts\start_aac.cmd. See [Windows setup and trial instructions](AAC_WINDOWS.md). Gaze starts in preview. Use --enable-gaze for a supervised selection trial. The existing cue monitor must be stopped separately. No hardware capture, recordings, alerts or external messages were used in this session.

- Added the Windows Tk board and local eSpeak NG output in src/continuum/aac, quiet rearm in audio-speech/listen.py, a bounded child shutdown path and scripts/check_aac_windows.py. Windows performance counters replaced time.monotonic after the 3.13 clock read 26 ms beyond the 3.12 observation window.
- With PYTHONPATH=src, .venv-aac\Scripts\python scripts/check_aac_windows.py passed the cross-process clock test, malformed and failed speech outputs, child termination, key repeat, keypad, Help, settings, failed sensors and switching. The synthetic Water demonstration sent one playback request in each of Eyes, Buttons and Voice through the real UI. Generated WAV byte counts for Help, Water, Reposition and Yes were 35972, 43116, 79860 and 17198. Playback was intercepted.
- .venv-aac\Scripts\python -m unittest discover -s tests -p test_aac.py passed 10/10 and -s audio-speech passed 3/3. Repeated worker --smoke exited 0. Ruff checks passed for the new Python modules, UI smoke and AAC tests.
- The 3.12 AAC environment lacks NumPy and the 3.13 gaze environment lacks huggingface_hub by design. Used .venv-gaze\Scripts\python -m unittest discover with -s eye-gaze/tests (15/15), -s audio-db (14/14) and -s tests -p test_webcam.py (13/13). Windows paths previously failed the SynPAIN still directory comparison. Changed is_still to use parent.as_posix() without altering validation rules. The sandbox blocked hard links. Outside it, system Python 3.14 python -m unittest discover -s tests ran 51 tests with 49 passes and two OpenCV skips, both covered in the separate webcam run.
- Next complete the Windows live trial, including real camera and mic loss, speaker playback, physical keyboard focus and Num Lock, calibration retries, rest false selections and latency. Native network monitoring and redistribution review remain open. No live success rate is claimed.

## Windows calibration and missed digits follow-up

- The user reported fast or repeated dots and missed spoken numbers. The matching Rust source at b60a14c trains during each calibration call, moves after enough close frames and can extend calibration. eye-gaze/worker.py now drains camera frames while holding new dots for 850 ms, then caps calibration calls at 25 Hz. The board retains dots during short blinks, counts target changes and shows verification progress. Additional native targets remain mandatory.
- audio-speech/listen.py uses a second 120 fps decoder only to resolve empty results, preserving sequence rejection. Voice shows the input name and recognition feedback. F6 cycles microphones on the current Windows audio host. Enumeration showed two microphone choices. No live audio or video captured.
- With PYTHONPATH=src, .venv-aac\Scripts\python scripts/check_aac_digits.py tested 24 synthetic eSpeak clips with speed and gain variations. The original decoder had 16 correct, eight misses and zero wrong choices. Dual decoding had 21 correct, three misses and zero wrong. This is a tuning fixture, not independent accuracy evidence. Lowering endpoint thresholds performed worse in exploratory tests.
- The same interpreter passed unittest discovery for tests/test_aac.py (12) and audio-speech (4). scripts/check_aac_windows.py passed synthetic microphone switching, repeat feedback, and single Water output per mode after replacing a timing-sensitive fixed wait with a bounded status check. .venv-gaze\Scripts\python -I eye-gaze/worker.py --smoke passed. Next repeat with the intended microphone, user pronunciation and live camera, checking calibration duration, repeats and incidental noise.

## Windows verification follow-up

Reproduced a false failure with 30 Hz synthetic observations at (582,369) on a 1120 by 700 board. The previous centre check treated this 22 by 19 pixel deviation as tile 4. board.py and view.py now use a visible neutral oval excluded from all gaze choices. The same replay passes the centre check and produces no selection at rest.

The pipe reader in inputs.py summarizes continuous same-region frames. Verification in gaze.py can now distinguish redraw delays from actual lost, wrong, stale or missing frames. Live selection still requires one second of consecutive fresh observations. Added a progress ring, observed region, failure details, eight seconds per attempt, one automatic retry and Space to retry the current check without losing passed checks. F1 still starts over.

With PYTHONPATH=src, .venv-aac\Scripts\python -m unittest discover -s tests -p test_aac.py passed 15/15. .venv-aac\Scripts\python scripts/check_aac_windows.py passed including simulated three-mode Water through the UI. No webcam captured. The exact source of the reported live failures is unconfirmed. Next check the new per-target feedback during a live trial.

## Single-person Windows session calibration

F1 now enters or resumes Eyes. F5 deliberately discards calibration. The installed native binding exposes no calibration import or export API. The worker keeps its engine in memory and acknowledges pause only after camera release. Resume discards the 20-prediction history before a fresh centre check. A new mode generation invalidates prior holds. Incomplete verification, renewed native calibration, geometry changes, worker failure and closing the app do not silently restore a verified selection. See AAC_WINDOWS.md, eye-gaze/worker.py, src/continuum/aac/{__main__,inputs,view}.py and scripts/check_aac_windows.py.

With PYTHONPATH=src, .venv-aac\Scripts\python -m unittest discover -s tests -p test_aac.py passed 15/15. .venv-gaze\Scripts\python -I eye-gaze/worker.py --smoke exited 0 with the bundled portrait. One UI run lost focus and correctly paused. The focused rerun of .venv-aac\Scripts\python scripts/check_aac_windows.py passed using the production capture loop, simulated camera and tracker, actual process pipes and Tk. Verified F1 reuse, Buttons and Voice round trip, settings, focus loss and return, centre requirement, F5 reset, resize invalidation and paused worker exit. Ruff and git diff --check passed. Next confirm physical webcam reopening and alignment during a live session. No profiles stored on disk.

## Fedora portability from Windows

Added setup_aac.py, run_aac.py and AAC_SETUP.md for x86-64 Windows and Fedora. Separate hashed Linux wheels are listed in audio-speech/linux.lock and eye-gaze/linux.lock. Linux EyeGestures 4.0.0 has different dependency metadata than the Windows release. Its wrapper and face finder match upstream 6185514772fc635d1c07ef28d37c74c8a21ed91b by git blob hash. The board uses shared calibration, selection and mode code with platform-specific paths, Tk key handling, DPI, process flags, audio output and camera backends. The portable integration test is now scripts/check_aac.py.

- Windows setup_aac.py --offline, run_aac.py --help, both pip checks and the native gaze fixture passed. Tested the Linux path on Ubuntu 26.04 x86-64 under WSL2 with isolated CPython 3.12.16 and 3.13.18. Locally staged PortAudio and GL libraries resolved missing libportaudio and libGLESv2. Fedora package equivalents are in AAC_SETUP.md.
- In a fresh Linux test checkout, python3 setup_aac.py installed the locked packages and verified the model. Both the initial setup and --offline rerun passed the native EyeGestures smoke. python3 run_aac.py --help passed. The synthetic digit comparison returned 21/24 correct and 3 misses with the dual decoder.
- On each system with PYTHONPATH=src, the AAC interpreter passed 19 tests via -m unittest discover -s tests -p "test_aac*.py" and 4 via -m unittest discover -s audio-speech. scripts/check_aac.py passed on both desktops including synthetic speech and gaze over pipes, keyboard and keypad, focus, calibration reuse, reset and shutdown. Ruff and git diff --check passed.
- WSL PortAudio accepted 16 kHz mono input and 22.05 kHz mono output format checks. An isolated ALSA null sink was unavailable. UI playback was intercepted and PCM output separately tested against a mock. Fedora itself and physical camera, microphone and speaker behavior remain to be tested. No physical sensor data were captured. Next run the Fedora desktop checks in AAC_SETUP.md.
