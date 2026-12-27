#!/usr/bin/env python3
"""Offline generic HTML extraction and receipt benchmark. See benchmarks/README.md."""
import argparse
import asyncio
import io
import json
import math
import os
import platform
import re
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import html5lib
from loguru import logger

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from x_reader.evidence import build_receipt
from x_reader.fetchers import jina
from x_reader.reader import UniversalReader


URL = "https://journal.example.org/issues/current"
NAV = '<nav><a href="/directory">DirectoryMenu</a></nav>'
FOOT = '<footer><a href="/legal">LegalFooter</a></footer>'
BOILERPLATE_LINKS = (("DirectoryMenu", "/directory"), ("LegalFooter", "/legal"), ("推荐阅读", "/related"))
NOISE = ("DirectoryMenu", "LegalFooter", "ConsentBanner", "RelatedBox", "TrackerJS", "ThemeCSS", "BrandSVG")


@dataclass(frozen=True)
class Fixture:
    name: str
    html: str
    headings: tuple[str, ...]
    links: tuple[tuple[str, str], ...]
    encoding: str = "utf-8"


def fixtures():
    def page(content, extra=""):
        return (f"<!doctype html><title>Engineering review</title>{NAV}{extra}"
                f"<main>{content}</main>{FOOT}")

    topics = ("Queue depth", "Worker leases", "Retry delays", "Backpressure", "Checkpoint recovery")
    sections = "".join(
        f"<section><h2>{topic}</h2><p>During experiment {i} we replayed the morning traffic at "
        f"{i * 200} requests per second. The queue drained in {90 // i} seconds after we switched "
        "to bounded batches. A worker keeps its lease until the last record is durable.</p>"
        f"<pre><code>batch = queue.take({i * 8})\nstore.commit(batch)</code></pre>"
        "<p>We recorded the oldest pending timestamp before acknowledging each batch. This revealed "
        "slow consumers even when the average service time barely changed.</p></section>"
        for i, topic in enumerate(topics, 1)
    )
    yield Fixture("technical", page(
        '<h1>Replaying traffic</h1><a href="../trace">Trace format</a>' + sections +
        '<a href="https://lab.example.org/log">Experiment log</a>',
        '<aside>RelatedBox</aside><div>ConsentBanner: Accept cookies</div>' + NAV * 25),
        ("Replaying traffic", *topics), (("Trace format", "../trace"), ("Experiment log", "https://lab.example.org/log")))

    paragraphs = "".join(
        f'<section class="rich_media_area"><div><p>第{i}天，研究人员沿河岸走访社区，'
        f'在清晨和傍晚分别记录水温。当天共有{i * 3}位志愿者参加，大家把传感器的数据与手写笔记逐一核对。'
        '我们发现，靠近桥墩的测点受潮汐影响更明显，因此保留了两组原始数据。</p></div></section>'
        for i in range(1, 17)
    )
    yield Fixture("chinese", page(
        '<article><h1>江边的观测日记</h1>' + '<div class="wx_wrap">' * 35 + paragraphs +
        '</div>' * 35 + '<h2>附录</h2><a href="/map">观测地图</a></article>',
        '<aside>广告 RelatedBox <a href="/related">推荐阅读</a></aside>' * 15),
        ("江边的观测日记", "附录"), (("观测地图", "/map"),))

    rows = "".join(f"<tr><td>region_{i}</td><td>観測地点 {i}</td><td>서울 센서 {i}</td></tr>" for i in range(24))
    yield Fixture("docs", page(
        '<h1>Sensor API</h1><section><h2>設定方法</h2><p>Use <code>region</code> to select the recording '
        'station. Consultez le <a href="/guide">manuel français</a> ou les <a href="#codes">codes régionaux</a>.'
        ' The server returns a timestamp in UTC and an uncertainty interval for each reading. '
        'When a station is offline the response includes the last successful observation and its age. '
        'Check that age before using the measurement in an alert.</p><h3 id="codes">Region codes</h3><table><tr><th>ID</th><th>日本語</th><th>한국어</th></tr>'
        + rows + '</table></section>'), ("Sensor API", "設定方法", "Region codes"),
        (("manuel français", "/guide"), ("codes régionaux", "#codes")))

    assets = ("<script>" + "TrackerJS.push({event:'impression',slot:42});" * 2500 + "</script><style>"
              + ".ThemeCSS{display:flex;margin:auto}" * 1400 + "</style>"
              + "<svg><title>BrandSVG</title>" + '<path d="M0 0L5 5"/>' * 300 + "</svg>")
    yield Fixture("news", page(
        '<h1>Night train returns</h1><p>The railway will restore overnight services on the coastal line next month. '
        'Crews have replaced the signals and rebuilt the platform at the ferry terminal. '
        'Passengers can bring bicycles on both departures and reserve a sleeping berth at the station. '
        'The first train leaves the capital at midnight and arrives before the morning ferry.</p>'
        '<a href="/times">Summer timetable</a>', assets), ("Night train returns",), (("Summer timetable", "/times"),))

    yield Fixture("legacy", '<meta charset=windows-1252>' + NAV + FOOT +
                  '<h1>Café archives</h1><p>François reviewed the <a href="old.htm">printed index</a>.'
                  ' The collection covers fifty years of correspondence between printers in Paris and Montréal. '
                  'The catalogue lists each edition by date and records corrections in the margins of the proofs. '
                  'Readers can compare the original pagination with the revised numbering below.'
                  '<ul><li>Résumé<li>Édition spéciale</ul><table>' +
                  ''.join(f'<tr><td>Volume {i}<td>Épreuves révisées à Montréal' for i in range(18)),
                  ("Café archives",), (("printed index", "old.htm"),), "cp1252")
    yield Fixture("paywall", page(
        "<p>The railway will publish the full schedule on Monday. The first overnight "
        "departure is already sold out. Subscribe to continue reading.</p>"), (), ())
    yield Fixture("thin", page("<p>The next edition of the journal will arrive on Friday.</p>"), (), ())
    yield Fixture("challenge", page('<p>Please complete the captcha to continue reading this report.</p>',
                                    '<script>TrackerJS()</script>'), (), ())


