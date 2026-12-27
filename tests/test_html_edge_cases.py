"""Exercise the generic reader from response bytes through the evidence receipt."""
import asyncio
import io
import os
import unittest
from unittest.mock import patch

from x_reader.evidence import build_receipt, validate_evidence_receipt
from x_reader.fetchers import jina
from x_reader.reader import UniversalReader


URL = "https://journal.example.org/notes/start"
ARTICLE = (
    "We sampled the water upstream of the bridge every morning before sunrise. "
    "The first readings varied with the tide, so the team added a second station near the inlet. "
    "After three weeks the two instruments agreed within a fraction of a degree. "
    "The final report includes the calibration data and a map of the sampling sites."
)


class Response(io.BytesIO):
    def __init__(self, body=b"", content_type="text/html", status=200, **headers):
        super().__init__(body)
        self.status = status
        self.headers = {"Content-Type": content_type, **headers}


class HtmlEdgeCases(unittest.TestCase):
    def setUp(self):
        async def inline(func, *args, **kwargs):
            return func(*args, **kwargs)

        for context in (
            patch.dict(os.environ, X_READER_LOCAL_ONLY="0", X_READER_HOSTED="0",
                       X_READER_ALLOWED_PLATFORMS="generic"),
            patch("asyncio.to_thread", inline),
            patch("socket.getaddrinfo", side_effect=AssertionError("unexpected DNS")),
            patch("x_reader.reader.validate_url"),
            patch("x_reader.utils.storage.save_to_markdown"),
        ):
            context.start()
            self.addCleanup(context.stop)

    def read(self, *responses, local=True):
        hops = [(io.BytesIO(), response, "203.0.113.1") for response in responses]
        with patch.object(jina, "_request_pinned", side_effect=hops) as request:
            item = asyncio.run(UniversalReader(local_only=local).read(URL))
        self.assertTrue(all(pool.closed and response.closed for pool, response, _ in hops))
        self.assertEqual(request.call_count, len(hops))
        self.urls = [call.args[0] for call in request.call_args_list]
        return item

    def check_receipt(self, item, status, reason):
        receipt = build_receipt(item.to_dict(), requested_url=URL)
        self.assertEqual(validate_evidence_receipt(receipt), [])
        self.assertEqual((receipt["status"], receipt["reason_code"]), (status, reason))
        self.assertEqual(receipt["components"], {"text_body": status})
        return receipt

    def test_browser_repair_and_single_entity_decode(self):
        for html, expected in (
            ("<p>one <b>two <i>three</b> four</i><p>5 < 6 > 2", "one two three four\n\n5 < 6 > 2"),
            ("<ul><li>one<li>two</ul><table><tr><td>A<td>B<tr><td>C<td>D", "one\n\ntwo\n\nA B\n\nC D"),
            ("<p>A&nbsp; &#20013;&#x6587; &amp;lt;tag&amp;gt; &#x1F680;", "A 中文 &lt;tag&gt; 🚀"),
            ("<p>one\x00two\t\r\n\u3000three<br><br><br>four<p>five", "onetwo three\nfour\n\nfive"),
        ):
            with self.subTest(html=html):
                self.assertEqual(jina._extract_html_page(html)["content"], expected)

    def test_deep_wrappers_and_inert_noise(self):
        noise = ("<nav>Menu</nav><footer>Legal</footer><aside>Related</aside>"
                 "<script>track()</script><style>.hidden{}</style><noscript>Install JS</noscript>"
                 "<svg><title>Logo</title><path d='M0 0'/></svg><!-- private -->")
        html = ("<div>" * 120 + noise + "</div>" * 120 + "<div>Accept cookies</div>"
                f"<main><h1>Field notes</h1><p>{ARTICLE}</p></main>")
        item = self.read(Response(html.encode()))
        self.assertEqual(item.content, "Field notes\n\n" + ARTICLE)
        self.check_receipt(item, "PASS", "text_body_read")

    def test_encoding_precedence_and_legacy_pages(self):
        for codec, header, meta, sample in (
            ("utf-8-sig", "iso-8859-1", "gbk", "naïve résumé 中文"),
            ("utf-8", "invalid-codec", "utf-8", "Résumé 中文"),
            ("utf-16", "utf-8", "", "水温測定 🌊"),
            ("gbk", "GBK", "utf-8", "中文简体测量数据"),
            ("gb18030", "", "gb18030", "繁體測量資料 🌊"),
            ("shift_jis", "", "Shift_JIS", "観測結果と報告書"),
            ("latin-1", "latin-1", "utf-8", "café déjà vu"),
            ("utf-8", "utf-8", "windows-1252", "São Paulo — Köln"),
        ):
            with self.subTest(codec=codec):
                html = f'<meta charset="{meta}"><title>{sample}</title><p>{sample}</p><p>{ARTICLE}'
                mime = "text/html" + (f'; Charset = "{header}"' if header else "")
                item = self.read(Response(html.encode(codec), mime))
                self.assertEqual(item.title, sample)
                self.assertEqual(item.content, sample + "\n\n" + ARTICLE)
                self.check_receipt(item, "PASS", "text_body_read")

    def test_invalid_utf8_does_not_swallow_surrounding_text(self):
        item = self.read(Response(b"<p>before \xff after</p>" + ARTICLE.encode()))
        self.assertEqual(item.content, "before � after\n\n" + ARTICLE)

    def test_multilingual_inline_boundaries_and_joiners(self):
        phrases = [
            "简体中文，測試《繁體》！", "日本語の句読点。", "한국어 문장입니다.",
            "用Python构建HTTP客户端（版本二）", "مرحباً بالعالم", "Français – Łódź",
            "👩‍💻\u200b🚀",
        ]
        html = "".join(f"<p>{s[:2]}<span>{s[2:]}</span></p>" for s in phrases * 25)
        self.assertEqual(self.read(Response(html.encode())).content, "\n\n".join(phrases * 25))

    def test_http_chain_keeps_requested_and_final_urls(self):
        final = "https://archive.example.org/report"
        item = self.read(Response(status=301, Location="../v2"),
                         Response(status=307, Location=final), Response(ARTICLE.encode()))
        self.assertEqual(self.urls, [URL, "https://journal.example.org/v2", final])
        receipt = self.check_receipt(item, "PASS", "text_body_read")
        self.assertEqual((receipt["requested_url"], receipt["canonical_url"]), (URL, final))

    def test_empty_or_short_direct_read_cannot_verify_remote_prose(self):
        for body in (b"", b" \n\t ", b"<body></body>", b"<p>Coming soon</p>"):
            with self.subTest(body=body):
                with self.assertRaisesRegex(ValueError, "too little readable"):
                    self.read(Response(body))
                item = self.read(Response(body), Response(("# Notes\n" + ARTICLE).encode(), "text/markdown"),
                                 local=False)
                self.assertFalse(item.extra["body_verified"])
                self.check_receipt(item, "UNKNOWN", "page_unverified")

    def test_shells_and_gates(self):
        for html, status, reason in (
            ("<meta http-equiv=refresh content='0;url=/new'>" + ARTICLE, "UNKNOWN", "client_redirect"),
            (ARTICLE + "<p>This article is for subscribers only.</p>", "PARTIAL", "paywall_or_teaser"),
            (ARTICLE + "<p>Sub\u200bscribe to continue reading.</p>", "PARTIAL", "paywall_or_teaser"),
            ("Please sign in to continue reading this article.", "FAIL", "auth_required"),
            ("Verify you are human. Cloudflare Ray ID: 123456789", "FAIL", "challenge_or_error"),
            ("Please enable JavaScript and cookies to continue.", "FAIL", "challenge_or_error"),
            ("Please complete the captcha to access this page.", "FAIL", "challenge_or_error"),
            ("The next edition of the journal will arrive on Friday.", "UNKNOWN", "thin_generic_body"),
        ):
            with self.subTest(html=html[:50]):
                self.check_receipt(self.read(Response(html.encode())), status, reason)

    def test_matching_remote_text_cannot_erase_a_wall_outside_main(self):
        html = f"<main>{ARTICLE}</main><footer>Subscribe to continue reading.</footer>"
        remote = "# Field notes\n" + ARTICLE
        item = self.read(Response(html.encode()), Response(remote.encode(), "text/markdown"), local=False)
        self.assertEqual(item.extra["fetch_method"], "jina_pinned")
        self.check_receipt(item, "PARTIAL", "paywall_or_teaser")

    def test_matching_markdown_preserves_structure_and_link_targets(self):
        html = ("<nav>Directory</nav><script>track()</script><style>.hidden{}</style>"
                "<div>Accept cookies</div><main>"
                f"<h2>Stations</h2><p>{ARTICLE}</p><ul><li><a href='../map'>Map</a></li>"
                "<li><a href='https://data.example.org/'>Data</a></li><li><a href='#id'>Index</a></li></ul>"
                "<p>Run <code>sample()</code></p><pre>if ready:\n    sample()</pre></main>")
        markdown = (f"## Stations\n\n{ARTICLE}\n\n- [Map](../map)\n- [Data](https://data.example.org/)\n"
                    "- [Index](#id)\n\nRun `sample()`\n\n```python\nif ready:\n    sample()\n```")
        remote = f"Title: Measurements\nURL Source: {URL}\nMarkdown Content:\n\n{markdown}\n"
        item = self.read(Response(html.encode()), Response(remote.encode(), "text/markdown"), local=False)
        self.assertEqual(item.content, markdown)
        self.assertEqual(item.extra["fetch_method"], "jina_pinned")
        self.check_receipt(item, "PASS", "text_body_read")

    def test_mismatched_markdown_falls_back_to_clean_direct_text(self):
        html = f"<nav>Menu</nav><h2>Stations</h2><p>{ARTICLE}</p><p>Run <code>sample()</code></p>"
        remote = "# Unrelated\n" + "A different story from a different publication. " * 10
        item = self.read(Response(html.encode()), Response(remote.encode(), "text/markdown"), local=False)
        self.assertEqual(item.content, f"Stations\n\n{ARTICLE}\n\nRun sample()")
        self.assertEqual(item.extra["fetch_method"], "direct_html_pinned")
        self.check_receipt(item, "PASS", "text_body_read")
