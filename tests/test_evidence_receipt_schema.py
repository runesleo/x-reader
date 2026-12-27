import hashlib
import json
from pathlib import Path
import unittest

from x_reader.evidence import (
    RECEIPT_REQUIRED, RECEIPT_STATUSES, build_receipt, failure_receipt, validate_evidence_receipt,
)
from x_reader.schema import from_podcast


class ReceiptSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "schemas/evidence-receipt.v1.schema.json"
        cls.schema = json.loads(path.read_text(encoding="utf-8"))

    def test_schema_matches_builders_and_validator(self):
        self.assertEqual(self.schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertCountEqual(self.schema["required"], RECEIPT_REQUIRED)
        self.assertCountEqual(RECEIPT_REQUIRED, build_receipt({}))
        self.assertCountEqual(RECEIPT_REQUIRED, failure_receipt("", "source_fetch_failed", "Failed"))
        props = self.schema["properties"]
        self.assertCountEqual(RECEIPT_STATUSES, ["PASS", "PARTIAL", "FAIL", "UNKNOWN"])
        self.assertCountEqual(props["status"]["enum"], RECEIPT_STATUSES)
        self.assertCountEqual(props["components"]["additionalProperties"]["enum"], RECEIPT_STATUSES)

    def test_valid_states(self):
        for status, payload in (
            ("PASS", {"source_type": "telegram", "content": "Hello", "extra": {"media_status": "none"}}),
            ("PARTIAL", {"source_type": "telegram", "content": "See photo"}),
            ("FAIL", {}),
            ("UNKNOWN", {"content": "Unclassified"}),
        ):
            with self.subTest(status=status):
                receipt = build_receipt(payload)
                self.assertEqual(receipt["status"], status)
                self.assertEqual(validate_evidence_receipt(receipt), [])
        failure = failure_receipt("https://example.org", "source_fetch_failed", "No response")
        self.assertEqual(validate_evidence_receipt(failure), [])

    def test_full_audio(self):
        text = "The complete short transcript."
        episode = from_podcast({
            "full_transcript": text, "has_transcript": True, "fetch_method": "direct_html_pinned",
            "transcription_method": "local_whisper_tiny_cpu",
            "coverage_basis": "complete_encoded_bytes_and_full_decoded_pcm",
            "coverage_intervals": [{"start_seconds": 0, "end_seconds": 12.5}],
            "media_duration_seconds": 12.5, "decoded_duration_seconds": 12.5,
            "processed_seconds": 12.5, "coverage_ratio": 1, "audio_bytes": 98000,
            "media_sha256": "a" * 64, "media_url_sha256": "b" * 64,
            "transcript_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "asr_segments": 3, "verified_complete_bytes": True,
        })
        receipt = build_receipt(episode.to_dict())
        self.assertEqual(receipt["reason_code"], "spoken_media_complete_verified")
        self.assertEqual(validate_evidence_receipt(receipt), [])
        self.assertCountEqual(self.schema["properties"], [*receipt, "local_only"])

    def test_missing_fields(self):
        receipt = build_receipt({})
        for key in RECEIPT_REQUIRED:
            with self.subTest(key=key):
                incomplete = receipt.copy()
                del incomplete[key]
                self.assertIn(key, " ".join(validate_evidence_receipt(incomplete)))

    def test_invalid_values(self):
        for key, value in (
            ("status", "OK"), ("status", []), ("components", []),
            ("components", {"source": "OK"}), ("components", {1: "FAIL"}),
            ("content_chars", -1), ("content_chars", True), ("content_chars", 2.5),
            ("reason_code", ""), ("evidence", " "), ("title", None), ("canonical_url", 3),
            ("source_type", {}), ("requested_url", False), ("fetched_at", 0),
            ("local_only", 1), ("has_transcript", "false"), ("preview_seconds", -1),
            ("coverage_ratio", float("nan")), ("media_sha256", "invalid"),
            ("coverage_intervals", [1]), ("coverage_intervals", [{"start_seconds": 0}]),
            ("coverage_intervals", [{"start_seconds": False, "end_seconds": 1}]),
        ):
            with self.subTest(key=key, value=value):
                errors = validate_evidence_receipt({**build_receipt({}), key: value})
                self.assertIn(key, " ".join(errors))
