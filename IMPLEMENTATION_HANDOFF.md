# Continuum — revised implementation handoff

**Scope:** Hackathon prototype for ALS communication resilience and observable distress cues. **Status:** design, not implemented or clinically validated. This handoff supersedes earlier proposals for a monolithic multimodal XGBoost and OptiKey integration. The name is a working title.

## 1. What we are building
A local bedside application that identifies possible facial distress cues relative to a person's comfortable baseline, then offers an accessible AAC prompt asking whether assistance is needed. The same communication board supports hands, head and eyes; a deterministic controller adapts or verifies alternate inputs when needed. A caregiver receives confirmed help requests, persistent concerning observations or communication/monitoring failure events. The patient can request help at any time, including when the classifier is silent. The system is an adjunct, not a medical monitor or replacement for human checks.

**Immediate deliverable:** a reproducible trained XGBoost artifact and a live webcam demo with baseline capture, smoothed score, visible quality state, and logged cue events. Do not build the rest until this works. CPU-first; no paid GPU or API required for this phase.

## 2. Revised architecture
```mermaid
flowchart TD
  A[SynPAIN official images and metadata] --> B[Validate pairs and labels]
  B --> C[MediaPipe Face Landmarker]
  C --> D[Absolute and paired delta features]
  D --> E[Grouped split and XGBoost training]
  E --> F[Model and schema artifacts]
  G[Webcam] --> H[Shared local perception]
  H --> I[Baseline and same feature transformation]
  I --> J[Face cue inference]
  F --> J
  J --> K[Quality gate and temporal policy]
  H --> L[Hand head eye input adapters]
  K --> M[Accessible confirmation prompt]
  L --> N[Deterministic AAC controller]
  N --> M
  N --> O[Always available help board]
  M --> P[Event manager]
  O --> P
  Q[Optional audio and movement observations] --> K
  P --> R[Caregiver dashboard and local alert]
  P -. asynchronous .-> S[Qwen evidence explanation]
  M -. optional voice .-> T[ElevenLabs or local TTS]
```
Initially use Python + OpenCV for camera and overlay; later React + TypeScript for AAC and caregiver UI, local FastAPI for inference/events, SQLite for profiles and events. Only one owner of the physical camera at a time. In the later browser-owned design send local feature vectors (not raw video) to the Python inference endpoint; validate Python/JS extractor parity before migration. No cloud video. For deployment bind local services to loopback by default; authenticated caregiver transport is a separate integration milestone.

## 3. M0 — environment and dataset verification
Official dataset: https://huggingface.co/datasets/TaatiTeam/SynPAIN ; README https://huggingface.co/datasets/TaatiTeam/SynPAIN/blob/main/README.md ; paper https://arxiv.org/abs/2507.19673 . README lists 5,355 neutral/expressive pairs (10,710 faces), pain and non-pain expressive categories, 40 synthetic videos, metadata `SynPain.txt` and folds `SynPain_folds.txt`. MIT is listed on the dataset card. Verify current repository revision, actual filenames, image dimensions, metadata, fold semantics and licence before use. The README may differ from actual archive counts; report actual inventory.

Use the full still-image release. The official file notes place 5,315 composite JPEGs in `SynPain/Images/` and 40 in `SynPain/Videos/`. Download all 5,355 composites plus the release card, filename encoding and fold lists at the pinned revision. Exclude MP4s and checkpoints. Verify the local inventory, labels, file hashes, image decodes, pair layout, duplicate records and identity splits before M1.

Use the official five identity folds when the local inventory confirms complete nominal identity coverage, disjoint membership and suitable class/demographic coverage. For a fixed 60/20/20 experiment, assign folds 1–3 to training, 4 to validation and 5 to test. Use a deterministic, stratified identity split only if folds are unusable and the identity and label mappings remain verified. Keep one canonical manifest for both model variants. See [README.md](README.md) for acquisition and visual review commands.

