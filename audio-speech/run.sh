#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
    python3.12 -m venv .venv >&2
fi
if ! .venv/bin/python -c 'import pocketsphinx, sounddevice' 2>/dev/null; then
    .venv/bin/python -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt >&2
fi
exec .venv/bin/python listen.py
