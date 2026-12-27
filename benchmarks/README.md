# First-success benchmark

This benchmark measures one thing: **did x-reader actually retrieve the requested source layer?**

It is a live canary, not a deterministic CI suite. Public websites, login walls, and anti-bot behavior change.

## Coverage states

| State | Meaning |
|---|---|
| `READ` | Requested textual body/post was retrieved |
| `PARTIAL` | Some source layer was retrieved, but not the whole requested source |
| `AUTH_REQUIRED` | A local login/session is the remaining blocker |
| `FAILED` | Supported retrieval paths did not return usable content |

## Run

```bash
python scripts/first_success_smoke.py \
  https://example.com \
  https://x.com/dontbesilent/status/2103875422522077377
```

The smoke emits JSON receipts. Do not turn `PARTIAL` into `READ` in documentation or demos.

## Verified local snapshot — 2026-09-27

The same two-URL canary above was run from a fresh editable install:

| URL | Overall | Components / evidence |
|---|---|---|
| `https://example.com` | `READ` | substantial public web body retrieved |
| `https://x.com/dontbesilent/status/2103875422522077377` | `PARTIAL` | post text=`READ` via oEmbed; attached media=`PARTIAL` because the base CLI did not retrieve/transcribe it |

This is a dated external canary, not a permanent availability guarantee; the X post is third-party content and may disappear or change availability.

## Target matrix

| Class | Minimum acceptance |
|---|---|
| Public web/article | `READ` |
| Public X status | post text must be `READ`; overall source is `READ` only when media_status=`none`, otherwise conservatively `PARTIAL` |
| YouTube/Bilibili | `PARTIAL` is honest for base CLI until subtitles/transcript are retrieved |
| X post + attached video | text and media must be reported separately |
| WeChat/XHS | `READ` when body is extracted; otherwise `AUTH_REQUIRED` or `FAILED` |
| Podcast/direct audio | `PARTIAL` until spoken content is transcribed |

A broken public URL should become either a regression fixture after a fix or a documented limitation.

## Offline HTML-to-Markdown extraction benchmark

Run from the repository root with the project installed in `.venv`. The [moat benchmark](../docs/MOAT_BENCHMARK.md) and the live canary above cover source access. This benchmark isolates what survives extraction once the bytes are available.

```bash
.venv/bin/python benchmarks/html_extraction_benchmark.py --iterations 20 --markdown
.venv/bin/python benchmarks/html_extraction_benchmark.py --iterations 20 --json
```

The local fallback produces **plain text**. A connected read can return Markdown from Jina when the page matches. This offline run measures the fallback and scores visible text separately from link destinations and Markdown heading syntax.

### How to read the results

- Eight fixed inputs cover an English engineering post, a Chinese article, multilingual API tables, script-heavy news, malformed Windows-1252 HTML, a subscription teaser, a thin page and a CAPTCHA. The last three check evidence classification. Their extracted text includes the warning or preview.
- Each read uses in-memory response bytes, disabled DNS, inline execution and no persistence. Timing spans `UniversalReader.read` through receipt construction, including decoding, parsing and evidence checks. Each fixture gets two untimed warmups and 20 timed reads. The script checks content, status and reason for consistency. The last row pools all 160 timings. p95 uses nearest rank.
- Input bytes use the source encoding. Output bytes count UTF-8 body text only. Estimated tokens round each byte count up to the next multiple of four and divide by four. Savings equal one minus total estimated output tokens divided by total estimated input tokens. This proxy varies in accuracy by language. The news page accounts for 91% of input bytes, so its savings dominate the total.
- Labels and targets count expected article link text and literal destinations independently. Titles count standalone heading text. ATX counts headings prefixed with one to six `#` characters and a space. Nav dropped requires both label and target to disappear. Leaks count distinct planted markers per page for navigation, footer, consent, sidebar, JavaScript, CSS and SVG. A dash means no applicable checks.

### Local measurements · 2026-12-27

CPython 3.11.18, html5lib 1.1, Linux 6.12.115+ x86_64, glibc 2.41, Intel Xeon. Timing varies by machine and load.

| Fixture | Receipt | Median ms | p95 ms | Mean ms | Bytes in → out | Est. tokens in → out | Saved | Labels | Targets | Titles | ATX | Nav dropped | Leaks |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| technical | PASS | 15.936 | 17.319 | 16.108 | 3978 → 2169 | 995 → 543 | 45.43% | 2/2 | 0/2 | 6/6 | 0/6 | 2/2 | 0/4 |
| chinese | PASS | 17.914 | 19.496 | 18.744 | 7615 → 4495 | 1904 → 1124 | 40.97% | 1/1 | 0/1 | 2/2 | 0/2 | 3/3 | 0/3 |
| docs | PASS | 17.305 | 18.851 | 17.504 | 2509 → 1422 | 628 → 356 | 43.31% | 2/2 | 0/2 | 3/3 | 0/3 | 2/2 | 0/2 |
| news | PASS | 27.462 | 29.659 | 28.224 | 168131 → 373 | 42033 → 94 | 99.78% | 1/1 | 0/1 | 1/1 | 0/1 | 2/2 | 0/5 |
| legacy | PASS | 10.453 | 11.682 | 10.696 | 1391 → 1149 | 348 → 288 | 17.24% | 1/1 | 0/1 | 1/1 | 0/1 | 2/2 | 0/2 |
| paywall | PARTIAL | 1.701 | 2.006 | 1.771 | 301 → 135 | 76 → 34 | 55.26% | — | — | — | — | 2/2 | 0/2 |
| thin | UNKNOWN | 1.515 | 2.478 | 2.469 | 220 → 54 | 55 → 14 | 74.55% | — | — | — | — | 2/2 | 0/2 |
| challenge | FAIL | 1.624 | 1.735 | 1.625 | 254 → 60 | 64 → 15 | 76.56% | — | — | — | — | 2/2 | 0/3 |
| All | — | 15.661 | 27.898 | 12.143 | 184399 → 9857 | 46103 → 2468 | 94.65% | 7/7 | 0/7 | 13/13 | 0/13 | 17/17 | 0/23 |
