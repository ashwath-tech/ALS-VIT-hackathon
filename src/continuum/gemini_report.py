"""Optional cloud commentary on a freshly generated fictional report."""

import http.client
import json
import os
import re
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from .reporting import aggregate, seed


def fictional_commentary(period, *, expected=None, fixture_day=None):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise ValueError("GEMINI_API_KEY is missing")
    model = os.environ.get("CONTINUUM_GEMINI_MODEL", "gemini-3.5-flash-lite")
    if not re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", model):
        raise ValueError("Invalid Gemini model name")
    # The cloud adapter has no input path for an existing database or local records.
    with TemporaryDirectory() as folder:
        path = Path(folder) / "fictional.db"
        seed(path, fixture_day)
        db = sqlite3.connect(path)
        try:
            summary = aggregate(db, period, fictional=True)
        finally:
            db.close()
    if expected is not None and summary != expected:
        raise ValueError("The stored demo differs from the current fictional fixture")
    if not summary["event_counts"]:
        raise ValueError("The fictional fixture has no records in that period")
    prompt = (
        "Write a short paragraph for a caregiver about this fictional AAC demo. "
        "Use only the supplied counts. Distinguish requests from completed activities, "
        "possible distress cues from confirmed help, and local alerts from phone receipt. "
        "Explain what is known and what was unrecorded. No diagnosis, medical advice, "
        "or inference from a missed response. Plain text only.\n"
        + json.dumps(summary, allow_nan=False)
    )
    connection = http.client.HTTPSConnection("generativelanguage.googleapis.com", timeout=20)
    try:
        connection.request(
            "POST", f"/v1beta/models/{model}:generateContent",
            json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"maxOutputTokens": 1024}}).encode(),
            {"Content-Type": "application/json", "x-goog-api-key": key},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Gemini returned HTTP {response.status}")
        data = json.loads(response.read(65536))
        candidate = data["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            raise RuntimeError("Gemini did not finish the report")
        text = "\n".join(part["text"] for part in candidate["content"]["parts"]
                         if "text" in part and not part.get("thought")).strip()
        if not text or len(text) > 4000:
            raise RuntimeError("Gemini returned invalid commentary")
        return text
    except (KeyError, IndexError, TypeError, UnicodeError, json.JSONDecodeError) as error:
        raise RuntimeError("Gemini returned an unreadable response") from error
    except (OSError, http.client.HTTPException) as error:
        raise RuntimeError("Gemini connection failed") from error
    finally:
        connection.close()
