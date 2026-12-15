#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python=../.venv-live/bin/python
if [[ ! -x "$python" ]] || ! "$python" -c 'import numpy, sounddevice' 2>/dev/null; then
    python=.venv/bin/python
    if [[ ! -x "$python" ]]; then
        python3.12 -m venv .venv >&2
    fi
    if ! "$python" -c 'import numpy, sounddevice' 2>/dev/null; then
        "$python" -m pip install --disable-pip-version-check -r requirements.txt >&2
    fi
fi
exec "$python" listen.py "$@"