class Response(io.BytesIO):
    status = 200
    headers = {"Content-Type": "text/html"}


async def inline(func, *args, **kwargs):
    """Exclude worker scheduling while running the real synchronous fetcher."""
    return func(*args, **kwargs)


def counts(fixture, content):
    def score(checks):
        checks = list(checks)
        return sum(checks), len(checks)

    lines = set(content.splitlines())
    titles = {re.sub(r"^#{1,6} +", "", line) for line in lines}
    return {
        "labels": score(label in content for label, _ in fixture.links),
        "targets": score(href in content for _, href in fixture.links),
        "headings": score(title in titles for title in fixture.headings),
        "markdown_headings": score(any(f"{'#' * level} {title}" in lines for level in range(1, 7))
                                   for title in fixture.headings),
        "dropped": score(label not in content and href not in content
                         for label, href in BOILERPLATE_LINKS if label in fixture.html),
        "leaks": score(marker in content for marker in NOISE if marker in fixture.html),
    }


def summarize(name, samples, sizes, checks):
    raw, extracted, raw_tokens, extracted_tokens = sizes
    return {
        "name": name,
        "median_ms": round(statistics.median(samples), 3),
        "p95_ms": round(sorted(samples)[math.ceil(.95 * len(samples)) - 1], 3),
        "mean_ms": round(statistics.mean(samples), 3),
        "raw_bytes": raw, "extracted_bytes": extracted,
        "raw_tokens": raw_tokens, "extracted_tokens": extracted_tokens,
        "reduction_pct": round(100 * (1 - extracted_tokens / raw_tokens), 2),
        **{key: {"count": n, "total": total, "pct": round(100 * n / total, 2) if total else None}
           for key, (n, total) in checks.items()},
    }


async def run(iterations, warmups):
    rows, samples, sizes, totals = [], [], [0] * 4, {}
    reader = UniversalReader(local_only=True)
    for fixture in fixtures():
        raw = fixture.html.encode(fixture.encoding)
        elapsed = []
        previous = None

        def pinned(*args, **kwargs):
            return io.BytesIO(), Response(raw), "203.0.113.1"

        with patch.object(jina, "_request_pinned", pinned):
            for i in range(warmups + iterations):
                start = time.perf_counter_ns()
                item = await reader.read(URL)
                receipt = build_receipt(item.to_dict(), requested_url=URL)
                duration = (time.perf_counter_ns() - start) / 1e6
                if i >= warmups:
                    elapsed.append(duration)
                result = (item.content, receipt["status"], receipt["reason_code"])
                if previous is not None and result != previous:
                    raise RuntimeError(f"Inconsistent extraction for {fixture.name}")
                previous = result

        length = len(item.content.encode())
        size = [len(raw), length, math.ceil(len(raw) / 4), math.ceil(length / 4)]
        checks = counts(fixture, item.content)
        row = summarize(fixture.name, elapsed, size, checks)
        rows.append(dict(row, status=receipt["status"], reason_code=receipt["reason_code"]))
        samples.extend(elapsed)
        sizes = [a + b for a, b in zip(sizes, size)]
        for key, (n, total) in checks.items():
            a, b = totals.get(key, (0, 0))
            totals[key] = a + n, b + total

    return {"python": platform.python_version(), "platform": platform.platform(), "html5lib": html5lib.__version__,
            "iterations": iterations, "warmups": warmups, "fixtures": rows,
            "aggregate": summarize("All", samples, sizes, totals)}


def markdown(report):
    print("| Fixture | Receipt | Median ms | p95 ms | Mean ms | Bytes in → out | Est. tokens in → out | Saved | Labels | Targets | Titles | ATX | Nav dropped | Leaks |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in [*report["fixtures"], report["aggregate"]]:
        rates = [f"{s['count']}/{s['total']}" if s["total"] else "—"
                 for s in (row[k] for k in ("labels", "targets", "headings", "markdown_headings", "dropped", "leaks"))]
        print(f"| {row['name']} | {row.get('status', '—')} | {row['median_ms']} | {row['p95_ms']} | "
              f"{row['mean_ms']} | {row['raw_bytes']} → {row['extracted_bytes']} | "
              f"{row['raw_tokens']} → {row['extracted_tokens']} | {row['reduction_pct']}% | "
              + " | ".join(rates) + " |")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=20)
    parser.add_argument("--warmups", type=int, default=2)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--markdown", action="store_true", help="print Markdown (default)")
    args = parser.parse_args()
    if args.iterations < 1 or args.warmups < 0:
        parser.error("iterations must be positive and warmups nonnegative")
    logger.disable("x_reader")
    with patch.dict(os.environ, X_READER_HOSTED="1", X_READER_ALLOWED_PLATFORMS="generic"), \
            patch("x_reader.reader.validate_url", lambda url: url), patch("asyncio.to_thread", inline), \
            patch("socket.getaddrinfo", side_effect=AssertionError("unexpected DNS")):
        report = asyncio.run(run(args.iterations, args.warmups))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        markdown(report)


if __name__ == "__main__":
    main()
