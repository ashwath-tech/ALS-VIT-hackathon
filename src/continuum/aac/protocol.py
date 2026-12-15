"""Strict, bounded gaze pipe format. Times are host monotonic seconds."""

import json
import math

LIMIT = 1024


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def pair(p, size):
    return (
        isinstance(p, (list, tuple))
        and len(p) == 2
        and all(number(v) and 0 <= v <= bound for v, bound in zip(p, size))
    )


def classify(result, size):
    if isinstance(result, tuple) and len(result) == 3:
        point, flag, target = result
        if flag is True and pair(target, size):
            return "calibrating", None, target
        if flag is False and pair(point, size):
            return "tracking", point, None
    return "lost", None, None


def decode(line, session, size):
    if len(line) > LIMIT or not line.endswith(b"\n"):
        raise ValueError
    sample = json.loads(line)
    if not isinstance(sample, dict) or not sample:
        raise ValueError
    seq, stamp = sample["seq"], sample["time"]
    if (
        sample["session"] != session
        or sample["size"] != list(size)
        or type(seq) is not int
        or seq < 1
        or not number(stamp)
    ):
        raise ValueError
    state, p, t = sample["state"], sample["point"], sample["target"]
    if state == "tracking" and pair(p, size) and t is None:
        return seq, stamp, state, p
    if state == "calibrating" and pair(t, size) and p is None:
        return seq, stamp, state, t
    if state == "lost" and p is None and t is None:
        return seq, stamp, state, None
    raise ValueError
