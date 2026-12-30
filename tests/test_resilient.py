import io
import unittest
from unittest.mock import Mock, call, patch

from x_reader.fetchers import jina
from x_reader.fetchers.resilient import CircuitOpen, Fetcher, HTTPStatusError

URL = "https://journal.example.net/story"
OTHER = "https://other.example.net/post"


def response(status, data=b"<p>ok</p>", **headers):
    stream = io.BytesIO(data)
    stream.headers = {"Content-Type": "text/html", **headers}
    stream.status = status
    return Mock(), stream, "192.0.2.1"


class FetchTest(unittest.TestCase):
    def setUp(self):
        self.now = 50
        self.sleep = Mock()
        patcher = patch.object(jina, "_request_pinned")
        self.request = patcher.start()
        self.addCleanup(patcher.stop)
        self.client = Fetcher(sleep=self.sleep, clock=lambda: self.now, threshold=2, cooldown=5,
                              retries=2, timeout=3)

    def test_429_and_503_back_off(self):
        self.request.side_effect = [response(429), response(503), response(200)]
        self.assertEqual(self.client.fetch(URL), ("<p>ok</p>", URL))
        self.assertEqual(self.sleep.call_args_list, [call(0.25), call(0.5)])
        self.request.assert_called_with(URL, 3, headers=jina.DIRECT_HEADERS)

    def test_retry_after_seconds_and_http_date(self):
        self.request.side_effect = [
            response(429, **{"Retry-After": " 4 "}),
            response(503, **{"Retry-After": "Thu, 01 Jan 1970 00:01:45 GMT"}),
            response(200),
        ]
        with patch("time.time", return_value=100):
            self.client.fetch(URL)
        self.assertEqual(self.sleep.call_args_list, [call(4), call(5)])

    def test_long_retry_after_stops_instead_of_retrying_early(self):
        for delay in ("31", "9" * 5000):
            with self.subTest(delay=delay[:3]):
                self.request.side_effect = [response(429, **{"Retry-After": delay}), response(200)]
                with self.assertRaises(HTTPStatusError) as raised:
                    self.client.fetch(URL)
                self.assertEqual(raised.exception.status, 429)
                self.sleep.assert_not_called()
        self.assertEqual(self.request.call_count, 2)
        with self.assertRaises(CircuitOpen):
            self.client.fetch(URL)

    def test_bad_or_expired_retry_after_keeps_backoff(self):
        self.request.side_effect = [
            response(429, **{"Retry-After": "invalid"}),
            response(503, **{"Retry-After": "Thu, 01 Jan 1970 00:00:00 GMT"}),
            response(200),
        ]
        self.client.fetch(URL)
        self.assertEqual(self.sleep.call_args_list, [call(0.25), call(0.5)])

    def test_transient_timeout(self):
        self.request.side_effect = [TimeoutError(), response(200)]
        self.assertIn("ok", self.client.fetch(URL)[0])
        self.sleep.assert_called_once_with(0.25)

    def test_exhaustion_closes_every_attempt(self):
        attempts = [response(500) for _ in range(3)]
        self.request.side_effect = attempts
        with self.assertRaises(HTTPStatusError) as info:
            self.client.fetch(URL)
        self.assertEqual(info.exception.status, 500)
        for pool, stream, _ in attempts:
            self.assertTrue(stream.closed)
            pool.close.assert_called_once()

    def test_404_not_retried(self):
        self.request.return_value = response(404)
        with self.assertRaises(HTTPStatusError):
            self.client.fetch(URL)
        self.sleep.assert_not_called()
        self.assertEqual(self.request.call_count, 1)

    def test_limit_redirections(self):
        self.request.side_effect = [response(302, Location=URL) for _ in range(6)]
        with self.assertRaisesRegex(ValueError, "redirects"):
            self.client.fetch(URL)

    def test_relative_redirect(self):
        self.request.side_effect = [response(301, Location="../read"), response(200)]
        self.assertEqual(self.client.fetch(URL)[1], "https://journal.example.net/read")

    def test_unsupported_type(self):
        self.request.return_value = response(200, **{"Content-Type": "image/png"})
        with self.assertRaisesRegex(ValueError, "Content-Type"):
            self.client.fetch(URL)

    def test_reject_declared_oversize(self):
        self.request.return_value = response(200, **{"Content-Length": str(1 + jina.MAX_RESPONSE_BYTES)})
        with self.assertRaisesRegex(ValueError, "2.5 MiB"):
            self.client.fetch(URL)

    def test_http_charset(self):
        self.request.return_value = response(200, b"caf\xe9", **{"Content-Type": "text/html; charset=latin1"})
        self.assertEqual(self.client.fetch(URL)[0], "café")

    def test_unsafe_source(self):
        for url in ("file:///tmp/a", "https://u@example.com/", "data:,abc", "https:///missing"):
            with self.assertRaises(ValueError):
                self.client.fetch(url)
        self.request.assert_not_called()

    def test_unsafe_hop_no_retry(self):
        self.request.side_effect = [response(302, Location=OTHER), jina.BlockedDestination("blocked")]
        with self.assertRaises(jina.BlockedDestination):
            self.client.fetch(URL)
        self.assertEqual(self.request.call_count, 2)
        self.sleep.assert_not_called()

    def trip(self):
        self.request.side_effect = [response(503) for _ in range(6)]
        for _ in range(2):
            with self.assertRaises(HTTPStatusError):
                self.client.fetch(URL)
        self.assertEqual(self.request.call_count, 6)

    def test_circuit_host_scope(self):
        self.trip()
        with self.assertRaises(CircuitOpen):
            self.client.fetch("https://JOURNAL.example.net/other")
        self.request.side_effect = [response(200)]
        self.assertEqual(self.client.fetch(OTHER)[1], OTHER)

    def test_redirect_into_open_host(self):
        self.trip()
        self.request.side_effect = [response(302, Location=URL)]
        with self.assertRaises(CircuitOpen):
            self.client.fetch(OTHER)
        self.assertEqual(self.request.call_count, 7)

    def test_recovery(self):
        self.trip()
        self.now += 5
        self.request.side_effect = [response(200), response(200)]
        self.client.fetch(URL)
        self.assertEqual(self.client.fetch(URL)[1], URL)

    def test_failed_probe_reopens_without_retry(self):
        self.trip()
        self.now += 6
        self.request.side_effect = [response(502)]
        with self.assertRaises(HTTPStatusError):
            self.client.fetch(URL)
        with self.assertRaises(CircuitOpen):
            self.client.fetch(URL)

    def test_single_half_open_probe(self):
        self.trip()
        self.now += 5
        def probe(*args, **kwargs):
            with self.assertRaises(CircuitOpen):
                self.client.fetch(URL)
            return response(200)
        self.request.side_effect = probe
        self.client.fetch(URL)

    def test_invalid_policy(self):
        for option in ({"timeout": 0}, {"retries": -1}, {"cooldown": float("inf")}, {"threshold": 0}):
            with self.assertRaises(ValueError):
                Fetcher(**option)
