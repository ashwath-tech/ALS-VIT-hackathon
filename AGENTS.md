# Continuum — Codex working instructions

Read [AAC_IMPLEMENTATION_PLAN.md](AAC_IMPLEMENTATION_PLAN.md) and [STATUS.md](STATUS.md) before making changes. The current objective is an offline four-choice AAC board with EyeGestures v4, physical buttons and spoken digits. See [README.md](README.md) for the existing SynPAIN and facial cue pipeline.

## Operating rules
- Inspect the repository, OS, Python version, available disk and dependencies first. Preserve the existing Python 3.12 environment and isolate EyeGestures in a project-local Python 3.13 environment. Pin tested dependencies after a successful smoke test.
- Follow the AAC plan's implementation order. Preserve M0–M4 validation gates when changing the facial cue pipeline. Run real commands and tests after each milestone. Do not scaffold unrelated services or claim success without actual outputs.
- Keep AAC processing local and free of HTTP requests. Use one camera owner at a time. Cancel dwell on tracking loss, calibration or input changes. Preserve the message and keep physical help available.
- Use official SynPAIN files and documented labels. Never invent labels, silently substitute synthetic numeric rows, or use the Hugging Face viewer's generic class label as ground truth. Stop training if label or pair integrity is uncertain; report the blocker.
- Keep one shared, versioned feature extraction and transformation contract for training and inference. Keep paired identities together in splits; report held-out metrics and failures honestly.
- Keep raw data, personal webcam recordings, model binaries and secrets out of Git by default. No patient footage leaves the device. Never record real patients for the hackathon without appropriate consent and approvals.
- Use `possible distress cue`, `no observed cue`, and `insufficient evidence`; never diagnose pain or motor-neuron loss. Synthetic validation is not clinical validation. Missing face or missing response is not reassurance.
- Keep critical alert handling deterministic and independent of Qwen and ElevenLabs. A patient-confirmed help request must not depend on the classifier. Never infer patient intent from an absent response.
- At each milestone update `STATUS.md` with commands run, outputs, metrics, files, blockers and next step. Maintain small testable modules, useful logs, and reproducible commands.
