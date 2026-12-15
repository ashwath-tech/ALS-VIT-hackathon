"""Local caregiver reports backed by the AAC journal."""

from collections import Counter
from datetime import date, datetime, timedelta
import re
from html import escape
import json
from pathlib import Path
import sqlite3
from statistics import median
import time

from .alerts import ACTIVITIES, RESPONSES, Journal

ACTIVITY_LABELS = {
    "WATER_CONSUMED": "Water consumed",
    "MEAL_RECORDED": "Meal recorded",
    "MEDICATION_RECORDED": "Medication recorded",
    "REPOSITION_COMPLETED": "Reposition completed",
}

EVENT_LABELS = dict(zip(ACTIVITIES, ("Help requests", "Water requests", "Reposition requests", "Standalone Yes selections")))
EVENT_LABELS.update(zip(RESPONSES, ("Help confirmed", "Check-in declined", "Unsure responses", "Time extensions")))
EVENT_LABELS.update({
    "POSSIBLE_DISTRESS": "Possible distress cue episodes",
    "CONFIRMATION_TIMEOUT": "Unanswered prompts",
    "MONITORING_UNAVAILABLE": "Monitoring interruptions",
})


def period_bounds(period):
    """Use the computer's local calendar. Resolve each boundary independently."""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?", period):
        raise ValueError("Expected YYYY-MM-DD or YYYY-MM")
    if len(period) == 7:
        start = date.fromisoformat(period + "-01")
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    else:
        start = date.fromisoformat(period)
        end = start + timedelta(days=1)
    return start, end


def local_epoch(day):
    return datetime.combine(day, datetime.min.time()).timestamp()


def seed(path, day=None):
    """Create a reproducible, separate journal through the same event API as AAC."""
    day = day or date.today()
    now = [local_epoch(day) + 8 * 3600]
    journal = Journal(path, demo=True, wall=lambda: now[0], clock=lambda: now[0])
    try:
        # A single transaction prevents partially seeded data or duplicate rows.
        with journal.db:
            journal.db.execute("BEGIN IMMEDIATE")
            if journal.db.execute("SELECT 1 FROM events LIMIT 1").fetchone():
                return
            today = now[0]
            now[0] = local_epoch(day - timedelta(days=1)) + 9 * 3600
            journal._insert("AAC_WATER_REQUEST", "Buttons", digit=2)
            journal._insert("PATIENT_HELP_REQUEST", "Voice", "fixture-prior-help", digit=1)
            now[0] = today
            journal._insert("AAC_WATER_REQUEST", "Eyes", digit=2)
            now[0] += 30
            journal._insert("ACTIVITY_CONFIRMED", None, activity="WATER_CONSUMED", quantity_ml=150)
            journal._insert("AAC_REPOSITION_REQUEST", "Voice", digit=3)
            now[0] += 30
            journal._insert("POSSIBLE_DISTRESS", "Eyes", "fixture-1", score=.81, threshold=.47)
            now[0] += 8
            journal._insert("DISTRESS_CONFIRMED", "Buttons", "fixture-1")
            now[0] += 30
            journal._insert("POSSIBLE_DISTRESS", "Voice", "fixture-2", score=.76, threshold=.47)
            now[0] += 30
            journal._insert("CONFIRMATION_TIMEOUT", "Voice", "fixture-2")
            journal._insert("MONITORING_COVERAGE", None, valid_seconds=120, unavailable_seconds=30,
                            start_utc=now[0] - 150)
    finally:
        journal.close()


