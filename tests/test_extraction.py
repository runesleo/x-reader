from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from markdown_it import MarkdownIt

from x_reader.extract_cli import run_extract
from x_reader.extractor import count_tokens, extract_html
from x_reader.fetchers.resilient import read_fixture

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "bench/fixtures"
SCHEMA = json.loads((ROOT / "schemas/extraction.v1.schema.json").read_text())
VALIDATE = Draft202012Validator(SCHEMA)


def read(name):
    return extract_html(read_fixture(FIX / name))


def md(html):
    return extract_html(html)["markdown"]


class Normalization(unittest.TestCase):
    def test_broken_list_and_implicit_paragraphs(self):
        value = read("07-bike.html")["markdown"]
        self.assertIn("pedal.\n\nWith", value)
        self.assertEqual(value.count("\n- "), 3)
        self.assertIn("?id=3&v=2", value)

    def test_hidden_nodes_keep_their_tails(self):
        self.assertEqual(md("<p>a<i hidden>bad</i>b<script>c</script>d</p>"), "abd\n")

    def test_skip_css_and_aria(self):
        self.assertEqual(md('<p>One <s style="DISPLAY: none !important;">x</s>'
                            '<i aria-hidden="true">x</i>two</p>'), "One two\n")

    def test_clean_news(self):
        text = read("02-rain.html")["markdown"]
        for fragment in ("luggage", "regional news", "cookies", "window.reader", "Markets"):
            self.assertNotIn(fragment, text)
        self.assertIn("> We sounded", text)

    def test_article_template_is_inert(self):
        self.assertEqual(md("<article><p>Ok</p><template><p>bad</p></template></article>"), "Ok\n")

    def test_title_only_rejected(self):
        with self.assertRaises(ValueError):
            md("<title>Loading</title><nav>Loading</nav>")

    def test_budget(self):
        with self.assertRaises(ValueError):
            md("<div>" * 400 + "x")

    def test_cjk_and_combined_emoji(self):
        result = extract_html("<p>你<span>好</span> 🌱 👩🏽‍💻</p>")
        self.assertEqual(result["metadata"]["word_count"], 2)
        self.assertEqual(result["markdown"], "你好 🌱 👩🏽‍💻\n")

    def test_rtl_link(self):
        self.assertIn("[الخريطة](https://city.example.org/map)", read("14-rtl.html")["markdown"])

    def test_entity_decoded_once(self):
        self.assertEqual(md("<p>one &amp;amp; two&nbsp;three</p>"), "one &amp; two three\n")

    def test_code_preserves_whitespace(self):
        source = "<pre><code class='language-py'> if x &lt; 2:\n\n    y = 3  \n</code></pre>"
        for key in ("markdown", "llm-compact"):
            self.assertEqual(extract_html(source)[key], "```py\n if x < 2:\n\n    y = 3  \n```\n")

    def test_br_inside_pre(self):
        self.assertIn("abc\n  def", md("<pre>abc<br>  def</pre>"))

    def test_dynamic_fence(self):
        tokens = MarkdownIt().parse(read("06-fences.html")["markdown"])
        blocks = [t for t in tokens if t.type == "fence"]
        self.assertEqual([b.info for b in blocks], ["markdown", "js"])
        self.assertIn('```js\nif (a < b)', blocks[0].content)

    def test_literal_ticks(self):
        self.assertEqual(md("<p><code>`lang`</code></p>"), "`` `lang` ``\n")


    def test_code_syntax_comment_span_preserved(self):
        source = "<pre><code class='language-py'><span class='token comment'># keep comment</span>\nx = 1\n</code></pre>"
        self.assertEqual(md(source), "```py\n# keep comment\nx = 1\n```\n")

    def test_table_cell_multiple_blocks_separated(self):
        source = "<table><tr><th>Rule</th></tr><tr><td><p>Allowed</p><p>Denied</p></td></tr></table>"
        self.assertEqual(md(source), "| Rule |\n| --- |\n| Allowed<br>Denied |\n")

    def test_table_pipes_and_ragged_rows(self):
        text = read("05-sensor.html")["markdown"]
        self.assertIn(r"North \| A", text)
        self.assertIn("| Reference | 7.2 |  |", text)
        self.assertIn("| --- | --- | --- |", text)

    def test_lists_and_base(self):
        text = read("09-deploy.html")["markdown"]
        self.assertIn("3. Compare it with [the file manifest](https://docs.example.net/reference/files)", text)

    def test_dangerous_scheme_removed(self):
        self.assertEqual(md('<a href="jav&#x61;script:alert(1)">label</a>'), "label\n")

    def test_markdown_label_and_parentheses(self):
        self.assertEqual(md('<a href="a (b)">[see]</a>'), "[\\[see\\]](a%20%28b%29)\n")

    def test_ld_and_canonical(self):
        fields = read("02-rain.html")["metadata"]
        self.assertEqual((fields["author"], fields["date"]), ("Jo Díaz", "2026-12-09"))
        self.assertEqual(read("01-pagination.html")["metadata"]["canonical_url"], "https://docs.example.org/api/pages")

    def test_invalid_ld(self):
        self.assertEqual(md('<script type="application/ld+json">{</script><p>body</p>'), "body\n")

    def test_relative_canonical(self):
        doc = extract_html('<link rel="canonical" href="../post"><p>ok</p>', "https://site.test/a/b")
        self.assertEqual(doc["metadata"]["canonical_url"], "https://site.test/post")

    def test_thread_order(self):
        doc = read("04-thread.html")
        self.assertEqual([p["url"] for p in doc["posts"]],
                         [f"https://x.com/millnotes/status/{n}" for n in (401, 402, 403)])
        self.assertNotIn("views", doc["markdown"])
        self.assertEqual(doc["metadata"]["author"], "@millnotes")
        self.assertIn("twice.  \nThe", doc["posts"][0]["text"])

    def test_duplicate_pinned_post(self):
        posts = read("11-legacy-thread.html")["posts"]
        self.assertEqual(len(posts), 2)
        self.assertIn("离线地图", posts[1]["text"])

    def test_nested_table_rows_stay_in_their_own_cell(self):
        text = md("<table><tr><td>outer<table><tr><td>inner</td></tr></table></td></tr></table>")
        self.assertEqual(text.count("inner"), 1)
        self.assertEqual(len(text.splitlines()), 2)

    def test_broken_json_ld_strings_do_not_break_utf8_output(self):
        html = (r'<script type="application/ld+json">{"@type":"Article","headline":"\ud800",'
                r'"author":["Ada","\udc00"],"datePublished":"2026-12-30"}</script><p>body</p>')
        doc = extract_html(html)
        json.dumps(doc, ensure_ascii=False).encode("utf-8")
        self.assertEqual(doc["metadata"]["author"], "Ada")
        self.assertEqual(doc["metadata"]["date"], "2026-12-30")
        self.assertEqual(doc["markdown"], "body\n")

    def test_linked_status_is_not_the_posts_identity(self):
        html = ('<article class="tweet"><p class="tweet-text">See <a href="/a/status/1">this</a></p>'
                '<a href="/b/status/2"><time>today</time></a></article>'
                '<article class="tweet"><a href="/a/status/1">original</a>'
                '<p class="tweet-text">First post</p></article>')
        doc = extract_html(html, "https://x.com/")
        self.assertEqual([p["url"] for p in doc["posts"]],
                         ["https://x.com/b/status/2", "https://x.com/a/status/1"])
        self.assertIn("[this](https://x.com/a/status/1)", doc["markdown"])

    def test_exact_counts(self):
        self.assertEqual(count_tokens("Hello, world!"), 4)
        self.assertEqual(count_tokens("你好！"), 4)
        html = "<p>Hello, world!</p>"
        doc = extract_html(html)
        stats = doc["stats"]
        self.assertEqual(stats["raw"], {"tokens": 9, "bytes": 20})
        for mode in ("markdown", "llm-compact"):
            self.assertEqual(stats[mode]["tokens_saved"], 9 - count_tokens(doc[mode]))

    def test_negative_savings_reported(self):
        self.assertLess(extract_html("x")["stats"]["markdown"]["tokens_saved"], 0)

    def test_schema_every_fixture(self):
        Draft202012Validator.check_schema(SCHEMA)
        for path in FIX.glob("*.html"):
            with self.subTest(name=path.name):
                VALIDATE.validate(read(path.name))


