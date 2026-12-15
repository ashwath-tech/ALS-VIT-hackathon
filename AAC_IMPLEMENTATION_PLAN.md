# Continuum | Four-choice AAC with EyeGestures v4

**Offline implementation plan • EyeGestures 4.0.0 • Four choices per page**

## 01   EyeGestures is the gaze engine

**First build.** Connect EyeGestures v4 to the existing four-tile Python board on Linux. Prove that a person can calibrate, choose each tile and look away without unintended repeats. Keep the board available for physical buttons and spoken digits if gaze is unavailable. Use local functions and anonymous process pipes throughout. No HTTP, browser or web service.

### One job for each component

- **EyeGestures** estimates screen coordinates and provides calibration targets. Its Python wrapper uses MediaPipe Face Landmarker internally. The legacy mapping and proposed four-region classifier are outside the new selection path.
- **Continuum** displays four numbered symbol tiles, handles hit testing and dwell, and routes all input methods to the same phrases. Keep the old gaze program intact as an independent baseline. Do not feed its mapping, filter or calibration profile into EyeGestures.
- **OptiKey** supplies the visual reference. Keep the Windows integration as a second deployment option after the gaze trial. On that route OptiKey renders the same board and takes over dwell. EyeGestures supplies coordinates on either platform.

### Why this order

The user reported a shaky pointer and repeated verification failures. An OptiKey port alone cannot establish that the webcam estimates land on the right tile. Run the gaze trial before spending time maintaining a Windows fork. Use tile highlighting in normal use. Reserve the moving cursor for diagnostics.

**Open-source scope.** Linux is the primary route under the fully open-source requirement. Audit the worker, native engine, model assets, audio files and dependencies before release. A Windows deployment requires a platform exception. Paid trackers and cloud speech are excluded.

**Status.** This is a design and test plan. EyeGestures has not run on this laptop in this session. No accuracy improvement, calibration duration or compatibility with the existing webcam is assumed.

## 02   Package and API checks

### Isolate the runtime

