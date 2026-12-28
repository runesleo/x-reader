from importlib.resources import files
from pathlib import Path
import unittest


class WebSurfaceProductTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = files("x_reader.web")
        cls.app = root.joinpath("index.html").read_text(encoding="utf-8")
        cls.en = root.joinpath("landing-en.html").read_text(encoding="utf-8")
        cls.zh = root.joinpath("landing-zh.html").read_text(encoding="utf-8")

    def test_landing_pages_have_canonical_hreflang_and_cta(self):
        self.assertIn('rel="canonical" href="https://xreader.leolabs.me/en"', self.en)
        self.assertIn('hreflang="zh-CN"', self.en)
        self.assertIn('href="/app"', self.en)
        self.assertIn('rel="canonical" href="https://xreader.leolabs.me/zh"', self.zh)
        self.assertIn('hreflang="en"', self.zh)
        self.assertIn('href="/app"', self.zh)

    def test_static_workflow_links(self):
        url = "https://leolabs.me/workflows?utm_source=xreader&utm_medium=web&utm_campaign=x-reader"
        for content, html in (("landing_en", self.en), ("landing_zh", self.zh), ("app_result", self.app)):
            with self.subTest(content=content):
                self.assertIn(f'href="{url}&utm_content={content}"', html)

    def test_landing_pages_link_to_mcp_server(self):
        for html in (self.en, self.zh):
            self.assertIn('href="https://github.com/runesleo/x-reader#mcp-server"', html)
            self.assertNotIn("#MCP-Server", html)

    def test_public_pages_share_large_image(self):
        image = "https://xreader.leolabs.me/og.png"
        for page, html in (("en", self.en), ("zh", self.zh), ("app", self.app)):
            with self.subTest(page=page):
                head = html.split("</head>")[0]
                self.assertIn(f'property="og:image" content="{image}"', head)
                self.assertIn('property="og:image:width" content="1200"', head)
                self.assertIn('property="og:image:height" content="630"', head)
                self.assertIn('name="twitter:card" content="summary_large_image"', head)
                self.assertIn(f'name="twitter:image" content="{image}"', head)

    def test_app_install_and_author_links(self):
        install = self.app.split('<section class="install">')[1].split("</section>")[0]
        self.assertIn('href="https://github.com/runesleo/x-reader#mcp-server"', install)
        self.assertIn(">MCP setup</a>", install)
        footer = self.app.split("<footer")[1].split("</footer>")[0]
        self.assertIn('href="https://x.com/runes_leo"', footer)
        self.assertIn("Leo (@runes_leo)", footer)
        self.assertIn('href="https://leolabs.me"', footer)

    def test_landing_pages_explain_local_reads_and_receipt_schema(self):
        for html in (self.en, self.zh):
            bounds = html.split('<ul class="bounds">')[1].split("</ul>")[0]
            self.assertIn("--local-only", bounds)
            self.assertIn("local_only", bounds)
            self.assertIn("schemas/evidence-receipt.v1.schema.json", bounds)

    def test_readme_workflow_and_video_links(self):
        root = Path(__file__).resolve().parents[1]
        url = "https://leolabs.me/workflows?utm_source=github&utm_medium=readme&utm_campaign=x-reader"
        for filename in ("README.md", "README.zh-CN.md"):
            with self.subTest(filename=filename):
                readme = (root / filename).read_text(encoding="utf-8")
                self.assertIn(f"]({url})", "\n".join(readme.splitlines()[:25]))
                self.assertIn("https://github.com/runesleo/agent-video-kit", readme)
                self.assertNotIn("claude-video-kit", readme)

    def test_public_pages_reference_favicon(self):
        icon = '<link rel="icon" href="/favicon.ico" type="image/x-icon" />'
        self.assertIn(icon, self.en)
        self.assertIn(icon, self.zh)
        self.assertIn(icon, self.app)
        self.assertTrue(
            files("x_reader.web").joinpath("favicon.ico").is_file(),
            "favicon.ico must ship with the public web assets",
        )

    def test_product_positioning_is_universal_reader_first(self):
        self.assertIn("Universal content reader", self.en)
        self.assertIn("Turn a URL into source content your AI agent can actually use.", self.en)
        self.assertIn("通用内容读取层", self.zh)
        self.assertIn("把一个链接，真正读成 AI 能用的内容。", self.zh)
        self.assertIn("Evidence Receipt is a guardrail", self.en)
        self.assertIn("Evidence Receipt 是 reader 上面的可信度机制", self.zh)

    def test_full_reader_platform_scope_is_visible(self):
        for marker in ("X / Twitter", "YouTube", "Bilibili", "Podcasts", "WeChat", "Xiaohongshu", "Telegram", "RSS"):
            self.assertIn(marker, self.en)
        for marker in ("微信公众号", "小红书", "Telegram", "RSS", "Bilibili"):
            self.assertIn(marker, self.zh)

    def test_hosted_web_is_clearly_a_subset(self):
        self.assertIn("Hosted subset", self.en)
        self.assertIn("Public X, YouTube and generic web URLs", self.en)
        self.assertIn("Hosted 子集", self.zh)
        self.assertIn("当前公开版只处理公开 X、YouTube 和普通网页", self.zh)

    def test_landing_pages_keep_evidence_contract_as_guardrail(self):
        for html in (self.en, self.zh):
            for state in ("PASS", "PARTIAL", "FAIL", "UNKNOWN"):
                self.assertIn(state, html)
            self.assertIn("npx skills add runesleo/x-reader --skill x-reader", html)
            self.assertIn("MCP", html)

    def test_app_has_search_social_metadata_and_product_links(self):
        self.assertIn('name="description"', self.app)
        self.assertIn('property="og:title"', self.app)
        self.assertIn('name="twitter:card"', self.app)
        self.assertIn('rel="canonical" href="https://xreader.leolabs.me/app"', self.app)
        self.assertIn('href="/en"', self.app)
        self.assertIn('href="/zh"', self.app)

    def test_hosted_usage_aggregate_privacy_is_disclosed(self):
        self.assertIn("90 days", self.app)
        self.assertIn("IP addresses", self.app)
        self.assertIn("No source storage", self.app)
        self.assertNotIn("<strong>No persistence</strong>", self.app)
        self.assertIn("90 days", self.en)
        self.assertIn("IP", self.en)
        self.assertIn("90 天", self.zh)
        self.assertIn("IP", self.zh)
        self.assertIn("private database may remain", self.app)
        self.assertIn("may persist until operator cleanup", self.en)
        self.assertIn("停服或关闭统计后", self.zh)
        self.assertNotIn("retained for up to 90 days", self.app)
        self.assertNotIn("retained for up to 90 days", self.en)
        self.assertNotIn("最多 90 天", self.zh)

    def test_app_has_output_native_distribution_actions(self):
        self.assertIn('id="copyReceipt"', self.app)
        self.assertIn('id="copyJson"', self.app)
        self.assertIn('id="shareReceipt"', self.app)
        self.assertIn("Generated by x-reader", self.app)

    def test_share_projection_does_not_use_source_preview(self):
        start = self.app.index("function receiptText")
        end = self.app.index("function requireResult")
        share_fn = self.app[start:end]
        self.assertIn("r.status", share_fn)
        self.assertIn("r.evidence", share_fn)
        self.assertIn("componentText(r)", share_fn)
        self.assertNotIn("content_preview", share_fn)

    def test_dynamic_source_fields_are_text_only(self):
        self.assertNotIn("innerHTML", self.app)
        self.assertIn("textContent", self.app)


if __name__ == "__main__":
    unittest.main()
