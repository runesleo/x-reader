#!/usr/bin/env python3
"""Compare CLI and MCP receipts offline. Requires the x-reader[mcp] extra."""
import asyncio
import io
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from loguru import logger

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ARTICLE = "https://journal.example.org/field-notes"
TEASER = "https://journal.example.org/preview"
PAGES = {
    ARTICLE: """<title>Field notes</title><main><h1>River survey</h1>
        <p>We recorded the water temperature at two stations every morning for three
        weeks. At the bridge, the largest swings coincided with the incoming tide.
        The upstream station stayed within half a degree of its starting value.</p>
        <p>We exchanged the sensors on day ten. The pattern stayed with the station,
        so the next survey will include a third site near the inlet.</p></main>""",
    TEASER: "<p>Our next survey covers three new sites. Subscribe to continue reading.</p>",
}


class Response(io.BytesIO):
    status = 200
    headers = {"Content-Type": "text/html"}


def offline_request(url, *args, **kwargs):
    return io.BytesIO(), Response(PAGES[url].encode()), "203.0.113.1"


async def inline(func, *args, **kwargs):
    """Run the in-memory reader without a worker pool."""
    return func(*args, **kwargs)


def compare():
    from x_reader import cli, mcp_server
    from x_reader.evidence import validate_evidence_receipt

    urls = [ARTICLE, TEASER]
    output = io.StringIO()
    with redirect_stdout(output):
        cli.cmd_fetch(urls, json_output=True, local_only=True)
    cli_rows = json.loads(output.getvalue())
    mcp_rows = json.loads(asyncio.run(mcp_server.read_batch(urls, local_only=True)))

    receipts = [row["receipt"] for row in cli_rows]

    def comparable(rows):
        # The two calls record different fetch times.
        return [{k: v for k, v in row["receipt"].items() if k != "fetched_at"} for row in rows]

    if comparable(cli_rows) != comparable(mcp_rows):
        raise RuntimeError("CLI and MCP receipts differ")
    if [r["status"] for r in receipts] != ["PASS", "PARTIAL"]:
        raise RuntimeError("Unexpected evidence status")
    for receipt in receipts:
        errors = validate_evidence_receipt(receipt)
        if errors:
            raise ValueError(errors)
    print(json.dumps(receipts, indent=2))


def main():
    logger.disable("x_reader")
    # The server opens its inbox on import. Isolate it and disable persistence.
    original = Path.cwd()
    settings = {
        "X_READER_HOSTED": "1",
        "X_READER_ALLOWED_PLATFORMS": "generic",
        "PYTHON_DOTENV_DISABLED": "1",
    }
    with (
        TemporaryDirectory() as directory,
        patch.dict(os.environ, settings),
        patch("asyncio.to_thread", inline),
        patch("socket.getaddrinfo", side_effect=AssertionError("Unexpected DNS")),
        patch("x_reader.reader.validate_url", lambda url: url),
        patch("x_reader.fetchers.jina._request_pinned", offline_request),
    ):
        os.chdir(directory)
        try:
            compare()
        finally:
            os.chdir(original)


if __name__ == "__main__":
    main()