## 4. M1 — feature extraction
Use MediaPipe Tasks Face Landmarker (official guide https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker?tab=Python). Download the official compatible `.task` asset, save provenance/version/hash. Configure one face and `output_face_blendshapes=True`. Use RGB uint8 input (convert OpenCV BGR); image mode for initial training and webcam parity; optionally migrate to video mode only after checking equivalence and monotonic timestamps. Reject no-face or ambiguous multi-face observations, malformed images, nonfinite vectors; log failures by class/group. Do not substitute zero for absent faces. Quality checks use face visibility, size and usable landmarks; do not mislabel blendshape scores as tracking confidence.

Use all named blendshape coefficients initially, excluding neutral placeholder if present; define canonical ordering from actual API categories. Persist names and schema version. Example names: browDownLeft, browDownRight, eyeSquintLeft, eyeSquintRight, eyeBlinkLeft, eyeBlinkRight, noseSneerLeft, noseSneerRight, jawOpen, mouthPressLeft, mouthPressRight. These are expression coefficients, not clinical FACS AU measurements. Use one function for train and live feature transformation. Start with a 50-pair smoke run spanning all 40 documented expression and demographic combinations plus 10 additional pairs across the classes and splits. Review extraction quality and rejection reasons before scaling to the full set. Persist every successful feature vector using the source hash, crop coordinates, extractor/schema version and MediaPipe task asset hash as cache inputs. Reuse smoke-run vectors for the full pass. Train both variants on the same accepted pair IDs and split assignments using saved features.

For each pair extract N (neutral) and E (expressive). Model A absolute baseline comparator: E. Model B personalized candidate: concatenate E and (E − N). Optional neutral observations use N and zero delta with label 0 only if metadata establishes neutral comparison; keep with original identity, avoid duplicates and document weighting. Both pain and non-pain expressive samples must be included. Label 1 = documented pain-associated synthetic expression; label 0 = documented non-pain expression/verified neutral. Never label every expressive image as pain. Do not use PSPI calculated from inputs as the target. Save features to Parquet or CSV, with separate metadata columns. No temporal training features from still images; smoothing is a separate inference policy.

## 5. M2 — XGBoost training and evaluation
Use scikit-learn + XGBoost CPU histogram trees. Split by identity/pair family before fitting; use official folds if verified safe, otherwise stratified group split. Train/validation/test roughly 70/15/15 when feasible; no related samples across sets. Compare absolute model versus paired-delta model on the same split. Start with modest depth 3–5, learning rate ~0.05–0.1, 100–300 estimators, fixed seed, early stopping on validation if supported by installed version. Handle imbalance based on training data only. Avoid expensive grid searches. Fit thresholds on validation only, never test. Report class counts, rejection rates, confusion matrix, precision, recall, F1, balanced accuracy and ROC/PR AUC when both classes exist. Report per-group results if sample sizes support them; report limitations. Scores are model outputs, not clinical probabilities; optional calibration using separate held-out validation only.

Export `artifacts/face_model.json` (XGBoost native serialization), `feature_schema.json` (names, ordering, transforms, model variant, extractor version), `thresholds.json`, `metrics.json`, `split_manifest.csv`, and optional absolute comparator. Reload model in fresh process and verify matching inference. Unit tests: feature ordering, pair grouping, split leakage, invalid face, schema mismatch, model round trip. Success = genuine training and held-out evaluation with both classes and usable artifacts, not fabricated accuracy. If results are weak, inspect data and report; do not tune on test.

## 6. M3–M4 — live webcam inference and baseline
Build a simple OpenCV window with score, status, baseline readiness and FPS; keys for calibrate, quit and explicit demo help. Default personalized mode requires a comfortable baseline captured with informed user confirmation; gather ~3–5 seconds of valid samples and take per-feature median. Reject unusable baseline, store only derived values locally with schema/version; allow explicit reset, do not silently update baseline during distress or AAC gestures. Absolute model can be used as clearly labeled non-personalized comparison if available. If neither applicable, return insufficient evidence.

