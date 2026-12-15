# Continuum — Codex working instructions

Read `IMPLEMENTATION_HANDOFF.md` before making changes. It supersedes earlier architecture documents for the hackathon MVP. The immediate objective is a real, locally running SynPAIN → MediaPipe → XGBoost → webcam facial distress-cue prototype, not a complete healthcare platform.

## Operating rules
- Inspect the existing repository, OS, Python version, available disk and dependencies first; preserve existing work. Use a project-local virtual environment; prefer Python 3.11 or 3.12 if compatible with installed MediaPipe wheels. Pin tested dependencies after a successful smoke test.
- Implement M0–M4 in order. Run real commands and tests after each milestone. Do not scaffold unrelated frontend/backend/cloud services yet. Do not claim success without actual outputs.
- Use official SynPAIN files and documented labels. Never invent labels, silently substitute synthetic numeric rows, or use the Hugging Face viewer's generic class label as ground truth. Stop training if label or pair integrity is uncertain; report the blocker.
- Keep one shared, versioned feature extraction and transformation contract for training and inference. Keep paired identities together in splits; report held-out metrics and failures honestly.
- Keep raw data, personal webcam recordings, model binaries and secrets out of Git by default. No patient footage leaves the device. Never record real patients for the hackathon without appropriate consent and approvals.
- Use `possible distress cue`, `no observed cue`, and `insufficient evidence`; never diagnose pain or motor-neuron loss. Synthetic validation is not clinical validation. Missing face or missing response is not reassurance.
- Keep critical alert handling deterministic and independent of Qwen and ElevenLabs. A patient-confirmed help request must not depend on the classifier. Never infer patient intent from an absent response.
- At each milestone update `STATUS.md` with commands run, outputs, metrics, files, blockers and next step. Maintain small testable modules, useful logs, and reproducible commands.