class ExtractionCLI(unittest.TestCase):
    def invoke(self, *args):
        return subprocess.run([sys.executable, "-m", "x_reader.cli", *map(str, args)],
                              text=True, capture_output=True, timeout=10)

    def test_json_cli(self):
        out = self.invoke("--fixture", FIX / "01-pagination.html", "--format", "json")
        self.assertEqual(out.returncode, 0, out.stderr)
        VALIDATE.validate(json.loads(out.stdout))

    def test_compact_stats_are_separate(self):
        out = self.invoke("--format=llm-compact", "--fixture", FIX / "03-queue.html", "--stats")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stderr)["llm-compact"]["tokens"], count_tokens(out.stdout))
        self.assertIn("订单", out.stdout)

    def test_no_network_in_fixture_mode(self):
        output = io.StringIO()
        with patch("x_reader.fetchers.resilient.Fetcher.fetch", side_effect=AssertionError), redirect_stdout(output):
            run_extract(["https://offline.example/", "--fixture", str(FIX/"01-pagination.html")])
        self.assertIn("https://offline.example/api/limits", output.getvalue())

    def test_missing_fixture(self):
        out = self.invoke("--fixture", FIX / "absent.html")
        self.assertEqual(out.returncode, 1)
        self.assertEqual(out.stdout, "")

    def test_no_mixing_legacy_json(self):
        self.assertEqual(self.invoke("--format", "json", "--json", "https://example.org").returncode, 2)

    def test_reject_unknown_format(self):
        self.assertEqual(self.invoke("--format", "pdf").returncode, 2)

    def test_invalid_timeout(self):
        self.assertEqual(self.invoke("--timeout", "nan", "https://example.org").returncode, 1)

    def test_missing_source(self):
        self.assertEqual(self.invoke("--format", "markdown").returncode, 2)
