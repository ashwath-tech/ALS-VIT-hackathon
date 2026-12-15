#!/usr/bin/env bash
# Run from a desktop terminal. Keep the offline headless OpenCV environment usable.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=src
python=.venv-live/bin/python
asset=artifacts/face_landmarker.task
url=https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task

if [[ ! -x "$python" ]]; then
    python3.12 -m venv .venv-live
fi
check_cpu=false
if [[ ${1:-} == --with-training ]]; then
    shift
    check_cpu=true
    # Use the CPU wheel explicitly to avoid pulling GPU runtime packages.
    "$python" -m pip install --only-binary=:all: mediapipe opencv-contrib-python numpy \
        xgboost-cpu scikit-learn pillow huggingface-hub
elif ! "$python" -c 'import mediapipe, cv2, numpy' 2>/dev/null; then
    "$python" -m pip install --only-binary=:all: mediapipe opencv-contrib-python numpy
fi
"$python" -m pip check
if [[ "$check_cpu" == true ]]; then
    "$python" -c 'import cv2, mediapipe, sklearn, xgboost; print("OpenCV", cv2.__version__, "MediaPipe", mediapipe.__version__, "scikit-learn", sklearn.__version__, "XGBoost", xgboost.__version__)'
    "$python" -m unittest discover -s tests -v
fi
if [[ ! -s "$asset" ]]; then
    mkdir -p artifacts
    candidate=$(mktemp artifacts/face_landmarker.XXXXXX.task)
    trap 'rm -f "$candidate"' EXIT
    curl --fail --location --retry 2 --connect-timeout 10 --output "$candidate" "$url"
    "$python" - "$candidate" <<'PY'
from continuum.extractor import FaceExtractor
import sys
with FaceExtractor(sys.argv[1]) as extractor:
    print("Face Landmarker initialized. Asset SHA-256", extractor.asset_sha256)
PY
    mv "$candidate" "$asset"
    printf '%s\n' "$url" > artifacts/face_landmarker.source
fi
echo 'Press c once and hold a comfortable neutral expression. Capture retries up to twice. Press q to quit.'
exec "$python" -m continuum.webcam --asset "$asset" --mode personalised "$@"