For each frame extract current E, transform exactly as training, predict raw score, smooth across a short window (e.g. median of recent valid scores). Use timestamp-based persistence rather than frame counts. Example prototype policy: validation-selected score threshold sustained for 2 seconds triggers cue event; lower threshold and cooldown reset only after recovery; values are engineering defaults, not clinical thresholds. Invalid face clears stale evidence and dwell timers; sustained loss emits monitoring-unavailable status. Do not classify no-face as no pain. Log event metadata only by default. Test neutral, smile, yawn, deliberate squint, simulated grimace, lighting changes and occlusion with consenting volunteers, without inducing pain. Record observed false activations and latency, distinguish volunteer acting from clinical evidence.

```mermaid
stateDiagram-v2
  [*] --> NeedsBaseline
  NeedsBaseline --> Monitoring: confirmed valid baseline
  Monitoring --> Candidate: score above threshold
  Candidate --> Monitoring: cue clears
  Candidate --> Prompt: sustained cue
  Monitoring --> Unobservable: invalid signal
  Candidate --> Unobservable: invalid signal
  Unobservable --> Monitoring: signal returns
  Prompt --> Monitoring: verified response and cooldown
  Prompt --> Escalate: help or no dependable response
  Escalate --> Monitoring: event logged
```
The initial demo may log `PROMPT_REQUESTED` rather than implement AAC. In final integration, urgent explicit help bypasses all model thresholds, and persistent concerning cues may still prompt caregiver review even after declined help. No response is uncertainty. No observed cue does not establish comfort.

## 7. M5–M7 — minimal custom AAC and adaptive orchestration
No OptiKey dependency. Shared large-button board: help, pain, reposition, other needs, cancel/confirm. A distress prompt offers Yes (call caregiver), No (no help requested), and optional unsure. Preserve existing message and navigation state. Keep help independently reachable. Audio prompt and visible status; do not force interaction during sleep/rest. User-approved inputs and preferences.

Hand: MediaPipe Hand Landmarker, index tip cursor, normalized thumb-index pinch with debounce and release; allow ordinary touch/keyboard as accessibility fallback. Head: Face Landmarker transformation matrix, calibrated yaw/pitch range to screen, dwell selection. Eyes: iris-relative features + head position, calibrated coarse gaze mapping to large targets; MediaPipe does not directly output gaze screen coordinates. Test independently; no claim of infrared-grade accuracy. All three camera inputs share a failure domain; independent physical switch/keyboard or caregiver intervention is required for camera outage. Avoid pinch/gesture fatigue; use patient-specific comfortable range.

```typescript
interface InputSample {
  mode: 'hand' | 'head' | 'eye' | 'switch';
  timestampMs: number;
  x: number | null;
  y: number | null;
  selectEdge: boolean;
  valid: boolean;
}
```
Use a virtual cursor, shared target hit testing, dwell progress, release-to-rearm, and only one active adapter accepting commands. Calibrate via repeated known targets, store success/latency/stability, sensor availability and preference separately. Accuracy is only measured on known targets or verified interactions, not assumed from idle activity. Determine degraded performance using sustained evidence during active interaction; distinguish sensor loss from functional changes. Attempt sensitivity/target size/dwell adjustment first, then offer a previously calibrated alternate and verify with patient; reset cursor/dwell on switch, preserve message. Never force fallback based on missing movement; no automatic diagnosis. Escalate if no usable input during a needed response. Use hysteresis and cooldown. Suppress or tag intentional AAC facial/head movements as potential confounders; do not suppress explicit help or all monitoring indiscriminately.

## 8. M8 — deterministic event management
Events: PATIENT_HELP_REQUEST, POSSIBLE_DISTRESS, PROMPT_DECLINED, COMMUNICATION_UNAVAILABLE, MONITORING_UNAVAILABLE, DEVICE_OFFLINE. Unique event ID, timestamp, source, model/schema version, evidence, quality, response, active mode, delivery status. Store in SQLite, send via authenticated WebSocket/local dashboard, acknowledge, retry idempotently, escalate unacknowledged events; local audible signal if offline. Server heartbeat can detect offline device, but remote delivery is not guaranteed without connectivity. Critical operations never wait for LLM or TTS. Caregiver assessment, not diagnosis.

Example local inference contract (proposed): POST /v1/face/score {schema_version, timestamp_ms, features, baseline, quality}; response {status, score, evidence, model_version}. Reject schema mismatch and invalid values. POST /v1/events accepts typed events; GET /v1/events and WS /v1/events stream; POST /v1/events/{id}/ack. Keep raw video out of payloads. Pydantic validation, dedup and tests.

