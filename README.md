# Continuum

Start with [AAC setup and controls for Fedora and Windows](AAC_SETUP.md). The [Windows launcher](scripts/start_aac.cmd) is also available. See the [four-choice AAC implementation plan](AAC_IMPLEMENTATION_PLAN.md) for the current EyeGestures work and [project status](STATUS.md) for completed tests and outstanding checks. The sections below cover the facial cue pipeline.

Try the [caregiver alert demo](AAC_SETUP.md#caregiver-alert-demo) with `python run_aac.py --demo` and F9. This stays local.

Open the [final hackathon demo UI](AAC_SETUP.md#final-hackathon-demo) with `python3 run_aac.py --hackathon`.

## Caregiver activity and reports

The AAC board records requests, possible distress cues, responses and alert outcomes in `data/continuum.db`. With cue monitoring enabled, it also records short intervals of usable monitoring and insufficient evidence. Closing the app between intervals can leave a partial interval unrecorded. Overnight and application-off periods remain unrecorded. The app generates missing daily reports for completed days at startup and after local midnight while running.

Run these from the project root. On Windows use `python` in place of `python3`.

```bash
python3 run_reports.py --demo report
python3 run_reports.py --demo report 2026-12
python3 run_reports.py --demo catch-up
```

The first demo run creates 10 fictional events across today and yesterday in `data/testing/report-demo.db`. Reruns reuse that dataset. Choose a date or month matching the seeded dates. Reports are saved as JSON and printable HTML under `data/testing/reports/`. Open HTML in a browser and choose **Print → Save as PDF**. Monthly reports show recorded dates and cue/help counts. Reports use the computer's local calendar.

For supervised local recordkeeping, these commands write to the live journal and generate reports under `data/reports/`. Only record an activity after a caregiver confirms it. Options include `WATER_CONSUMED`, `MEAL_RECORDED`, `MEDICATION_RECORDED` and `REPOSITION_COMPLETED`.

```bash
python3 run_reports.py log WATER_CONSUMED --ml 150
python3 run_reports.py report
python3 run_reports.py report 2026-12
python3 run_reports.py catch-up
```

### Gemini commentary for the fictional demo

Set `GEMINI_API_KEY` privately in your shell environment, then run:

```bash
python3 run_reports.py --demo report --gemini
```

Only an independently recreated fictional summary is sent. The Gemini response appears in a separate commentary section. The counts, SQLite journal, assistance prompts and delivery decisions remain local and deterministic. If the API is unavailable or the key is missing, the command still saves the local report and returns an error. The default model is `gemini-3.5-flash-lite`. Set `CONTINUUM_GEMINI_MODEL` to select another compatible model. Keep API keys out of Git and chat. See the [Gemini model list](https://ai.google.dev/gemini-api/docs/models).

## M0 SynPAIN acquisition

From the project root, use Python 3.12 and run the pinned acquisition commands.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export PYTHONPATH=src
python -m continuum.dataset --inspect
python -m continuum.dataset --download
python -m continuum.dataset --validate
```

`--inspect` verifies the pinned Hub inventory and downloads the release card, encoding notes and folds. `--download` adds all 5,355 unique still composites. In the pinned snapshot the 40 video-source stills duplicate files in `SynPain/Images/`. The validator checks matching hashes and counts each pair once. Verified cached files are reused. `--validate` runs locally and writes `reports/dataset_validation.json`. It exits with status 1 on a failed check or while visual review is pending.

When the report says `awaiting_visual_review`, open `reports/synpain_contact_sheet.png`. Check that each composite yields two complete portraits of the same synthetic identity, with the neutral portrait on the left and the expressive portrait on the right. Compare the sampled expressions to their source labels and investigate inconsistencies. After the sheet passes review, run:

```bash
python -m continuum.dataset --validate \
  --reviewed-sheet-sha256 "$(sha256sum reports/synpain_contact_sheet.png | cut -d ' ' -f 1)"
```

A passed run writes `data/manifest.csv`. Its `source_path` is relative to `data/raw/synpain/<revision>/`. `neutral_box` and `expressive_box` are JSON arrays in Pillow crop order (left, top, right, bottom). Use the manifest's `split` column for both XGBoost variants and use the same set of successful pairs.

Start M1 with 50 representative pairs after M0 passes. Keep successful vectors in a persistent cache and reuse them in the full extraction pass.

```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
```

## Offline development and webcam

From a desktop terminal run `./scripts/check_webcam.sh --test-mock`. The first run uses Python 3.12 to install the webcam dependencies in `.venv-live` and fetch the official Face Landmarker asset. Later runs reuse both. The camera supplies real tracking and baseline samples. The mock predictor supplies a fixed 0.9 score for event testing. Press `c` to calibrate for four seconds and `q` to quit. Test profiles and event logs go under `data/testing/`. Omit `--test-mock` for ordinary tracking and calibration with the default profile.

Run the offline suite with the existing Python environment. Core fixture checks use `unittest`. NumPy enables RGB/BGR and crop-cache tests. XGBoost and scikit-learn enable the native model test, which uses artificial data in a temporary directory.

```bash
export PYTHONPATH=src
.venv/bin/python -m unittest discover -s tests -v
```

For the combined CPU setup, use the following command from the project root. It installs the webcam dependencies, CPU XGBoost and scikit-learn in `.venv-live`, runs the automated tests including the artificial model round trip, then starts the mock webcam check. The launcher does not request SynPAIN. Use `.venv-live/bin/python` for subsequent extraction and training commands with these packages.

```bash
./scripts/check_webcam.sh --with-training --test-mock
```

Place the official MediaPipe Face Landmarker asset at `artifacts/face_landmarker.task`. The extractor hashes the local asset and records the installed MediaPipe version in its feature schema. A standalone smoke test can use a local, consenting or synthetic **non-SynPAIN** image. [MediaPipe Python guide](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker?tab=Python) · [XGBoost installation](https://xgboost.readthedocs.io/en/stable/install.html)

```bash
.venv/bin/python -m continuum.extractor --image /path/to/local-portrait.jpg --asset artifacts/face_landmarker.task
.venv/bin/python -m continuum.webcam --asset artifacts/face_landmarker.task --camera 0 --mode personalised
```

In the webcam window, press `c` when ready to hold a comfortable neutral expression, `r` to reset the saved profile, `g` or `p` to select a model, `h` for a local explicit demo help event, and `q` to quit. The app can show valid observations and calibrate before a model is available, with inference status `insufficient evidence`. Baseline profiles contain derived coefficients and schema metadata. Frames are processed in memory. `--test-mock` substitutes a fixed simulated score for integration tests and visibly labels the window and event log.

## After the manual SynPAIN acquisition

Keep the local Hugging Face download folder, including its hidden `.cache/huggingface/download` metadata. Import it offline as more files arrive. If per-file metadata is unavailable, supply a trusted pinned `inventory.json` from the M0 inspection in the source or canonical raw directory.

```bash
export PYTHONPATH=src
.venv-live/bin/python -m continuum.dataset --import-local data/raw/SynPAIN
```

The importer verifies revision and checksums and stages files using hard links where supported. Linked files share their contents, so treat the original files as read-only. Partial imports are resumable. Once all 5,355 pairs and three metadata files are present, run the local `--validate` and contact-sheet review steps above.

Run these commands in order after M0 passes.

```bash
export PYTHONPATH=src
.venv-live/bin/python -m continuum.extractor --smoke --asset artifacts/face_landmarker.task
# Inspect data/processed/features_smoke.json for coverage and rejection reasons.
.venv-live/bin/python -m continuum.extractor --all --asset artifacts/face_landmarker.task
.venv-live/bin/python -m continuum.train --manifest data/manifest.csv --features data/processed/features.csv --artifacts artifacts
.venv-live/bin/python -m continuum.webcam --asset artifacts/face_landmarker.task --models-dir artifacts --camera 0 --mode personalised
```

The identical extraction paths reuse successful neutral and expressive vectors from `data/processed/blendshapes.sqlite3`. The trainer uses the same accepted pairs and manifest splits for both model variants and stores held-out metrics locally.


## Live features, performance and replay

Press `f` to toggle 11 live coefficient bars. The change column shows signed differences when a compatible neutral baseline is loaded. The panel clears on tracking loss. Start with the panel visible and log an optional score trace to a fresh file using the command below. Mock mode uses real tracking and simulated scores. The trace contains monotonic timing, policy settings, scores, pauses and events. It excludes images, landmarks and baseline values.

```bash
export PYTHONPATH=src
./scripts/check_webcam.sh --test-mock --show-features --trace data/testing/session-01.jsonl
.venv-live/bin/python -m continuum.replay --log data/testing/session-01.jsonl
.venv-live/bin/python -m continuum.replay --demo
```

Replay verifies recorded event timing by rerunning the cue policy. Existing event-only JSONL files show a timeline. The demo exercises sustained simulated scores, recovery, cooldown and tracking loss. Replay only prints results. To measure local performance, close the webcam window and run:

```bash
PYTHONPATH=src .venv-live/bin/python -m continuum.benchmark --camera 0 --frames 300 --output reports/camera_benchmark.json
```

Camera throughput includes capture time. Extraction latency covers frame preparation and Face Landmarker processing. CPU usage is measured relative to one logical core.
