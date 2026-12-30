"""Evidence receipts must reach agents on the existing MCP tool contract."""
import asyncio
import importlib.util
import json
import unittest
from unittest.mock import AsyncMock, patch

from x_reader.evidence import build_receipt
from x_reader.schema import MediaType, SourceType, UnifiedContent


@unittest.skipIf(importlib.util.find_spec("mcp") is None, "MCP extra not installed")
class McpReceiptTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from x_reader import mcp_server

        self.server = mcp_server
        self.url = "https://x.com/example/status/123"
        self.item = UnifiedContent(
            source_type=SourceType.TWITTER, source_name="@example",
            title="News", content="Source body — 中文", url=self.url,
            extra={"fetch_method": "oembed", "post_id_verified": True, "structure_status": "verified",
                   "media_status": "none", "quote_status": "none",
                   "poll_status": "none", "article_status": "none"},
        )

    async def test_single_read_preserves_payload_and_uses_canonical_receipt(self):
        with patch.object(self.server.reader, "read", AsyncMock(return_value=self.item)):
            payload = json.loads(await self.server.read_url(self.url))
        receipt = payload.pop("receipt")
        self.assertEqual(payload, self.item.to_dict())
        self.assertEqual(receipt, build_receipt(payload, requested_url=self.url))
        self.assertEqual(receipt["status"], "PASS")

    async def test_partial_and_unknown_are_not_upgraded(self):
        video = UnifiedContent(
            source_type=SourceType.YOUTUBE, source_name="YouTube",
            title="Video", content="Description", url="https://www.youtube.com/watch?v=abc",
            media_type=MediaType.VIDEO,
            extra={"page_state": "ok", "video_id": "abc", "has_transcript": False},
        )
        thin = UnifiedContent(
            source_type=SourceType.MANUAL, source_name="example.org",
            title="Home", content="Short navigation", url="https://example.org/",
            extra={"fetch_method": "direct_html_pinned", "redirects_verified": True,
                   "body_verified": True, "embedded_media": 0, "page_signals": []},
        )
        empty = UnifiedContent(
            source_type=SourceType.TWITTER, source_name="X",
            title="Empty", content="", url=self.url,
        )
        for item, expected in ((video, "PARTIAL"), (thin, "UNKNOWN"), (empty, "FAIL")):
            with self.subTest(status=expected):
                with patch.object(self.server.reader, "read", AsyncMock(return_value=item)):
                    result = json.loads(await self.server.read_url(item.url))
                self.assertEqual(result["receipt"]["status"], expected)

    async def test_fetch_failure_has_receipt_without_raw_exception_text(self):
        url = "https://example.org/unavailable"
        with patch.object(self.server.reader, "read", AsyncMock(side_effect=ValueError("SYNTHETIC_PRIVATE_DETAIL"))):
            result = json.loads(await self.server.read_url(url))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_type"], "ValueError")
        self.assertEqual(result["receipt"]["status"], "FAIL")
        self.assertEqual(result["receipt"]["requested_url"], url)
        self.assertNotIn("SYNTHETIC_PRIVATE_DETAIL", json.dumps(result))

    async def test_batch_preserves_failure_and_redirect_identity_in_order(self):
        missing = "https://example.org/missing"
        redirected = "https://example.org/redirect"
        with patch.object(self.server.reader, "read", AsyncMock(side_effect=[ValueError("missing"), self.item])):
            rows = json.loads(await self.server.read_batch([missing, redirected]))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["receipt"]["requested_url"], missing)
        self.assertEqual(rows[0]["receipt"]["status"], "FAIL")
        self.assertEqual(rows[1]["receipt"]["requested_url"], redirected)
        self.assertEqual(rows[1]["receipt"]["canonical_url"], self.item.url)
        self.assertEqual(rows[1]["content"], self.item.content)

    async def test_cancelled_read_is_not_reported_as_source_failure(self):
        with patch.object(self.server.reader, "read", AsyncMock(side_effect=asyncio.CancelledError())):
            with self.assertRaises(asyncio.CancelledError):
                await self.server.read_url(self.url)

    async def test_unserializable_payload_is_only_one_failed_row(self):
        damaged = UnifiedContent(source_type=SourceType.MANUAL, source_name="site", title="Bad",
                                 content="Text", url="https://example.org", extra={"value": object()})
        with patch.object(self.server.reader, "read", AsyncMock(side_effect=[damaged, self.item])):
            rows = json.loads(await self.server.read_batch([damaged.url, self.url]))
        self.assertEqual(rows[0]["receipt"]["status"], "FAIL")
        self.assertEqual(rows[0]["receipt"]["requested_url"], damaged.url)
        self.assertEqual(rows[1]["content"], self.item.content)

    async def test_empty_batch_stays_empty(self):
        self.assertEqual(json.loads(await self.server.read_batch([])), [])
