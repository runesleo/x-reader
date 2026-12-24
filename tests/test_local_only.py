import asyncio
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
import unittest
from unittest.mock import patch

from x_reader import cli
from x_reader.evidence import build_receipt, validate_evidence_receipt
from x_reader.fetchers.jina import CrossPlatformRedirect
from x_reader.reader import UniversalReader
from x_reader.routing import is_local_only_enabled


WEB = "https://example.org/news"
POST = "https://x.com/example/status/123"
PODCAST = "https://www.xiaoyuzhoufm.com/episode/123"


class LocalOnlyTests(unittest.TestCase):
    def start(self, patcher):
        result = patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def setUp(self):
        self.start(patch.dict(os.environ, X_READER_LOCAL_ONLY="0", X_READER_HOSTED="0"))
        os.environ.pop("X_READER_ALLOWED_PLATFORMS", None)
        self.start(patch("x_reader.reader.validate_url"))
        self.start(patch("x_reader.utils.storage.save_to_markdown"))
        self.start(patch("x_reader.cli.UnifiedInbox", return_value=None))
        self.oembed = self.start(patch("x_reader.fetchers.twitter._fetch_via_oembed", return_value={
            "text": "Here is the post with its media link.", "post_id": "123", "media_status": "present",
        }))
        self.browser = self.start(patch("x_reader.fetchers.twitter._fetch_via_playwright",
                                        side_effect=RuntimeError("no browser")))
        for target in (
            "reader.fetch_via_jina",
            "fetchers.twitter._fetch_via_fxtwitter", "fetchers.twitter._fetch_article_via_jina",
            "fetchers.twitter.fetch_via_jina", "fetchers.podcast.fetch_via_jina",
            "fetchers.xhs.fetch_via_jina", "fetchers.youtube.fetch_via_jina",
            "fetchers.youtube._transcribe_via_whisper", "fetchers.jina.fetch_via_jina",
        ):
            proxy = self.start(patch("x_reader." + target, side_effect=AssertionError(target)))
            # Fetchers may catch exceptions and try the next fallback.
            self.addCleanup(proxy.assert_not_called)
        self.page = self.start(patch("x_reader.fetchers.jina.fetch_html_page", side_effect=OSError))

    def check_receipt(self, receipt, status, reason):
        self.assertEqual(validate_evidence_receipt(receipt), [])
        self.assertEqual(receipt["status"], status)
        self.assertEqual(receipt["reason_code"], reason)

    def test_reader_constructor_call_and_environment(self):
        for mode in ("constructor", "call", "environment"):
            with self.subTest(mode=mode):
                os.environ["X_READER_LOCAL_ONLY"] = "1" if mode == "environment" else "0"
                reader = UniversalReader(local_only=mode == "constructor")
                with self.assertRaises(OSError):
                    asyncio.run(reader.read(WEB, local_only=mode == "call"))
                item = asyncio.run(reader.read(POST, local_only=mode == "call"))
                self.check_receipt(build_receipt(item.to_dict()), "PARTIAL", "attached_media_unread")

    def test_redirect_and_failed_oembed_skip_all_proxies(self):
        self.page.side_effect = CrossPlatformRedirect(POST, "twitter")
        self.oembed.side_effect = OSError
        with self.assertRaisesRegex(RuntimeError, "no browser"):
            asyncio.run(UniversalReader().read(WEB, local_only=True))
        self.browser.assert_awaited_once_with(POST)

    def test_cli_batch(self):
        output = io.StringIO()
        with patch("sys.argv", ["x-reader", "--local-only", WEB, POST, "--json"]), \
                redirect_stdout(output), self.assertRaises(SystemExit) as exit_info:
            cli.main()
        self.assertEqual(exit_info.exception.code, 1)
        failed, post = json.loads(output.getvalue())
        self.check_receipt(failed["receipt"], "FAIL", "source_fetch_failed")
        self.check_receipt(post["receipt"], "PARTIAL", "attached_media_unread")

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "MCP extra not installed")
    def test_mcp_tools(self):
        from x_reader import mcp_server
        with patch.object(mcp_server.reader, "inbox", None):
            failed = json.loads(asyncio.run(mcp_server.read_url(WEB, local_only=True)))
            rows = json.loads(asyncio.run(mcp_server.read_batch([WEB, POST], local_only=True)))
        for row in (failed, rows[0]):
            self.check_receipt(row["receipt"], "FAIL", "source_fetch_failed")
        self.check_receipt(rows[1]["receipt"], "PARTIAL", "attached_media_unread")

    def test_podcast_and_browser_platforms(self):
        reader = UniversalReader(local_only=True)
        with patch("x_reader.fetchers.podcast.fetch_direct_html", side_effect=OSError), self.assertRaises(OSError):
            asyncio.run(reader.read(PODCAST))
        image = "https://mmbiz.qpic.cn/image"
        with patch("x_reader.fetchers.browser.fetch_via_browser", return_value={
            "title": "Article", "content": image, "url": "https://mp.weixin.qq.com/s/test",
        }):
            item = asyncio.run(reader.read("https://mp.weixin.qq.com/s/test"))
            self.assertIn(image, item.content)
            self.assertNotIn("wsrv.nl", item.content)
        with patch("x_reader.fetchers.browser.get_session_path", return_value=__file__), \
                patch("x_reader.fetchers.browser.fetch_via_browser", return_value={
                    "title": "Missing", "content": "页面不存在", "url": "https://www.xiaohongshu.com/404",
                }), self.assertRaisesRegex(RuntimeError, "blocked or empty"):
            asyncio.run(reader.read("https://www.xiaohongshu.com/explore/123"))

    def test_youtube_direct_without_cloud_transcription(self):
        url = "https://www.youtube.com/watch?v=abcdefghijk"
        page = {"url": url, "title": "River trail - YouTube", "content": "Video description"}
        with patch("x_reader.fetchers.youtube.fetch_html_page", return_value=page), patch(
            "x_reader.fetchers.youtube._get_subtitles_via_ytdlp", return_value={"text": "", "duration": None}
        ) as subs:
            item = asyncio.run(UniversalReader().read(url, local_only=True))
        subs.assert_called_once()
        self.check_receipt(build_receipt(item.to_dict()), "PARTIAL", "spoken_media_unread")

    def test_concurrent_reads_do_not_share_policy(self):
        async def run():
            reader = UniversalReader()

            async def observe(*args):
                await asyncio.sleep(0)
                return await asyncio.to_thread(is_local_only_enabled)

            with patch.object(reader, "_fetch", side_effect=observe):
                return await asyncio.gather(reader.read(WEB, local_only=True), reader.read(WEB))

        self.assertEqual(asyncio.run(run()), [True, False])
