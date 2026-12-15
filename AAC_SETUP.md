# Continuum AAC on Fedora and Windows

Use a fresh checkout on each computer. The board, buttons, voice and EyeGestures worker run locally. The cue monitor and OptiKey are separate from this application. These commands target x86-64.

## Fedora Workstation

Run the following from the repository root in a desktop terminal. The first two commands need internet access for a new installation.

```bash
sudo dnf install uv portaudio pipewire-alsa libglvnd-glx libglvnd-egl libglvnd-gles
python3 setup_aac.py
python3 run_aac.py
```

Setup uses [uv](https://packages.fedoraproject.org/pkgs/uv/uv/) to provide CPython 3.12 with Tk and CPython 3.13 for gaze. It creates local environments, downloads platform-specific wheels, checks hashes, installs from the staged files, verifies the Face Landmarker bundle and runs a camera-free test. Keep the managed Python installations available. Audio uses [PortAudio](https://packages.fedoraproject.org/pkgs/portaudio/portaudio/) with [PipeWire's ALSA support](https://packages.fedoraproject.org/pkgs/pipewire/pipewire-alsa/). OpenCV and MediaPipe need the [GLX](https://packages.fedoraproject.org/pkgs/libglvnd/libglvnd-glx/), [EGL](https://packages.fedoraproject.org/pkgs/libglvnd/libglvnd-egl/) and [GLES](https://packages.fedoraproject.org/pkgs/libglvnd/libglvnd-gles/) libraries.

After setup, use only `python3 run_aac.py`. To enable gaze selections after testing the preview, launch with `python3 run_aac.py --enable-gaze`. Select another camera with `--camera 1` if needed.

## Windows

Install x64 CPython 3.12 with Tcl/Tk and 3.13 with the Python launcher. From PowerShell run `python setup_aac.py` once, then `python run_aac.py`. The [Windows launcher](scripts/start_aac.cmd) and [Windows instructions](AAC_WINDOWS.md) remain available.

## Final hackathon demo

Close the standalone webcam app, then launch from the project root.

```bash
python3 run_aac.py --hackathon
```

On Windows run `python run_aac.py --hackathon` or `scripts\start_aac.cmd --hackathon`. The demo opens fullscreen to keep the gaze targets in fixed positions. It enables live generic XGBoost monitoring, verified EyeGestures selection, keyboard, spoken digits, local speech and fictional ntfy alerts. Add `--monitor personalised` if you have a compatible neutral baseline and want that model instead. Live monitoring requires the existing `.venv-live` model runtime and artifact bundle.

- Use **Eyes**, **Keyboard** or **Voice** to change input. Select Help or press F12 to alert immediately. **Simulate cue** opens the timed confirmation even if the live model score is below threshold.
- Use **Caregiver alerts** to copy the subscription topic, inspect the most recent attempts and deliberately send a fictional Help alert. The first run uses the saved topic or the configured environment override, or creates a new topic locally if needed. Verify delivery on the phone.
- Use **Reports** for a local daily or monthly report, caregiver-confirmed activity logging, or a **Gemini summary**. The local report uses the demo journal. Gemini uses the separate fictional fixture and reads the key from `GEMINI_API_KEY` or the Git-ignored `.env.gemini`. It requires internet access. The caregiver window temporarily pauses board input and camera monitoring. Close it to return to the four AAC tiles.
- Calibrate once after entering **Eyes**, then pass the target checks. To verify reuse, select Water, switch to Keyboard and Voice, then return to Eyes. You should see the centre dot and resume selection without the full calibration sequence. Repeat after opening and closing Reports. F5 deliberately starts fresh calibration. Closing the whole app ends the session. A changed display geometry, an exited tracker or extra targets requested by EyeGestures can still require calibration.
- Press Escape in Keyboard mode to close the demo.

## Controls

| Key | Action |
| --- | --- |
| F1 | Start or resume Eyes. Follow the gold dot. Gaze output requires `--enable-gaze`. |
| F2 | Buttons. Use 1–4 for Help, Water, Reposition and Yes. Turn Num Lock on for the keypad. |
| F3 | Voice. Wait for Listening and say one, two, three or four. |
| F5 | Start fresh gaze calibration. |
| F6 | Cycle available microphones in Voice mode. |
| F8 | Open settings and choose with 1–4. |
| F12 | Display and speak Help while the board is focused. Local unless --demo-ntfy is enabled. |
| Space | Retry a missed verification target. |
| Esc | Leave settings or a sensor mode. Close from Buttons. |

Position the window before calibration. For one person per app session, switching modes releases the camera and keeps the calibration in memory. On return, look at the centre dot to resume. Moving or resizing the window, sensor failure or additional engine calibration can require more dots. Closing the window clears the session. Use F5 for another person or a changed setup.

## Caregiver alert demo

The default board stays offline. Start a local rehearsal on Fedora with `python3 run_aac.py --demo --response-seconds 10` or on Windows with `python run_aac.py --demo --response-seconds 10`. Add `--enable-gaze` only for supervised gaze selection after verification.

1. Select Water. Press F9 to simulate a possible distress cue. F9 works only in a demo. The previous phrase should stay visible.
2. Use the current input to choose **1 Yes**, **2 No**, **3 Unsure** or **4 More time**. Yes and Unsure request a check-in. No closes the prompt. More time adds one response window once. F1–F3 can switch inputs without restarting the timer.
3. Try F9 again and let the countdown expire. No response requests an automatic check-in. The default is 30 seconds. Loss of focus pauses input but the timer continues. Keep the app running. An unresolved prompt resumes on the next launch with the same database, including an overdue timeout.
4. Normal Help (tile 1) and focused F12 bypass confirmation. Normal tile 4 is a spoken Yes only. Local alerts show a warning and request the system bell. Verify the sound on the laptop.

### Optional phone notification

**The topic on the phone must exactly match the laptop output**, including every hyphen. Use only the topic name, with no URL, quotes or spaces. The app now saves a short random topic in `data/testing/ntfy-topic.txt` and reuses it on this computer. Keep that file private. The older `CONTINUUM_NTFY_TOPIC` variable takes priority if set. Clear it as shown below to switch to the new format.

**1. Show your topic.** From the project root, use one of the following.

Fedora:

```bash
unset CONTINUUM_NTFY_TOPIC
python3 run_aac.py --ntfy-topic
```

Windows PowerShell:

```powershell
Remove-Item Env:CONTINUUM_NTFY_TOPIC -ErrorAction SilentlyContinue
python run_aac.py --ntfy-topic
```

**2. Subscribe on the phone.** Install the [ntfy app](https://docs.ntfy.sh/subscribe/phone/), enable notifications and add a subscription on the default server `ntfy.sh`. Enter the printed name, which starts with `aac-` and has four groups of four characters. Keep the phone connected. It can use mobile data while the laptop uses public Wi-Fi. Anyone with the topic can subscribe or publish, so use fictional demonstrations only. Never share a screenshot of the topic.

**3. Start the demo.** Run `python3 run_aac.py --demo-ntfy --response-seconds 10` on Fedora or `python run_aac.py --demo-ntfy --response-seconds 10` on Windows. Check that the board shows **DEMO ntfy**, keep it focused and use F2 for buttons. Only the separate demo publisher sends HTTPS requests. Its messages contain fixed fictional text.

**4. Verify both ends.** Start each F9 test from the normal board. Wait for each result before continuing.

| Action | Expected new phone notifications |
| --- | --- |
| Press F12 once | One immediate demo Help alert |
| F9, then 2 (No) | None, even after the 10-second deadline |
| F9, then 1 (Yes) | One check-in request |
| F9, then 3 (Unsure) | One check-in marked unsure |
| F9, no response | One no-response alert after about 10 seconds |
| F9, then 4 (More time) once, no further response | One no-response alert after about 20 seconds total |

For this sequence expect **five** new alerts. Check the phone for the title **Continuum - fictional demo**. From a second terminal in the same checkout with the old variable unset, run `python3 run_aac.py --ntfy-status` (Windows uses `python`). It reads the five most recently updated alerts for this topic in UTC without sending anything. A declined prompt creates no outbox row.

**Troubleshooting.** `submitted` means the server accepted the request. Verify receipt separately in the phone app. If missing, compare the phone subscription to `--ntfy-topic`, check server, connection, notification permissions and Do Not Disturb. Server caching is disabled, so reconnecting will not replay a missed notification. Try a fresh F12 after reconnecting. For `pending` or `failed`, check the laptop's internet access and captive portal. For `unknown`, check the phone before repeating the test. To rotate a disclosed topic, close the board, move the saved topic file aside, run `--ntfy-topic` again and subscribe to the new value. Previous alerts stay with the old topic.

The publisher tries at most three times for connection failures or HTTP 429 responses. Ambiguous transmission outcomes remain unknown, including a crash after claiming an alert. Check locally before initiating another request. No automatic remote delivery occurs while the app is closed. Run one board per database. This is a prototype, not an emergency service.

### Live cue monitoring

Close the standalone webcam app. Use `python3 run_aac.py --monitor personalised --enable-gaze` (Windows uses `python`). For the generic model use `--monitor generic`. The normal command has no remote delivery. Monitoring requires the full gaze setup plus a separate `.venv-live` Python with NumPy and XGBoost and the trained model bundle from [the facial cue pipeline](README.md). Personalised mode requires the matching `data/profiles/default.json`. AAC setup alone does not create these. Run `python3 scripts/check_aac_monitor.py` to check model compatibility with the local fixture.

The selected model's threshold applies after 0.5-second median smoothing and a 1.5-second hold. There is one camera owner. The board shares face coefficients during gaze and uses a monitor-only camera worker in Buttons and Voice. Focus loss releases capture. Expect gaps during calibration, input transitions and camera startup. Insufficient evidence is not reassurance. Live cue sensitivity and false activations require testing.

#### Combined camera and AAC test

Use `python3 run_aac.py --monitor personalised --enable-gaze` on Fedora or `python run_aac.py --monitor personalised --enable-gaze` on Windows. Add `--demo-ntfy` only for the fictional phone demonstration.

1. Start in Buttons mode with a neutral expression. Check that the header shows a score and threshold after the model starts. Press **2** and check that the board speaks Water. Use F3 and say “two” to check voice while monitoring is active.
2. Press F1. Follow the calibration and verification dots, then look at the centre. Check that the cue score updates during gaze tracking. Dwell on Water and check it speaks once.
3. Hold a comfortable acted expression and watch the score. A sustained score at or above threshold should open **Do you need help?**. In Eyes mode, look at the centre first, then select **2 No** to dismiss. The previous phrase should remain visible. Repeat with **1 Yes** or let the timer expire to exercise the alert. If the model stays below threshold, record that outcome. In demo mode F9 can separately exercise the prompt and delivery.
4. Look away from the camera or cover it briefly. Check that the status becomes **insufficient evidence** and gaze does not select a tile. Switch to Buttons to verify Help still works.

SQLite stores event types, UTC epoch timestamps, episode IDs, modes and JSON details locally in `data/continuum.db`. The `prompt`, `outbox` and `attempts` tables store deadlines and notification status. Demo databases are separate under `data/testing/`, with a distinct file for each hashed topic. These are local, unencrypted files. Use a protected OS account. No automatic upload of existing events occurs.

## Checks and recovery

- Launch from a graphical desktop. Tk needs an X display, typically XWayland under Wayland. Keep the board focused.
- The setup smoke deliberately sends blank and two-face images. EyeGestures may print “tracking unavailable” for those frames. Look for the final Ready message.
- If the tracker setup fails, run `python3 setup_aac.py --no-gaze` to prepare Buttons and Voice separately. Use F2 to recover from a sensor error.
- Close other camera apps, including the cue monitor. Check the microphone and output in desktop sound settings. To list PortAudio devices without capturing audio, run `.venv-aac/bin/python -m sounddevice`.
- For an offline rebuild, preinstall both Python versions and system libraries. Transfer the same platform's `artifacts/linux-audio`, `artifacts/linux-gaze` and `artifacts/face_landmarker.task` from a successful setup and run `python3 setup_aac.py --offline`. Windows uses `windows-audio` and `windows-gaze`. Keep the model, virtual environments and wheel directories out of Git.

Optional Fedora checks use synthetic inputs and never open a real camera or microphone. Leave the test window focused for about 30 seconds.

```bash
export PYTHONPATH=src
.venv-aac/bin/python -m unittest discover -s tests -p 'test_aac*.py'
.venv-aac/bin/python -m unittest discover -s audio-speech
.venv-aac/bin/python scripts/check_aac_digits.py
.venv-aac/bin/python scripts/check_aac.py
```

For a live acceptance check, select Water once in each mode. Confirm one spoken phrase each time. Switch back with F1 and check that a centre prompt resumes gaze. See [STATUS.md](STATUS.md) for the test environment and remaining limitations.