[EyeGestures 4.0.0 on PyPI](https://pypi.org/project/eyeGestures/4.0.0/) declares Python 3.13 or newer despite listing some 3.12 wheels. Use a separate CPython 3.13 environment for the tracker and leave the current Python 3.12 application and its dependencies untouched. The release lists x86-64 wheels for Windows and Linux with glibc 2.34 or newer. Verify the target platform first.

Stage the wheel and dependencies for each target, record hashes and licences and install from an audited local directory using pip with --no-index, --find-links and --require-hashes. Pin eyeGestures==4.0.0. Run pip check, instantiate EyeGestures_v4 and call step on a consenting local test frame. A successful import alone does not exercise the Rust extension.

### Confirm the pinned wheel before wiring the board

The following findings come from the upstream main branch. Compare the installed wheel against the reviewed source, record the matching revision and stop integration on a mismatch until the adapter has tests for the actual interface.

- [Python wrapper](https://github.com/NativeSensors/EyeGestures/blob/main/eyeGestures/__init__.py) calls step(frame, width, height) and returns three items — point, calibration flag and target. The [v4 example](https://github.com/NativeSensors/EyeGestures/blob/main/examples/simple_example_v4.py) follows that pattern. Reject the older two-event interface shown elsewhere in the README.
- [Face finder](https://github.com/NativeSensors/EyeGestures/blob/main/eyeGestures/face.py) converts BGR to RGB internally. The example also converts before calling step. Inspect the pinned code and test a known colour frame at the detector boundary. For the reviewed finder, pass OpenCV BGR directly. Convert once and verify mirroring with asymmetric targets.
- [Rust gaze engine](https://github.com/NativeSensors/EyeGestures/blob/main/engine/src/eyegestures.rs) averages up to 20 predictions and can trigger additional calibration. Measure lag at the actual frame rate before adding any smoothing. Read the calibration flag on every frame.

**First gate.** Demonstrate one local valid result, a no-face result, correct target placement and a clean worker exit under network monitoring. Keep selection disabled during this test.

## 03   One board and one selection path

### Four fixed choices

Use a two-by-two grid. Each large tile has a high-contrast background, a numeral, an original pictogram, a short label and a visible selected state. Distinguish progress and completion by shape as well as colour. These captions are examples to review with the communicator.

- **1 • Upper left • Help** — Bell symbol. Output “I need help.”
- **2 • Upper right • Water** — Cup symbol. Output “I would like water.”
- **3 • Lower left • Reposition** — Bed symbol. Output “Please help me change position.”
- **4 • Lower right • Yes** — Check mark. Output “Yes.”

Keep the current mode, sensor readiness and last phrase in a non-selectable strip. Use equal gaps and preserve all positions across mode changes. The four user choices are the only active tiles. No mode toolbar occupies another choice.

### Proposed implementation

- **Board definition.** Store a local `board.json` with a revision and exactly four unique IDs, row, column, label, icon and phrase. Reject missing assets, duplicate positions and unknown actions. Generate the Python grid and optional OptiKey XML from the same records. Never derive identity from translated labels.
- **Controller.** Add a controller under src/continuum/aac/ with a single try_select entry point. Check readiness, source, digit, board revision, mode generation, sequence and release state on the UI thread. Use a monotonic clock. Ignore queued events from a previous board or input mode.

- **Output.** Resolve the phrase once, highlight the tile and show the message. For the first build play locally recorded, openly licensed phrase audio or use a verified local speech synthesizer. Do not also execute the keyboard's default action. Do not type digits into unrelated applications.
- **Message state.** Preserve the current board, draft and most recent selection across changes. The initial page speaks one phrase at a time. Add sentence composition and categories only after selection and switching work.

**Example.** A gaze dwell on Water, a physical 2, and the spoken word “two” all invoke the action for ID 2. Each individual input should produce exactly one visible selection and one phrase.

## 04   Calibration and safe selection

### Worker contract

Add a tracker worker under eye-gaze/ and a reader under src/continuum/aac/. The board sends the drawable width, height and session ID at startup. The worker owns the webcam and writes bounded, newline-delimited JSON to a dedicated pipe. Keep library output on stderr. Include session, sequence, monotonic capture time, dimensions, state, point and target. Never send frames. Drain continuously and retain only the newest sample.

Use the same host monotonic timebase in both processes and test it across runtimes. Normalize positions using the exact step dimensions. Reject nonfinite or out-of-range values. Account for window origin, scaling and letterboxing once. On resize, display change or camera switch, discard old points and construct a fresh engine. The reviewed reset method only clears a counter.

### Calibration and selection states

1. **Calibrating.** Render the target supplied by EyeGestures. Disable phrase output and clear progress. The reviewed Rust engine starts with a calibration counter limit of 25 and can extend it. Four AAC choices do not imply four calibration targets. Offer cancel and switch at any time. Explain prolonged calibration and offer another mode after 30 seconds.
2. **Verifying.** Once calibration ends, prompt the centre and each tile in a fresh order. Show no committed output. Check that centre gaze lands in the gap and each tile sustains the configured dwell. Recheck uncertain targets once. Offer restart or switch if verification fails. Re-enter this check after any further calibration.
3. **Armed.** After a fresh neutral observation, enable one-second continuous dwell on a single tile. Highlight after 200 ms. Require 200 ms of valid departure before repeat. Inspect dwell overshoot after a rapid gaze change. Disable selection on renewed calibration.

### Loss of evidence

Missing results, malformed tuples, invalid flags, closed eyes, ambiguous faces, camera errors and samples older than 250 ms cancel dwell. A UI watchdog must clear progress even when the worker hangs. The reviewed wrapper takes the first face and exposes no blink flag in step. Add visibility and blink checks to the same detection pass, configure multiple-face detection and test rejection before live activation. Never treat a blink as release.

## 05   Physical, speech and loudness input

### Physical buttons

Handle top-row 1–4 and numpad 1–4 through a scoped keyboard handler. Map directly to the IDs, independent of pointer location. Trigger once on initial key-down, ignore repeats and require key-up before accepting that button again. Test Num Lock and reject modified shortcuts and simultaneous ambiguous presses.

Use a desktop input backend with key-down and key-up events. Suspend digit capture on focus loss. Require a fresh release after focus returns. Do not capture unrelated typing. For OptiKey, test non-activating window behavior before enabling shortcuts. External USB buttons that emit those digits use this same route.

### Spoken numbers

Reuse `audio-speech/listen.py` and `digits.gram`. The existing program uses PocketSphinx and sounddevice with 16 kHz mono audio. It waits for a completed utterance and returns a digit for an exact recognized word. Its grammar permits sequences so the application can reject a multiword result. A small vocabulary can still misrecognize unrelated sounds.

- Start the installed Python interpreter directly with the script as a child process. Read stdout and stderr asynchronously. Accept one line containing exactly 1–4 after successful exit. Ignore malformed output, nonzero exits and old generations.
- Stop listening before phrase playback. Drain old audio and rearm after playback and a quiet interval. Start with the current one-shot worker. If startup delay is noticeable, keep the decoder alive and add explicit start, cancel and result messages over pipes.
- Check silence, TV speech, overlapping voices, two digits, microphone removal and the user's own pronunciation. Measure false selections. If reliability is poor, offer explicit confirmation or another mode.

### Optional fourth input • sustained sound

Reuse `audio-db/listen.py` with guided four-level calibration. Begin with the existing 1.5-second hold. Use the same digit contract, one microphone owner and a quiet release between selections. Require a compatible profile after a device or gain change. Retain clipping and noise checks. Do not interpret inability to sustain a sound as an answer. Leave this mode off until tested. It adds an input method without changing the four choices.

## 06   Mode changes and offline operation

### Accessible switching

Use F1 for eye, F2 for buttons, F3 for speech and optional F4 for loudness after checking shortcut conflicts. An independent accessible switch or operator command opens a four-choice settings page with Eyes, Buttons, Voice and Back. Offer loudness through an optional Voice submenu containing Spoken digits, Sound levels, Back and Cancel. Reserve a separate physical help shortcut that bypasses input mode, calibration and classifier state.

1. On a change request, preserve the message. Disarm selection and increment the mode generation before doing asynchronous work.
2. Cancel fixation, clear held keys, stop accepting old results, close the microphone or camera if no longer needed and wait for cleanup. A blocked worker must have a bounded shutdown and termination path.
3. Start the requested adapter. Test readiness with a non-committing preview. Require release or fresh input before activating a tile. Display the active source continuously.
4. If setup fails, keep the message visible and offer a verified fallback. Do not infer a choice. Keep the independent help path available. A keyboard operator must be able to recover even after camera or microphone failure.

### No HTTP, including localhost

The parent process launches local workers with fixed executable paths and redirected standard streams. Use anonymous OS pipes for commands and results. The board dispatches actions within its own process. There is no web API, local web server, browser, WebSocket, network socket or simulated click relay in the proposed selection path.

Prepare audited packages and models in advance. For an entirely disconnected installation, transfer verified source archives, wheels and build dependencies from removable media. Use offline package sources and disable package checks. The current shell launchers can attempt installation and should not be runtime entry points.

Inspect the pinned build for update checks, plugin discovery, downloads, telemetry and remote speech options. Disable or remove those paths. Test cold start, calibration, each input, failures and shutdown with networking blocked. Monitor application and child-process network attempts, including loopback. An offline success alone does not establish zero attempted requests.

### Camera and privacy

Keep one camera owner. Pause concurrent facial cue capture until a shared extractor passes schema and tracking tests. Show monitoring unavailable while paused. A tracking outage means insufficient evidence. Log only necessary test events with consent. Keep profiles local. No raw audio, video, spoken transcripts or keystroke history in routine logs.

## 07   Open-source audit and OptiKey

### Release checks

- **EyeGestures.** The [repository](https://github.com/NativeSensors/EyeGestures) and PyPI identify GPLv3. Inventory the Python code, [Rust engine source](https://github.com/NativeSensors/EyeGestures/tree/main/engine/src), native extension and dependencies. Retain licence notices, matching source and build instructions. Verify the licence for each item shipped.
- **Offline model.** Set EYEGESTURES_FACE_LANDMARKER_MODEL to the absolute path of artifacts/face_landmarker.task before starting the engine. Verify the file and its approved SHA-256 before import. Check that the installed finder honors the variable. The reviewed finder can download a model if no local path is supplied. Remove that fallback in the packaged build and test that missing assets disable only gaze.

- **Symbols.** [OptiKey Symbol](https://www.optikey.org/applications/optikey-symbol) uses CommuniKate 20. Reuse the interaction style. Create four original vector symbols and release them under an open licence such as CC0. Keep editable source and authorship records. Do not assume the software licence covers third-party artwork.
- **Voice.** The local [PocketSphinx](https://github.com/cmusphinx/pocketsphinx) 5.0.4 package and English acoustic model carry permissive redistribution notices. Preserve them. Check the pronunciation dictionary and every shipped model separately. Include [sounddevice](https://github.com/spatialaudio/python-sounddevice), its PortAudio runtime and all transitive packages in the inventory.
- **Gaze.** [MediaPipe](https://github.com/google-ai-edge/mediapipe) code is Apache-2.0. Verify the exact Face Landmarker task bundle and its embedded assets separately. The current source URL and hash identify a file, not its reuse terms. Hold back the webcam feature from a strict open-source release if the model cannot be cleared. Continue with physical and verified voice inputs.
- **Output.** Start with original, openly licensed recordings of the four phrases. For editable text, evaluate [eSpeak NG](https://github.com/espeak-ng/espeak-ng) with locally audited voice data. Exclude proprietary speech voices, paid trackers and trialware.

### Optional Windows integration

Reuse the same point worker and four-key definitions. [OptiKeyApp.cs](https://github.com/OptiKey/OptiKey/blob/main/src/JuliusSweetland.OptiKey.Core/OptiKeyApp.cs) separates point input from key fixation. Use a local C# adapter in a [GPLv3 OptiKey fork](https://github.com/OptiKey/OptiKey/blob/main/LICENSE.txt) to map positions into screen coordinates. Show the calibration target on the same display. Explicitly suspend and clear fixation on invalid or calibrating states. Use native key dwell only. Route digits and speech directly to the same four actions. Audit bundled tracker binaries. Re-run all acceptance tests before deployment.

## 08   Delivery and verification

### Implementation order

1. **Worker proof.** Verify 3.13 dependencies, licence inventory, native execution, local model path, colour conversion and network isolation. Add recorded protocol fixtures with synthetic coordinates only.
2. **Adapter tests.** Replay calibration, target changes, invalid frames, multiple faces, renewed calibration, lost workers, old sessions and delayed samples. Test corner mapping, gutters, release and a gaze change immediately before dwell completes.
3. **First live trial.** Use EyeGestures on the four-tile Linux board. Test drift, natural head movement and glasses. Compare the same prompts with the existing standalone gaze tool. Report failure to finish calibration alongside successful attempts.
4. **Input parity.** Integrate buttons and speech. Test all six directed mode changes, including mid-utterance, mid-dwell and held keys. Unplug devices and verify recovery. Add optional loudness last. Repeat across all twelve transitions if enabled.
5. **Later integration.** Consider OptiKey after the trial. A future assistance page has Yes, No, Unsure and Back. Restore the previous message. No caregiver transport is part of this implementation.

### Acceptance criteria

Use 20 randomized prompted selections per mode, five per tile. Record correct first choices, wrong tiles, timeouts, median latency and unintended choices during two minutes of rest. Record retries and time to complete calibration. Compare identical prompt sequences with the standalone gaze prototype.

Proposed pilot targets are at least 18 correct first selections out of 20 per mode and median latency below two seconds. Require zero duplicates or stale selections in scripted tests, no selection on tracking loss and zero observed HTTP attempts. These are engineering goals. Report actual results and any inaccessible mode separately.

### Evidence at report time

Linux controlled tests passed for the existing components. The legacy gaze suite passed 15 tests, speech passed 2 and loudness passed 14. These 31 tests cover isolated behavior, including simulated inputs. They do not measure live recognition accuracy. EyeGestures execution, network isolation, integrated switching and live trials remain unverified.

**Final demonstration.** Select Water with EyeGestures, switch to buttons and press 2 while looking at Help, then switch to speech and say “two.” Each trial should speak Water once on the same board.
