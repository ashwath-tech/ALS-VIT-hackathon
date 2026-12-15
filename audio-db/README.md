# Loudness selection

For personalised boundaries run `./audio-db/run.sh --guided --debug`. After two quiet seconds, produce each level when prompted for 1.5 seconds, pausing between levels. The listener uses the midpoint between each pair of neighbouring medians. This prototype requires a 3 dB gap between medians and 80% of each sample within its band. A failed attempt preserves the existing profile. After saving, use `./audio-db/run.sh` to reuse it. The equal-width calibration below remains available with `--calibrate`.

Use `./audio-db/run.sh --check-mic` to compare two seconds of quiet with five seconds of voice without saving a profile. Use `./audio-db/run.sh --list-devices` and add `--device 2` (replace 2 with the input index) to select a microphone. Use the same index for calibration and listening. Explicitly selected inputs have separate profiles.

From the project root, run `./audio-db/run.sh --debug`. The launcher reuses the project's live environment when available. Otherwise it creates a Python 3.12 virtual environment and installs NumPy and sounddevice. Linux requires PortAudio and a working default input device.

1. Stay quiet for two seconds.
2. When prompted, sustain your loudest comfortable sound for three seconds to establish level 4. Calibration waits for sound onset and checks rolling three-second windows for up to 15 seconds. Use `--debug` to compare microphone levels with the noise gate.
3. Pause for at least 0.4 seconds. Wait for the listening prompt.
4. Hold a sound at the desired loudness for 1.5 seconds. The listener prints one digit and exits.

Use `./audio-db/run.sh --seconds 2.5` to change the hold duration. Use `./audio-db/run.sh --calibrate` after changing microphone, gain, microphone distance or room. Ctrl+C cancels. Prompts and debug levels go to stderr. Only the resulting digit goes to stdout.

The listener measures microphone-relative RMS dBFS in 50 ms windows. The gate is 6 dB above the 95th percentile of room noise, with a minimum of -75 dBFS. The upper reference is the 90th percentile of the loud sample. Automatic calibration requires 12 dB of usable range and 70% usable reference windows above the gate. Both calibration modes tolerate isolated peaks. They skip 50 ms windows with at least 5% of samples near full scale. After 200 ms of continuous saturation, ease off and continue the same step within its 15-second timeout. The span is divided into four equal dB ranges, from 1 (softest) to 4 (loudest). Sound above the reference also selects 4.

The median of active windows determines the digit. Gaps up to 150 ms pause the timer. Longer gaps clear it. Sustained background sound can trigger a selection. Only the two calibration levels are saved in `data/audio-db/calibration.json`. Audio stays in memory.

Run the controlled tests with `.venv-live/bin/python -m unittest discover -s audio-db -v`.
