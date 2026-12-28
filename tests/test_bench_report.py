import hashlib
import json
import unittest

from bench import run_bench as bench
from x_reader.extractor import extract_html


class BenchmarkTests(unittest.TestCase):
    def test_checked_report_and_readme_agree(self):
        report = json.loads((bench.HERE / "BENCHMARK_REPORT.json").read_text())
        self.assertEqual(bench.render(report), (bench.HERE / "BENCHMARK_REPORT.md").read_text())
        self.assertIn(bench.overview(report), (bench.ROOT / "README.md").read_text())
        self.assertEqual(report["summary"], bench.summarize(report["rows"]))
        samples = [n for row in report["rows"] for n in row["samples_ns"]]
        self.assertEqual(len(samples), report["rounds"] * report["fixtures"])
        for metric, value in bench.timing(samples).items():
            self.assertEqual(report[metric], value)

    def test_all_inputs_reproduce_counts(self):
        report = json.loads((bench.HERE / "BENCHMARK_REPORT.json").read_text())
        rows = {r["file"]: r for r in report["rows"]}
        paths = list((bench.HERE / "fixtures").glob("*.html"))
        self.assertGreaterEqual(len(paths), 15)
        self.assertEqual(set(rows), {p.name for p in paths})
        for path in paths:
            with self.subTest(path=path.name):
                raw = path.read_bytes()
                row = rows[path.name]
                self.assertEqual(hashlib.sha256(raw).hexdigest(), row["sha256"])
                doc = extract_html(raw.decode())
                self.assertEqual(row["raw"], doc["stats"]["raw"])
                blocks = bench.reference_blocks(raw.decode())
                self.assertEqual(sum(blocks.values()), row["code_blocks"])
                for mode in bench.MODES:
                    self.assertEqual(row[mode], {**doc["stats"][mode], "preserved": row["code_blocks"]})
                    self.assertEqual(bench.kept_blocks(blocks, doc[mode]), row["code_blocks"])

    def test_missing_and_mangled_blocks_not_counted(self):
        blocks = bench.reference_blocks("<pre>   a</pre><pre>   a</pre>")
        self.assertEqual(bench.kept_blocks(blocks, "```\n   a\n```\n"), 1)
        self.assertEqual(bench.kept_blocks(blocks, "```\na\n```\n"), 0)
