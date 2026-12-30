import asyncio
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch


class _DummyLogger:
    def info(self, *_args, **_kwargs):
        pass

    def warning(self, *_args, **_kwargs):
        pass

    def error(self, *_args, **_kwargs):
        pass


sys.modules.setdefault("loguru", types.SimpleNamespace(logger=_DummyLogger()))

from x_reader.reader import UniversalReader, validate_url


class ReaderAsyncBoundaryTest(unittest.TestCase):
    def test_cancelled_batch_item_is_not_returned_as_content(self):
        reader = UniversalReader()
        with patch.object(reader, "read", AsyncMock(side_effect=asyncio.CancelledError())):
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(reader.read_batch(["https://example.org"]))

    def test_platform_preview_matches_bare_domain_read(self):
        self.assertEqual(UniversalReader()._detect_platform("x.com/a/status/1"), "twitter")

    def test_mixed_case_scheme_reaches_the_correct_reader(self):
        reader = UniversalReader()
        with patch("x_reader.reader.asyncio.to_thread", new_callable=AsyncMock) as validate, \
                patch.object(reader, "_fetch", AsyncMock(side_effect=ValueError("stop"))) as fetch:
            with self.assertRaisesRegex(ValueError, "stop"):
                asyncio.run(reader.read("HTTPS://X.com/a/status/1"))
        validate.assert_awaited_once_with(validate_url, "https://x.com/a/status/1")
        fetch.assert_awaited_once_with("twitter", "https://x.com/a/status/1")

    def test_generic_blocking_fetches_are_offloaded_from_event_loop(self):
        reader = UniversalReader()
        calls = []

        async def fake_to_thread(func, *args, **kwargs):
            calls.append(getattr(func, "__name__", str(func)))
            if getattr(func, "__name__", "") == "fetch_via_jina":
                raise RuntimeError("jina down")
            if getattr(func, "__name__", "") == "fetch_html_page":
                return {
                    "title": "Fallback",
                    "content": "A sufficiently long fallback document body for async routing.",
                    "url": "https://example.com",
                    "fetch_method": "direct_html_pinned",
                    "embedded_media": 0,
                }
            return func(*args, **kwargs)

        with patch("x_reader.reader.asyncio.to_thread", side_effect=fake_to_thread):
            content = asyncio.run(reader._fetch("generic", "https://example.com"))

        self.assertIn("fetch_html_page", calls)
        self.assertIn("fetch_via_jina", calls)
        self.assertEqual(content.extra["fetch_method"], "direct_html_pinned")


if __name__ == "__main__":
    unittest.main()