## 9. M9–M10 — optional extensions
Audio and movement: use local microphone/pose features, baseline-relative unusual vocalization or movement observations with quality checks. Do not claim trained multimodal pain model; SynPAIN supervises face only. Treat missing modalities explicitly. Supplementary evidence can request review under documented deterministic policy, not independently diagnose pain. Track 3 calls for face, sound and movement, so final submission should disclose any unimplemented modality.

Qwen 3.5 0.8B via Adaption is optional report enrichment, not required for M0–M4. Verify currently supported model, training constraints and API before integration. Synthetic structured observations and evidence-grounded outputs are appropriate for SFT; include uncertainty, conflicting evidence, no response and sensor faults. Hold out scenario families, compare base model and templates; validate schema and factual grounding. Deterministic template fallback. ElevenLabs speaks only confirmed patient messages and prompts; cache essential phrases or use local TTS, never require cloud for alerts. Voice cloning requires consent and provider verification. No Gemini in current scope.

## 10. Repository layout and CLI contracts
```text
AGENTS.md
IMPLEMENTATION_HANDOFF.md
STATUS.md
README.md
requirements.txt
.gitignore
configs/default.yaml
src/continuum/{dataset,extractor,features,train,inference,policy,webcam}.py
tests/
data/{raw,processed}/
artifacts/
reports/
```
M0 commands and planned commands for subsequent milestones:
```bash
python -m venv .venv
# activate for your OS; use python -m pip
python -m pip install -r requirements.txt
export PYTHONPATH=src
python -m continuum.dataset --inspect
python -m continuum.dataset --download
python -m continuum.dataset --validate
python -m continuum.extractor --manifest data/manifest.csv
python -m continuum.train --features data/processed/features.csv
python -m continuum.webcam --camera 0
python -m pytest -q
```
Use an installable package (`pyproject.toml`, editable install) or document PYTHONPATH so these commands work. Follow the README's contact-sheet review step before using the manifest for M1. Add resumable extraction and a configurable camera index in their respective milestones. Record tested dependency versions, commands and actual outputs. Use no secrets in source. If GUI cannot run in Codex sandbox, run offline image/video smoke tests and provide exact manual webcam command; do not claim live testing.

## 11. Acceptance gates and priorities
| Gate | Evidence required |
|---|---|
| M0 | Complete local still release, verified labels, counts, licence/revision, contact-sheet review and leakage checks |
| M1 | Real extracted named vectors, rejects logged, cache, schema test |
| M2 | Grouped evaluation, metrics, saved/reloaded model, no leakage |
| M3 | Offline image/video inference; live webcam manual test if hardware available |
| M4 | Baseline capture/reset, invalid signal status, stable cue events |
| M5–7 | Prompt + confirmed responses, hand/head/eye tests, no lost message, verified fallback |
| M8 | Help bypass, no response escalation, sensor loss, duplicate/ack/offline tests |
| M9–10 | Supplementary observations and optional report/voice integrations independent of core |

Prioritize M0–M4 in the first development block. Complete and validate the full still release before the M1 smoke run. No invented data or arbitrary target accuracy. Demonstrate feature extraction, train/test metrics, baseline calibration and simulated cue on webcam; report any failures. Parallelize AAC and backend only after the feature contract is fixed. Do not spend time on polished dashboards before core works.

## 12. Expected outcome and limitations
A reproducible local facial expression classifier trained on synthetic pairs, personalized baseline comparison, temporal cue triggering, and eventual accessible patient confirmation with deterministic escalation. This is a prototype of observable distress cues, not a clinically validated pain detection system for ALS. Synthetic-to-real domain shift, atypical facial expressivity, lighting, intentional gestures and camera failure are major limitations. Future clinical evaluation requires appropriate consent, clinical labels and ALS-specific data. No absence of cues or patient response guarantees safety. The three original innovations remain: baseline-aware distress assessment, adaptive AAC, and caregiver escalation when communication/observation fails.
