import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import AsyncMock, patch

from x_reader.cli import cmd_fetch, main
from x_reader.evidence import build_receipt
from x_reader.schema import MediaType, SourceType, UnifiedContent


class CliJsonOutputTest(unittest.TestCase):
    def setUp(self):
        self.url = "https://x.com/runes_leo/status/123"
        self.item = UnifiedContent(
            source_type=SourceType.TWITTER,
            source_name="@runes_leo",
            title="full source title",
            content="full source body that must not be truncated",
            url=self.url,
            extra={"fetch_method": "oembed"},
        )

    @patch("x_reader.cli.UnifiedInbox")
    @patch("x_reader.cli.UniversalReader")
    def test_single_url_json_contains_complete_payload(self, reader_cls, _inbox_cls):
        reader = reader_cls.return_value
        reader.read = AsyncMock(return_value=self.item)

        output = io.StringIO()
        with redirect_stdout(output):
            cmd_fetch([self.url], json_output=True)

        payload = json.loads(output.getvalue())
        self.assertEqual(payload["url"], self.url)
        self.assertEqual(payload["content"], self.item.content)
        self.assertEqual(payload["extra"]["fetch_method"], "oembed")
        self.assertEqual(payload["receipt"], build_receipt(self.item.to_dict(), self.url))

    @patch("x_reader.cli.UnifiedInbox")
    @patch("x_reader.cli.UniversalReader")
    def test_batch_json_is_an_array_of_complete_payloads(self, reader_cls, _inbox_cls):
        reader = reader_cls.return_value
        second = UnifiedContent(
            source_type=SourceType.MANUAL,
            source_name="example.org",
            title="second",
            content="second body",
            url="https://example.org/a",
        )
        reader.read = AsyncMock(side_effect=[self.item, second])

        output = io.StringIO()
        with redirect_stdout(output):
            cmd_fetch([self.url, second.url], json_output=True)

        payload = json.loads(output.getvalue())
        self.assertEqual([row["url"] for row in payload], [self.url, second.url])
        self.assertEqual(payload[0]["content"], self.item.content)
        self.assertEqual(payload[1]["content"], second.content)
        self.assertEqual([row["receipt"]["requested_url"] for row in payload], [self.url, second.url])

    @patch("x_reader.cli.UnifiedInbox")
    @patch("x_reader.cli.UniversalReader")
    def test_json_error_is_machine_readable_and_nonzero(self, reader_cls, _inbox_cls):
        reader = reader_cls.return_value
        reader.read = AsyncMock(side_effect=ValueError("source unavailable"))

        output = io.StringIO()
        with self.assertRaises(SystemExit) as raised, redirect_stdout(output):
            cmd_fetch([self.url], json_output=True)

        self.assertEqual(raised.exception.code, 1)
        payload = json.loads(output.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "source unavailable")
        self.assertEqual(payload["error_type"], "ValueError")
        self.assertEqual(payload["receipt"]["status"], "FAIL")
        self.assertEqual(payload["receipt"]["requested_url"], self.url)

    @patch("x_reader.cli.UnifiedInbox")
    @patch("x_reader.cli.UniversalReader")
    def test_redirected_windows_output_is_utf8(self, reader_cls, _inbox_cls):
        self.item.title = "新闻 — café"
        reader_cls.return_value.read = AsyncMock(return_value=self.item)
        raw = io.BytesIO()
        output = io.TextIOWrapper(raw, encoding="cp1252", write_through=True)
        with patch.object(sys, "argv", ["x-reader", self.url, "--json"]), \
                patch.object(sys, "platform", "win32"), redirect_stdout(output), \
                patch.object(sys, "stderr", io.StringIO()):
            main()
        self.assertEqual(json.loads(raw.getvalue().decode("utf-8"))["title"], self.item.title)

    @patch("x_reader.cli.UnifiedInbox")
    @patch("x_reader.cli.UniversalReader")
    def test_receipt_distinguishes_all_four_statuses(self, reader_cls, _inbox_cls):
        self.item.extra.update(post_id_verified=True, structure_status="verified", media_status="none", quote_status="none", poll_status="none", article_status="none")
        video = UnifiedContent(source_type=SourceType.YOUTUBE, source_name="YouTube", title="Video", content="Description", url="https://www.youtube.com/watch?v=abc", media_type=MediaType.VIDEO, extra={"page_state": "ok", "video_id": "abc", "has_transcript": False})
        thin = UnifiedContent(
            source_type=SourceType.MANUAL, source_name="example.org",
            title="Home", content="Short navigation", url="https://example.org/",
            extra={"fetch_method": "direct_html_pinned", "redirects_verified": True,
                   "body_verified": True, "embedded_media": 0, "page_signals": []},
        )
        empty = UnifiedContent(source_type=SourceType.TWITTER, source_name="X", title="Empty", content="", url=self.url)
        for item, requested, status, reason in (
            (self.item, self.url, "PASS", "source_complete"),
            (video, video.url, "PARTIAL", "spoken_media_unread"),
            (thin, "https://example.org/missing", "UNKNOWN", "thin_generic_body"),
            (empty, self.url, "FAIL", "empty_source"),
        ):
            with self.subTest(status=status):
                reader_cls.return_value.read = AsyncMock(return_value=item)
                output = io.StringIO()
                with redirect_stdout(output):
                    cmd_fetch([requested], json_output=True)
                payload = json.loads(output.getvalue())
                receipt = payload.pop("receipt")
                self.assertEqual(payload, item.to_dict())
                self.assertEqual(receipt["status"], status)
                self.assertEqual(receipt["reason_code"], reason)
                self.assertEqual(receipt["requested_url"], requested)
                self.assertEqual(receipt["canonical_url"], item.url)

    @patch("x_reader.cli.UnifiedInbox")
    @patch("x_reader.cli.UniversalReader")
    def test_batch_failure_does_not_shift_requested_url(self, reader_cls, _inbox_cls):
        failed = "https://example.org/missing"
        redirected = "https://example.org/redirect"
        reader_cls.return_value.read = AsyncMock(side_effect=[ValueError("unavailable"), self.item])
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as raised:
            cmd_fetch([failed, redirected], json_output=True)
        self.assertEqual(raised.exception.code, 1)
        rows = json.loads(output.getvalue())
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["receipt"]["requested_url"], failed)
        self.assertEqual(rows[0]["receipt"]["status"], "FAIL")
        self.assertEqual(rows[1]["receipt"]["requested_url"], redirected)
        self.assertEqual(rows[1]["receipt"]["canonical_url"], self.item.url)

    @patch("x_reader.cli.cmd_fetch")
    def test_invalid_batch_arguments_are_not_silently_dropped(self, fetch):
        for arg in ("--local-onyl", "bad-input"):
            with self.subTest(arg=arg), patch.object(sys, "argv", ["x-reader", self.url, arg, "--json"]):
                output = io.StringIO()
                with redirect_stdout(output), self.assertRaises(SystemExit) as raised:
                    main()
                self.assertEqual(raised.exception.code, 2)
                self.assertEqual(json.loads(output.getvalue())["error_type"], "UsageError")
        fetch.assert_not_called()

    @patch("x_reader.cli.UnifiedInbox")
    @patch("x_reader.cli.UniversalReader")
    def test_bad_item_serialization_does_not_discard_other_rows(self, reader_cls, _inbox_cls):
        self.item.content = "中文\u2028second line"
        other = "https://example.org/other"
        damaged = UnifiedContent(source_type=SourceType.MANUAL, source_name="site",
                                 title="Bad", content="Text", url=other, extra={"value": object()})
        reader_cls.return_value.read = AsyncMock(side_effect=[damaged, self.item])
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as raised:
            cmd_fetch([other, self.url], json_output=True)
        self.assertEqual(raised.exception.code, 1)
        rows = json.loads(output.getvalue())
        self.assertIsInstance(rows, list)
        self.assertEqual(rows[0]["receipt"]["requested_url"], other)
        self.assertEqual(rows[0]["receipt"]["status"], "FAIL")
        self.assertEqual(rows[1]["content"], self.item.content)

    def test_help_aliases_match_bare_command_even_without_dependencies(self):
        with patch("x_reader.cli._IMPORT_ERROR", ImportError("missing")):
            outputs = []
            for args in ([], ["-h"], ["--help"], ["help"]):
                output = io.StringIO()
                with patch.object(sys, "argv", ["x-reader", *args]), redirect_stdout(output):
                    main()
                outputs.append(output.getvalue())
        self.assertIn("Usage:", outputs[0])
        self.assertEqual(outputs, [outputs[0]] * 4)

    def test_windows_help_and_stderr_are_utf8(self):
        for args in (["--help"], ["invalid-command"]):
            with self.subTest(args=args):
                raw_out, raw_err = io.BytesIO(), io.BytesIO()
                output = io.TextIOWrapper(raw_out, encoding="cp1252", write_through=True)
                error = io.TextIOWrapper(raw_err, encoding="cp1252", write_through=True)
                with patch.object(sys, "argv", ["x-reader", *args]), patch.object(sys, "platform", "win32"), redirect_stdout(output), patch.object(sys, "stderr", error):
                    if args == ["--help"]:
                        main()
                    else:
                        with self.assertRaises(SystemExit):
                            main()
                    print("错误 — café", file=sys.stderr)
                self.assertTrue(raw_out.getvalue().decode("utf-8"))
                self.assertEqual(raw_err.getvalue().decode("utf-8").strip(), "错误 — café")

    @patch("x_reader.cli.cmd_fetch")
    def test_json_flag_can_precede_url(self, fetch):
        with patch.object(sys, "argv", ["x-reader", "--json", self.url]):
            main()

        fetch.assert_called_once_with([self.url], json_output=True)


if __name__ == "__main__":
    unittest.main()
