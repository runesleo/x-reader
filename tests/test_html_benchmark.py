import json
import subprocess
import sys
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks" / "html_extraction_benchmark.py"


class HtmlBenchmarkTest(unittest.TestCase):
    def test_offline_report(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--iterations", "1", "--json"],
            capture_output=True, text=True, check=True, timeout=30,
        )
        report = json.loads(result.stdout)
        self.assertEqual(report["iterations"], 1)
        rows = report["fixtures"]
        self.assertEqual([row["name"] for row in rows],
                         ["technical", "chinese", "docs", "news", "legacy", "paywall", "thin", "challenge"])
        for row in rows:
            with self.subTest(name=row["name"]):
                expected = {
                    "paywall": ("PARTIAL", "paywall_or_teaser"),
                    "thin": ("UNKNOWN", "thin_generic_body"),
                    "challenge": ("FAIL", "challenge_or_error"),
                }.get(row["name"], ("PASS", "text_body_read"))
                self.assertEqual((row["status"], row["reason_code"]), expected)
                self.assertGreater(row["extracted_bytes"], 0)
                self.assertEqual(row["median_ms"], row["p95_ms"])
                self.assertEqual(row["median_ms"], row["mean_ms"])
        total = report["aggregate"]
        for key in ("raw_bytes", "extracted_bytes", "raw_tokens", "extracted_tokens"):
            self.assertEqual(total[key], sum(row[key] for row in rows))
        self.assertEqual(total["reduction_pct"], round(100 * (1 - total["extracted_tokens"] / total["raw_tokens"]), 2))
        for key, expected in (("headings", 13), ("labels", 7), ("dropped", 17)):
            self.assertEqual(total[key], {"count": expected, "total": expected, "pct": 100})
        self.assertEqual(total["targets"], {"count": 0, "total": 7, "pct": 0})
        self.assertEqual(total["markdown_headings"], {"count": 0, "total": 13, "pct": 0})
        self.assertEqual(total["leaks"], {"count": 0, "total": 23, "pct": 0})
