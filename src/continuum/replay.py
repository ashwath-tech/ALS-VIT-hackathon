"""Replay a local score trace through CuePolicy or inspect a historical event log."""

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path

from .policy import CueConfig, CuePolicy


def record(stream, **fields):
    stream.write(json.dumps(fields, allow_nan=False) + "\n")


def start_trace(path, config, mode, mock):
    """Create a new opt-in score trace. Refuse to truncate an earlier session."""
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = path.open("x", encoding="utf-8", buffering=1)
    try:
        record(stream, kind="session", version=1, config=asdict(config), mode=mode, mock=mock)
    except Exception:
        stream.close()
        raise
    return stream


def demo():
    """Deterministic test sequence with recovery, cooldown, lost tracking and a new cue."""
    yield dict(kind="session", version=1, config=asdict(CueConfig(0.65, 0.55)),
               mode="generic", mock=True)
    for step in range(33):
        if 15 <= step < 21:
            score = None
        elif 6 <= step < 9 or 21 <= step < 24:
            score = 0.1
        else:
            score = 0.9
        yield dict(kind="sample", at=step / 2, score=score)


def replay(rows):
    policy = None
    counts = Counter()
    events = []
    samples = 0
    historical = False
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"Invalid record {index}")
        kind = row.get("kind")
        if kind is None and "time_utc" in row and policy is None:
            historical = True
            events.append({key: row[key] for key in ("time_utc", "event", "mock", "mode")})
            continue
        if kind == "session" and index == 1 and row["version"] == 1:
            policy = CuePolicy(CueConfig(**row["config"]))
            mode, mock = row["mode"], row["mock"]
            continue
        if policy is None:
            raise ValueError("Expected a version 1 session header or a webcam event log")
        if kind == "pause":
            policy.pause()
            mode = row["mode"]
            policy.config = CueConfig(**row["config"])
            continue
        if kind == "help":
            event = "PATIENT_HELP_REQUEST"
        elif kind == "sample":
            state = policy.observe(row["at"], row["score"])
            counts[state.status] += 1
            samples += 1
            event = state.event
            if "expected" in row and event != row["expected"]:
                raise ValueError(f"Event mismatch on line {index}: {event} vs {row['expected']}")
        else:
            raise ValueError(f"Unexpected record on line {index}")
        if event:
            events.append(dict(at=row["at"], event=event, mode=mode, mock=mock))
    if historical:
        return {"source": "event history only", "events": events}
    if not samples:
        raise ValueError("No score samples to replay")
    return {"source": "mock replay" if mock else "recorded score replay",
            "samples": samples, "states": dict(counts), "events": events}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Use simulated scores")
    source.add_argument("--log", type=Path, help="JSONL score trace or historical events")
    args = parser.parse_args()
    try:
        if args.demo:
            summary = replay(demo())
        else:
            with args.log.open(encoding="utf-8") as stream:
                summary = replay(json.loads(line) for line in stream if line.strip())
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
