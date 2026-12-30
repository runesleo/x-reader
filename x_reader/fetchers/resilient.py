"""Bounded, pinned public HTML reads. Reuse a client across a batch."""
from dataclasses import dataclass
from datetime import timezone
from email.message import Message
from email.utils import parsedate_to_datetime
import math
from pathlib import Path
from threading import Lock
import time
from urllib.parse import urlsplit

from urllib3.exceptions import ProtocolError, TimeoutError as TransportTimeout

from x_reader.fetchers import jina
from x_reader.utils.url_validator import canonical_url


MAX_RETRY_DELAY = 30


def _retry_after(header):
    value = (header or "").strip()
    if not value:
        return 0
    if value.isascii() and value.isdigit():
        # Very long delays overflow to infinity and exceed our wait budget.
        return float(value)
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is None:  # obsolete asctime HTTP-date is also UTC
            when = when.replace(tzinfo=timezone.utc)
        return max(0, when.timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    return 0


class CircuitOpen(RuntimeError):
    pass


class HTTPStatusError(ValueError):
    def __init__(self, status, retry_after=None):
        self.retry_after = retry_after
        self.status = status
        super().__init__(f"HTTP status {status}")


@dataclass
class _State:
    failures: int = 0
    retry_at: float = 0
    probing: bool = False


def read_fixture(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(jina.MAX_RESPONSE_BYTES + 1)
    if len(raw) > jina.MAX_RESPONSE_BYTES:
        raise ValueError("Fixture exceeds 2.5 MiB")
    return jina._decode_html(raw, None)


def _request(url, timeout):
    deadline = time.monotonic() + timeout
    pool, response, _ = jina._request_pinned(url, timeout, headers=jina.DIRECT_HEADERS)
    try:
        status = response.status
        if status in jina._REDIRECT_STATUSES:
            location = response.headers.get("Location")
            if not location:
                raise ValueError("Redirect without Location")
            return None, jina._next_hop(url, location)
        if not 200 <= status < 300:
            raise HTTPStatusError(status, response.headers.get("Retry-After"))
        raw, mime = jina._read_bounded(response, deadline, {"text/html", "application/xhtml+xml"})
        headers = Message()
        headers["content-type"] = mime
        return jina._decode_html(raw, headers.get_content_charset()), url
    finally:
        response.close()
        pool.close()


class Fetcher:
    """Failures count exhausted transient reads per host, not individual attempts."""

    def __init__(self, timeout=15.0, retries=2, backoff=0.25, threshold=3, cooldown=30.0,
                 *, clock=time.monotonic, sleep=time.sleep):
        if not all(math.isfinite(v) for v in (timeout, backoff, cooldown)) or not (
                0 < timeout <= 300 and 0 <= backoff <= MAX_RETRY_DELAY and 0 < cooldown <= 86400
                and isinstance(retries, int) and 0 <= retries <= 8
                and isinstance(threshold, int) and threshold >= 1):
            raise ValueError("Invalid timeout, retry or circuit breaker settings")
        self.timeout, self.retries, self.backoff = timeout, retries, backoff
        self.threshold, self.cooldown = threshold, cooldown
        self.clock, self.sleep = clock, sleep
        self._states = {}
        self._lock = Lock()

    def _begin(self, host):
        with self._lock:
            state = self._states.setdefault(host, _State())
            if state.probing or state.retry_at > self.clock():
                raise CircuitOpen(f"Circuit open for {host}")
            state.probing = bool(state.retry_at)
            return state, state.probing

    def _finish(self, host, state, probe, failed):
        with self._lock:
            # Ignore completions from before another request tripped the circuit.
            if self._states.get(host) is not state or (state.retry_at and not probe):
                return
            if not failed:
                del self._states[host]
                return
            state.failures += 1
            state.probing = False
            if state.failures >= self.threshold:
                state.retry_at = self.clock() + self.cooldown

    def _hop(self, url, host):
        state, probe = self._begin(host)
        failed = False
        try:
            for index in range(1 if probe else self.retries + 1):
                try:
                    return _request(url, self.timeout)
                except (HTTPStatusError, TimeoutError, TransportTimeout, ProtocolError,
                        ConnectionError) as exc:
                    requested = 0
                    if isinstance(exc, HTTPStatusError):
                        if exc.status != 429 and not 500 <= exc.status <= 599:
                            raise
                        requested = _retry_after(exc.retry_after)
                    if probe or index == self.retries or requested > MAX_RETRY_DELAY:
                        failed = True
                        raise
                    delay = min(MAX_RETRY_DELAY, self.backoff * 2**index)
                    self.sleep(max(requested, delay))
        finally:
            self._finish(host, state, probe, failed)

    def fetch(self, url):
        current = canonical_url(url)
        for _ in range(6):
            parts = urlsplit(current)
            if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None:
                raise ValueError("Provide an HTTP(S) URL without user information")
            html, current = self._hop(current, parts.hostname.rstrip("."))
            if html is not None:
                return html, current
        raise ValueError("Too many redirects")
