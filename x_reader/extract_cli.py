"""Explicit HTML format mode, separate from the legacy evidence CLI."""
import argparse
import json
import os
import sys

from urllib3.exceptions import HTTPError

from x_reader.extractor import extract_html
from x_reader.fetchers.resilient import CircuitOpen, Fetcher, read_fixture


def run_extract(args):
    parser = argparse.ArgumentParser(prog="x-reader", allow_abbrev=False)
    parser.add_argument("url", nargs="?", help="HTTP(S) URL, or optional base URL with --fixture")
    parser.add_argument("--fixture", help="read a saved HTML file with no network calls")
    parser.add_argument("--format", choices=("markdown", "json", "llm-compact"), default="markdown")
    parser.add_argument("--timeout", type=float, default=15, help="seconds per HTTP attempt")
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--backoff", type=float, default=0.25)
    parser.add_argument("--threshold", type=int, default=3)
    parser.add_argument("--cooldown", type=float, default=30)
    parser.add_argument("--stats", action="store_true", help="also write counts to stderr")
    opts = parser.parse_args(args)
    if os.getenv("X_READER_HOSTED") == "1":
        parser.error("Direct extraction is local CLI only")
    if opts.fixture is None and not opts.url:
        parser.error("Give a URL or --fixture FILE")
    try:
        client = Fetcher(opts.timeout, opts.retries, opts.backoff, opts.threshold, opts.cooldown)
        if opts.fixture is not None:
            html, url = read_fixture(opts.fixture), opts.url or ""
        else:
            html, url = client.fetch(opts.url)
        doc = extract_html(html, url)
    except (ValueError, OSError, HTTPError, CircuitOpen) as exc:
        parser.exit(1, f"x-reader: {exc}\n")
    if opts.stats:
        print(json.dumps(doc["stats"]), file=sys.stderr)
    if opts.format == "json":
        print(json.dumps(doc, ensure_ascii=False))
    else:
        sys.stdout.write(doc[opts.format])
