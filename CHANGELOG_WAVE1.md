# Wave 1 · Local HTML extraction

This staging build adds opt-in HTML extraction to the existing CLI and keeps the published version number unchanged.

- Use `--fixture` for offline HTML or `--format` with one public URL for a direct read. Markdown, compact text and JSON share a single HTML5 parse.
- Preserve code indentation, fenced examples, linked table cells, article metadata and the order of rendered X posts. Repeated status IDs are emitted once.
- Inspect the exact byte and token deltas in JSON or with `--stats`. The bundled multilingual BPE works offline.
- Reuse a Python `Fetcher` to share a circuit breaker across reads. Pinned requests check redirect targets, bound response size and close each connection before retrying.
- Reproduce the [16-page benchmark](bench/BENCHMARK_REPORT.md) with `python3 bench/run_bench.py`. It regenerates the README table and both reports. Regression tests compare the code block contents, source hashes and counts.
- The original `--json` receipt, MCP tools, inbox and hosted routes retain their existing interfaces. See the [platform guide](PLATFORMS.md) for those paths.

Direct HTML mode reads what is present in the response. JavaScript-only pages may require a rendered snapshot. The offline test runner uses a Node fixture DOM for WeChat and socket pairs for local HTTP. Browser layout and internet access require separate integration runs.
