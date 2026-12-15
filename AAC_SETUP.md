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

## Controls

| Key | Action |
| --- | --- |
| F1 | Start or resume Eyes. Follow the gold dot. Gaze output requires `--enable-gaze`. |
| F2 | Buttons. Use 1–4 for Help, Water, Reposition and Yes. Turn Num Lock on for the keypad. |
| F3 | Voice. Wait for Listening and say one, two, three or four. |
| F5 | Start fresh gaze calibration. |
| F6 | Cycle available microphones in Voice mode. |
| F8 | Open settings and choose with 1–4. |
| F12 | Display and speak Help while the board is focused. No remote message is sent. |
| Space | Retry a missed verification target. |
| Esc | Leave settings or a sensor mode. Close from Buttons. |

Position the window before calibration. For one person per app session, switching modes releases the camera and keeps the calibration in memory. On return, look at the centre dot to resume. Moving or resizing the window, sensor failure or additional engine calibration can require more dots. Closing the window clears the session. Use F5 for another person or a changed setup.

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
