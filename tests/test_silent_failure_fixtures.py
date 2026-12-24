"""Offline reads with real extraction, normalization and coverage decisions."""
import asyncio
import os
import unittest
from unittest.mock import patch

from x_reader.evidence import build_receipt, validate_evidence_receipt
from x_reader.fetchers.twitter import OEMBED_URL
from x_reader.reader import UniversalReader


ARTICLE = (
    "The city opened a new walking trail along the river this week. "
    "Residents can now walk from the railway station to the public gardens without crossing a road. "
    "Volunteers planted trees beside the path and built benches from timber recovered during the work. "
    "The council will count walkers each morning to decide where to add more seating."
)


class SilentFailureFixtures(unittest.TestCase):
    def setUp(self):
        for mock in (
            patch.dict(os.environ, X_READER_HOSTED="0", X_READER_ALLOWED_PLATFORMS="generic,twitter"),
            patch("x_reader.reader.validate_url"),
            patch("x_reader.utils.storage.save_to_markdown"),
            patch("socket.getaddrinfo", side_effect=AssertionError("unexpected DNS lookup")),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def check_read(self, url, status, reason, components):
        item = asyncio.run(UniversalReader(local_only=True).read(url))
        receipt = build_receipt(item.to_dict(), requested_url=url)
        self.assertEqual(validate_evidence_receipt(receipt), [])
        self.assertEqual(receipt["status"], status)
        self.assertEqual(receipt["reason_code"], reason)
        self.assertEqual(receipt["components"], components)

    def test_html_pages(self):
        url = "https://news.example.org/story"
        for title, body, status, reason in (
            ("River trail", ARTICLE, "PASS", "text_body_read"),
            ("404 Page Not Found", "This page no longer exists. Please check the address.",
             "FAIL", "source_unavailable"),
            ("Sign in", "Please sign in to continue reading this article.",
             "FAIL", "auth_required"),
            ("River trail", ARTICLE + "</p><p>Subscribe to continue reading.",
             "PARTIAL", "paywall_or_teaser"),
        ):
            html = f"<title>{title}</title><article><p>{body}</p></article>"
            with self.subTest(reason=reason), patch(
                "x_reader.fetchers.jina._download_html", return_value=(html, url)
            ):
                self.check_read(url, status, reason, {"text_body": status})

    def test_x_video_link(self):
        url = "https://x.com/river/status/12345"
        with patch("x_reader.fetchers.twitter.requests.get") as get:
            get.return_value.json.return_value = {
                "url": url,
                "html": '<blockquote><p>Watch the opening of the new trail. '
                        '<a href="https://t.co/clip">pic.twitter.com/clip</a></p></blockquote>',
            }
            self.check_read(url, "PARTIAL", "attached_media_unread", {
                "post_text": "PASS", "attached_media": "PARTIAL", "post_structure": "UNKNOWN",
            })
            self.assertEqual(get.call_count, 1)
            self.assertEqual(get.call_args.args[0], OEMBED_URL)
