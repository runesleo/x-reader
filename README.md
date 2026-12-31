# x-reader

[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/runesleo/x-reader)
[![runesleo/x-reader MCP server](https://glama.ai/mcp/servers/runesleo/x-reader/badges/score.svg)](https://glama.ai/mcp/servers/runesleo/x-reader)

Turn a saved web page or rendered X thread into Markdown. See how many tokens you save before passing the text to a retrieval pipeline.

[中文](README.zh-CN.md) · [Platform guide](PLATFORMS.md) · [Agent workflows](https://leolabs.me/workflows?utm_source=github&utm_medium=readme&utm_campaign=x-reader) · [MIT](LICENSE)

## Try it on a saved page

From this checkout, use Python 3.11 and uv. The first command installs the locked dependencies. The examples then run offline.

```sh
uv sync --locked --extra mcp --extra browser
. .venv/bin/activate
x-reader --fixture bench/fixtures/01-pagination.html --format markdown
x-reader --fixture bench/fixtures/04-thread.html --format json
x-reader --fixture bench/fixtures/03-queue.html --format llm-compact --stats
```

For the reader alone, install with `python3 -m pip install .` in a virtual environment. Python 3.10 or newer is supported.

The pagination example keeps the Python loop, including its indentation, and resolves the link to the API limits. The thread example returns three posts in document order. Try a saved page of your own with `--fixture` and add its original URL as a positional argument to resolve relative links offline.

## What the benchmark measures

<!-- bench:start -->
16 pages × 20 warm runs on Linux x86_64, Python 3.11.18. Extraction took **1.439 ms p50** and **27.673 ms p95**.

| Output | UTF-8 bytes | Bytes saved | BPE tokens | Tokens saved | Median page saving | Code blocks kept |
|---|---:|---:|---:|---:|---:|---:|
| HTML | 44,329 | — | 18,580 | — | — | — |
| markdown | 12,797 | 71.13% | 4,337 | 76.66% | 46.75% | 10/10 (100.00%) |
| llm-compact | 12,654 | 71.45% | 4,194 | 77.43% | 48.39% | 10/10 (100.00%) |
<!-- bench:end -->

The [per-page report](bench/BENCHMARK_REPORT.md) includes 15 authored HTML examples and one snapshot of this project’s English landing page. The landing page contains much more markup than the short examples, so check the median before projecting savings. Timings cover parsing, both renderings and token counting in memory. They exclude network and startup.

Counts use the bundled [Whisper small multilingual tokenizer](https://huggingface.co/Systran/faster-whisper-small/blob/536b0662742c02347bc0e980a01041f333bce120/tokenizer.json) with no added special tokens. The totals are exact for this BPE vocabulary. For a model with a different vocabulary, use its tokenizer to estimate cost. The [compressed vocabulary](x_reader/whisper-small.json.gz) ships with a copy of the [Whisper license](x_reader/WHISPER-LICENSE).

## Choose a format

| Option | Standard output |
|---|---|
| `--format markdown` | Headings, paragraphs, fenced code, links, images and pipe tables |
| `--format llm-compact` | The same blocks with less vertical space, preserving code and link targets |
| `--format json` | Both strings, metadata, ordered posts and counts in the [v1 schema](schemas/extraction.v1.schema.json) |
| `--json` | The existing multi-platform reader’s UnifiedContent payload and evidence receipt |

With the three HTML formats, `--stats` writes JSON to stderr and leaves stdout clean. Stats compare the decoded input with each UTF-8 output string, including its final newline. Negative savings mean Markdown grew. The JSON envelope has its own cost. Word counts approximate visible words and count CJK characters individually. Missing metadata strings are empty.

```sh
x-reader https://www.iana.org/help/example-domains --format markdown --timeout 8 --retries 2
x-reader --fixture bench/fixtures/12-runbook.html --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["stats"]["llm-compact"])'
```

Direct HTML extraction makes no inbox writes. It reads static public HTML or XHTML up to 2.5 MiB. Scripts never run. The parser uses semantic regions, common noise markers and inline visibility rules. It cannot infer every layout, expand merged cells or certify that a page is complete. For X, supply a rendered snapshot with tweet bodies. An empty shell fails, and a partial snapshot can only yield the posts it contains.

## Reuse the circuit breaker

```python
from x_reader.extractor import extract_html
from x_reader.fetchers.resilient import Fetcher

client = Fetcher(timeout=8, retries=2, backoff=0.25, threshold=3, cooldown=30)
html, final_url = client.fetch("https://www.iana.org/help/example-domains")
doc = extract_html(html, final_url)
print(doc["metadata"], doc["stats"]["markdown"])
```

Each attempt has a timeout in seconds. HTTP 429, 5xx and transient transport failures retry after exponentially increasing delays capped at 30 seconds. A valid `Retry-After` in seconds or HTTP-date form sets a minimum wait. If it exceeds 30 seconds, the read fails with the HTTP status instead of retrying early. Each of up to five redirects gets a fresh destination check. Three exhausted reads open that host’s circuit by default. After 30 seconds one probe can try again. State belongs to the client and ends when a CLI process exits.

## MCP Server

Run `x-reader-mcp` from the environment above for the platform tools. The [platform guide](PLATFORMS.md) covers evidence receipts, optional media support, third-party requests and local storage. The [CLI and MCP quickstart](docs/QUICKSTART_MCP_CLI.md) covers agent setup.

To turn saved sources into a repeatable research process, see [Leo Labs workflows](https://leolabs.me/workflows/). For video work, see [agent-video-kit](https://github.com/runesleo/agent-video-kit).

## Reproduce the results

Run `python3 bench/run_bench.py` to refresh both reports and the table above. The tests recompute every count and compare the reports with this README.

On a machine with Chromium support, run the integration suites after installing the browser.

```sh
python3 -m playwright install chromium
python3 -m unittest discover -s tests
python3 -m unittest discover -s skills/link-reader/tests
```

On a Linux host without IP sockets, `python3 tests/run_offline.py` runs both suites using local socket pairs and Node.js for the WeChat script. This exercises the same assertions with a fixture DOM and fixed layout. Use the browser run for real CSS layout and TCP coverage.

## Community & contact

- Hosted web beta: [xreader.leolabs.me/app](https://xreader.leolabs.me/app?utm_source=github_readme)
- Updates & demos: [@runes_leo](https://x.com/runes_leo) · [Telegram channel](https://t.me/runesgangalpha) · [Telegram group](https://t.me/runesgang)
- Custom agent workflows & commercial inquiries: `hello@leolabs.me` (WeChat: `LeolabsAI`)

## Roadmap

Check first use with empty input, an invalid link and a real public post. Trace results to the original and label missing material before extending cross-source citations.