def aggregate(db, period, *, fictional=False):
    start, end = period_bounds(period)
    left, right = map(local_epoch, (start, end))
    result = {
        "schema_version": 1, "period": period, "calendar": "system local",
        "fictional": fictional, "event_counts": {}, "input_counts": {},
        "confirmed_activities": {}, "water_ml": None, "alert_statuses": {},
        "monitoring_seconds": None, "median_response_seconds": None, "days": {},
    }
    counters = Counter()
    inputs = Counter()
    confirmed = Counter()
    response_times = []
    with db:
        db.execute("BEGIN")
        for stamp, kind, mode, detail, cue_at in db.execute(
            """SELECT e.at_utc,e.kind,e.mode,e.detail,
                      (SELECT min(c.at_utc) FROM events c WHERE c.episode=e.episode
                       AND c.kind='POSSIBLE_DISTRESS' AND c.demo=e.demo)
               FROM events e WHERE e.at_utc>=? AND e.at_utc<? AND e.demo=?""",
            (left, right, fictional),
        ):
            if kind == "MONITORING_COVERAGE":
                continue  # Coverage is clipped to period boundaries separately.
            counters[kind] += 1
            day = datetime.fromtimestamp(stamp).date().isoformat()
            daily = result["days"].setdefault(day, {})
            daily[kind] = daily.get(kind, 0) + 1
            if kind in (*ACTIVITIES, *RESPONSES) and mode:
                inputs[mode] += 1
            if kind == "ACTIVITY_CONFIRMED":
                item = json.loads(detail)
                activity = item["activity"]
                confirmed[activity] += 1
                if activity == "WATER_CONSUMED" and "quantity_ml" in item:
                    result["water_ml"] = (result["water_ml"] or 0) + item["quantity_ml"]
            if kind in RESPONSES[:3] and cue_at is not None and stamp >= cue_at:
                response_times.append(stamp - cue_at)
        coverage = Counter()
        for (detail,) in db.execute(
            """SELECT detail FROM events WHERE kind='MONITORING_COVERAGE' AND at_utc>=?
               AND at_utc<? AND demo=?""", (left, right + 60, fictional),
        ):
            item = json.loads(detail)
            for key in ("valid_seconds", "unavailable_seconds"):
                duration = item[key]
                if duration:
                    coverage[key] += max(0, min(right, item["start_utc"] + duration)
                                         - max(left, item["start_utc"]))
        if coverage:
            result["monitoring_seconds"] = {key: round(coverage[key], 2)
                                            for key in ("valid_seconds", "unavailable_seconds")}
        result["alert_statuses"] = dict(db.execute(
            """SELECT o.status,count(*) FROM outbox o WHERE EXISTS
               (SELECT 1 FROM events e WHERE e.episode=o.episode AND e.kind=o.kind
                AND e.at_utc>=? AND e.at_utc<? AND e.demo=?) GROUP BY o.status""",
            (left, right, fictional),
        ))
    result.update(event_counts=dict(counters), input_counts=dict(inputs),
                  confirmed_activities=dict(confirmed))
    if response_times:
        result["median_response_seconds"] = round(median(response_times), 2)
    return result


def report_lines(summary):
    yield ("Fictional demo" if summary["fictional"] else "Caregiver report") + " · " + summary["period"]
    yield ""
    for key, label in EVENT_LABELS.items():
        yield f"{label} — {summary['event_counts'].get(key, 0)} recorded"
    yield ""
    for key, label in ACTIVITY_LABELS.items():
        count = summary["confirmed_activities"].get(key)
        yield f"{label} — {count if count else 'unrecorded'}"
    if summary["water_ml"] is not None:
        yield f"Documented water volume — {summary['water_ml']} mL"
    coverage = summary["monitoring_seconds"]
    if coverage:
        yield f"Usable monitoring — {coverage['valid_seconds'] / 60:.1f} minutes"
        yield f"Insufficient evidence — {coverage['unavailable_seconds'] / 60:.1f} monitored minutes"
    else:
        yield "Monitoring duration unrecorded"
    if summary["median_response_seconds"] is not None:
        yield f"Median response time — {summary['median_response_seconds']} seconds"
    for mode, count in sorted(summary["input_counts"].items()):
        yield f"{mode} selections — {count}"
    for status, count in sorted(summary["alert_statuses"].items()):
        yield f"Alert status {status} — {count}"
    yield "Submitted alerts have unconfirmed receipt."
    if len(summary["period"]) == 7:
        yield ""
        yield "Recorded days"
        for day, values in sorted(summary["days"].items()):
            cues = values.get("POSSIBLE_DISTRESS", 0)
            help_count = values.get("PATIENT_HELP_REQUEST", 0) + values.get("DISTRESS_CONFIRMED", 0)
            yield f"{day} · {cues} possible cue episodes · {help_count} help requests"


def save_report(db, summary, output, narrative=None):
    period = summary["period"]
    lines = list(report_lines(summary))
    if narrative:
        lines += ["", "Gemini commentary · fictional data", narrative]
    document = "\n".join(lines)
    encoded = json.dumps(summary, indent=2, sort_keys=True, allow_nan=False)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS reports (
                   period TEXT NOT NULL, fictional INTEGER NOT NULL, generated_utc REAL NOT NULL,
                   summary TEXT NOT NULL, narrative TEXT, PRIMARY KEY(period, fictional))""")
        db.execute("INSERT OR REPLACE INTO reports VALUES(?,?,?,?,?)",
                   (period, summary["fictional"], time.time(), encoded, narrative))
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{period}.json").write_text(encoded + "\n", encoding="utf8")
    (output / f"{period}.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Continuum report</title>'
        '<style>body{font:17px system-ui;max-width:48rem;margin:3rem auto;padding:0 1rem;'
        'color:#153040}p{margin:.4rem 0;white-space:pre-wrap}h1{font-size:1.8rem}</style>'
        f"<h1>{escape(lines[0])}</h1>"
        + "".join(f"<p>{escape(line)}</p>" if line else "<br>" for line in lines[1:]),
        encoding="utf8",
    )
    return document
