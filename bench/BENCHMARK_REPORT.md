# Offline HTML extraction benchmark

16 pages × 20 warm runs on Linux x86_64, Python 3.11.18. Extraction took **1.439 ms p50** and **27.673 ms p95**.

| Output | UTF-8 bytes | Bytes saved | BPE tokens | Tokens saved | Median page saving | Code blocks kept |
|---|---:|---:|---:|---:|---:|---:|
| HTML | 44,329 | — | 18,580 | — | — | — |
| markdown | 12,797 | 71.13% | 4,337 | 76.66% | 46.75% | 10/10 (100.00%) |
| llm-compact | 12,654 | 71.45% | 4,194 | 77.43% | 48.39% | 10/10 (100.00%) |

The first 15 inputs are hand-authored examples. The last is the repository’s English landing page. Its embedded styles and scripts account for much of the raw input. The median gives each page one vote.

## Per page

| Fixture | p50 ms | p95 ms | HTML bytes | MD bytes | Compact bytes | HTML tokens | MD tokens | Compact tokens | Compact saved | Code kept (MD / compact / source) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| [01-pagination.html](fixtures/01-pagination.html) | 1.982 | 2.082 | 1166 | 492 | 488 | 429 | 166 | 162 | 62.24% | 1 / 1 / 1 |
| [02-rain.html](fixtures/02-rain.html) | 1.506 | 1.665 | 986 | 342 | 339 | 379 | 111 | 108 | 71.50% | 0 / 0 / 0 |
| [03-queue.html](fixtures/03-queue.html) | 1.471 | 1.910 | 819 | 436 | 431 | 373 | 206 | 201 | 46.11% | 1 / 1 / 1 |
| [04-thread.html](fixtures/04-thread.html) | 2.122 | 3.187 | 1229 | 461 | 456 | 520 | 207 | 202 | 61.15% | 0 / 0 / 0 |
| [05-sensor.html](fixtures/05-sensor.html) | 1.595 | 1.752 | 624 | 401 | 397 | 269 | 139 | 135 | 49.81% | 0 / 0 / 0 |
| [06-fences.html](fixtures/06-fences.html) | 1.339 | 1.593 | 637 | 391 | 387 | 253 | 154 | 150 | 40.71% | 2 / 2 / 2 |
| [07-bike.html](fixtures/07-bike.html) | 1.229 | 1.429 | 555 | 404 | 399 | 211 | 138 | 133 | 36.97% | 0 / 0 / 0 |
| [08-search.html](fixtures/08-search.html) | 0.979 | 1.136 | 561 | 385 | 382 | 221 | 146 | 143 | 35.29% | 1 / 1 / 1 |
| [09-deploy.html](fixtures/09-deploy.html) | 1.497 | 2.316 | 714 | 429 | 423 | 275 | 166 | 160 | 41.82% | 2 / 2 / 2 |
| [10-interview.html](fixtures/10-interview.html) | 1.332 | 1.493 | 629 | 371 | 364 | 220 | 122 | 115 | 47.73% | 0 / 0 / 0 |
| [11-legacy-thread.html](fixtures/11-legacy-thread.html) | 1.346 | 1.494 | 786 | 271 | 268 | 357 | 132 | 129 | 63.87% | 0 / 0 / 0 |
| [12-runbook.html](fixtures/12-runbook.html) | 1.364 | 1.560 | 542 | 332 | 328 | 208 | 114 | 110 | 47.12% | 1 / 1 / 1 |
| [13-corrections.html](fixtures/13-corrections.html) | 1.313 | 1.419 | 797 | 269 | 267 | 287 | 76 | 74 | 74.22% | 0 / 0 / 0 |
| [14-rtl.html](fixtures/14-rtl.html) | 1.143 | 1.295 | 698 | 381 | 379 | 267 | 138 | 136 | 49.06% | 0 / 0 / 0 |
| [15-stream.html](fixtures/15-stream.html) | 1.252 | 2.017 | 665 | 482 | 477 | 235 | 169 | 164 | 30.21% | 2 / 2 / 2 |
| [16-x-reader.html](fixtures/16-x-reader.html) | 27.884 | 31.426 | 32921 | 6950 | 6869 | 14076 | 2153 | 2072 | 85.28% | 0 / 0 / 0 |

## Method

Run `python3 bench/run_bench.py` from the checkout. Each page warms up once. The timer wraps extract_html, including HTML parsing, rendering both modes, metadata and token counts. It excludes file reads, network, startup and comparison. Percentiles use nearest rank across all samples.

Token counts use the bundled Whisper small multilingual BPE without added special tokens. Each total saving is 100 × (raw − output) / raw. UTF-8 counts include the final newline. The JSON envelope is excluded. A different model or corpus can change the result.

For code, html5lib enumerates visible pre elements (excluding hidden attributes on ancestors or the block). Markdown-it parses emitted fences. Contents must match including indentation and internal blank lines, allowing a missing final line break in the input and counting duplicates separately.

[Raw samples, corpus hashes and counts](BENCHMARK_REPORT.json)
