"""Offline corpus benchmark. Run from a checkout with the test dependencies."""
from collections import Counter
import hashlib
import json
from math import ceil
from pathlib import Path
import platform
from statistics import median
import sys
from time import perf_counter_ns

import html5lib
from markdown_it import MarkdownIt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from x_reader.extractor import TOKENIZER, extract_html, reduction

ROUNDS = 20
MODES = ("markdown", "llm-compact")
START, END = "<!-- bench:start -->", "<!-- bench:end -->"


def reference_blocks(html):
    """Independent source inventory. Ignore hidden panels on the archived landing page."""
    tree = html5lib.parse(html, namespaceHTMLElements=False)
    def walk(node):
        if "hidden" in node.attrib:
            return
        if node.tag == "pre":
            text = "".join(node.itertext())
            yield text if text.endswith("\n") else text + "\n"
        else:
            for child in node:
                yield from walk(child)
    return Counter(walk(tree))


def kept_blocks(reference, markdown):
    fences = Counter(t.content for t in MarkdownIt().parse(markdown) if t.type == "fence")
    return sum((reference & fences).values())


def timing(samples):
    ordered = sorted(samples)
    return {f"p{p}_ms": round(ordered[ceil(len(ordered)*p/100)-1] / 1e6, 3) for p in (50, 95)}


def summarize(rows):
    totals = {key: {unit: sum(row[key][unit] for row in rows) for unit in ("bytes", "tokens")}
              for key in ("raw", *MODES)}
    count = sum(r["code_blocks"] for r in rows)
    for mode in MODES:
        entry = totals[mode]
        for unit in ("bytes", "tokens"):
            entry[unit[:-1] + "_reduction_pct"] = reduction(totals["raw"][unit], entry[unit])
        entry["median_token_reduction_pct"] = round(median(r[mode]["token_reduction_pct"] for r in rows), 2)
        entry["preserved"] = sum(r[mode]["preserved"] for r in rows)
        entry["preservation_pct"] = round(100 * entry["preserved"] / count, 2) if count else None
    return {**totals, "code_blocks": count}


def measure():
    corpus = {p.name: p.read_bytes().decode("utf-8") for p in sorted((HERE / "fixtures").glob("*.html"))}
    if len(corpus) < 15:
        raise ValueError("Expected at least 15 HTML fixtures")
    docs = {name: extract_html(html) for name, html in corpus.items()}
    samples = {name: [] for name in corpus}
    for _ in range(ROUNDS):
        for name, html in corpus.items():
            start = perf_counter_ns()
            doc = extract_html(html)
            samples[name].append(perf_counter_ns() - start)
            if doc != docs[name]:
                raise ValueError(f"Non-deterministic output for {name}")
    rows = []
    for name, html in corpus.items():
        doc = docs[name]
        expected = reference_blocks(html)
        row = {"file": name, "sha256": hashlib.sha256(html.encode()).hexdigest(),
               **timing(samples[name]), "samples_ns": samples[name],
               "raw": doc["stats"]["raw"], "code_blocks": sum(expected.values())}
        for mode in MODES:
            row[mode] = {**doc["stats"][mode], "preserved": kept_blocks(expected, doc[mode])}
        rows.append(row)
    return {"python": platform.python_version(), "system": platform.system() + " " + platform.machine(),
            "tokenizer": TOKENIZER, "rounds": ROUNDS, "fixtures": len(rows),
            **timing([n for series in samples.values() for n in series]),
            "summary": summarize(rows), "rows": rows}


def overview(report):
    s = report["summary"]
    lines = [
        f'{report["fixtures"]} pages × {report["rounds"]} warm runs on {report["system"]}, Python {report["python"]}. '
        f'Extraction took **{report["p50_ms"]:.3f} ms p50** and **{report["p95_ms"]:.3f} ms p95**.',
        "",
        "| Output | UTF-8 bytes | Bytes saved | BPE tokens | Tokens saved | Median page saving | Code blocks kept |",
        "|---|---:|---:|---:|---:|---:|---:|",
        f'| HTML | {s["raw"]["bytes"]:,} | — | {s["raw"]["tokens"]:,} | — | — | — |',
    ]
    for mode in MODES:
        v = s[mode]
        lines.append(f'| {mode} | {v["bytes"]:,} | {v["byte_reduction_pct"]:.2f}% | {v["tokens"]:,} | '
                     f'{v["token_reduction_pct"]:.2f}% | {v["median_token_reduction_pct"]:.2f}% | '
                     f'{v["preserved"]}/{s["code_blocks"]} ({v["preservation_pct"]:.2f}%) |')
    return "\n".join(lines)


def render(report):
    lines = ["# Offline HTML extraction benchmark", "", overview(report), "",
             "The first 15 inputs are hand-authored examples. The last is the repository’s English landing page. "
             "Its embedded styles and scripts account for much of the raw input. The median gives each page one vote.",
             "", "## Per page", "",
             "| Fixture | p50 ms | p95 ms | HTML bytes | MD bytes | Compact bytes | HTML tokens | MD tokens | Compact tokens | Compact saved | Code kept (MD / compact / source) |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in report["rows"]:
        a, b, c = r["raw"], r["markdown"], r["llm-compact"]
        lines.append(f'| [{r["file"]}](fixtures/{r["file"]}) | {r["p50_ms"]:.3f} | {r["p95_ms"]:.3f} | '
                     f'{a["bytes"]} | {b["bytes"]} | {c["bytes"]} | {a["tokens"]} | {b["tokens"]} | '
                     f'{c["tokens"]} | {c["token_reduction_pct"]:.2f}% | '
                     f'{b["preserved"]} / {c["preserved"]} / {r["code_blocks"]} |')
    lines += ["", "## Method", "",
              "Run `python3 bench/run_bench.py` from the checkout. Each page warms up once. "
              "The timer wraps extract_html, including HTML parsing, rendering both modes, metadata and token counts. "
              "It excludes file reads, network, startup and comparison. Percentiles use nearest rank across all samples.",
              "", "Token counts use the bundled Whisper small multilingual BPE without added special tokens. "
              "Each total saving is 100 × (raw − output) / raw. UTF-8 counts include the final newline. "
              "The JSON envelope is excluded. A different model or corpus can change the result.",
              "", "For code, html5lib enumerates visible pre elements (excluding hidden attributes on ancestors or the block). "
              "Markdown-it parses emitted fences. Contents must match including indentation and internal blank lines, "
              "allowing a missing final line break in the input and counting duplicates separately.",
              "", "[Raw samples, corpus hashes and counts](BENCHMARK_REPORT.json)", ""]
    return "\n".join(lines)


def main():
    report = measure()
    totals = report["summary"]
    if not totals["code_blocks"]:
        raise ValueError("No reference blocks in the corpus")
    for suffix, body in (("json", json.dumps(report, ensure_ascii=False, indent=2) + "\n"),
                         ("md", render(report))):
        (HERE / ("BENCHMARK_REPORT." + suffix)).write_text(body, encoding="utf-8")
    readme = ROOT / "README.md"
    before, _, tail = readme.read_text(encoding="utf-8").partition(START)
    _, marker, after = tail.partition(END)
    if not marker:
        raise ValueError("Benchmark markers missing in README")
    readme.write_text(before + START + "\n" + overview(report) + "\n" + END + after, encoding="utf-8")
    print(overview(report))
    if any(totals[m]["preserved"] != totals["code_blocks"] for m in MODES):
        raise SystemExit("Lost code blocks")


if __name__ == "__main__":
    main()
