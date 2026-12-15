from contextlib import closing
from datetime import date
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from continuum.alerts import Journal
from continuum.gemini_report import fictional_commentary
from continuum.reporting import aggregate, local_epoch, save_report, seed


class ReportsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_synthetic_counts_and_local_outputs(self):
        path = self.root / "demo.db"
        seed(path)
        seed(path)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 10)
            result = aggregate(db, date.today().isoformat(), fictional=True)
            self.assertEqual(result["event_counts"]["AAC_WATER_REQUEST"], 1)
            self.assertEqual(result["water_ml"], 150)
            self.assertEqual(result["median_response_seconds"], 8)
            self.assertEqual(result["alert_statuses"], {"local": 2})
            self.assertEqual(result["monitoring_seconds"]["valid_seconds"], 120)
            monthly = aggregate(db, date.today().strftime("%Y-%m"), fictional=True)
            self.assertGreaterEqual(monthly["event_counts"]["AAC_WATER_REQUEST"], 1)
            self.assertFalse(aggregate(db, date.today().isoformat())["event_counts"])
            save_report(db, result, self.root, "<untrusted>")
            self.assertIn("&lt;untrusted&gt;", (self.root / f"{date.today()}.html").read_text(encoding="utf8"))
            self.assertEqual(db.execute("SELECT count(*) FROM reports").fetchone()[0], 1)

    def test_coverage_clips_at_midnight(self):
        day = date.today()
        end = local_epoch(day)
        with closing(Journal(self.root / "local.db", wall=lambda: end + 15)) as journal:
            journal.coverage(end - 15, end + 15, True)
            journal.record("ACTIVITY_CONFIRMED", None, activity="MEAL_RECORDED")
            result = aggregate(journal.db, day.isoformat())
            self.assertEqual(result["monitoring_seconds"]["valid_seconds"], 15)
            self.assertIsNone(result["water_ml"])
            self.assertEqual(result["confirmed_activities"], {"MEAL_RECORDED": 1})

    @patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"})
    @patch("continuum.gemini_report.http.client.HTTPSConnection")
    def test_gemini_uses_fixture_and_key_header(self, https):
        response = https.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "Fictional report."}]}}]
        }).encode()
        self.assertEqual(fictional_commentary(date.today().isoformat()), "Fictional report.")
        _, endpoint, body, headers = https.return_value.request.call_args.args
        self.assertTrue(endpoint.endswith(":generateContent"))
        self.assertEqual(headers["x-goog-api-key"], "test-key")
        self.assertIn("WATER_CONSUMED", json.loads(body)["contents"][0]["parts"][0]["text"])
        self.assertNotIn(b"test-key", body)
        response.status = 403
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            fictional_commentary(date.today().isoformat())
