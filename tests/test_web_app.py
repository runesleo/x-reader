import json
import subprocess
import unittest

from x_reader.web_app import HostedPolicyError, detect_platform, normalize_input_url, read_public_url


class WebAppPolicyTest(unittest.TestCase):
    def test_detects_supported_platforms(self):
        self.assertEqual(detect_platform("https://x.com/a/status/1"), "twitter")
        self.assertEqual(detect_platform("https://youtu.be/abcdefghijk"), "youtube")
        self.assertEqual(detect_platform("https://example.com/a"), "generic")

    def test_mixed_case_scheme_preserves_host(self):
        self.assertEqual(normalize_input_url("HTTPS://X.com/a/status/1"), "https://x.com/a/status/1")

    def test_invalid_url_rejected_before_validation(self):
        for url in ("ftp://example.org/file", "https://example.org/\ud800", "https://[broken"):
            with self.subTest(url=url), self.assertRaises(HostedPolicyError):
                read_public_url(url, validator=lambda _: self.fail("unexpected DNS validation"))

    def test_malformed_cli_json_still_returns_a_failure_receipt(self):
        for code, reason in ((0, "invalid_cli_output"), (1, "source_fetch_failed")):
            with self.subTest(code=code):
                proc = subprocess.CompletedProcess([], code, "[" * 2000 + "]" * 2000, "")
                result = read_public_url("example.org", runner=lambda _: proc, validator=lambda url: url)
                self.assertEqual(result["receipt"]["status"], "FAIL")
                self.assertEqual(result["receipt"]["reason_code"], reason)

    def test_rejects_credential_bearing_url(self):
        with self.assertRaises(HostedPolicyError):
            normalize_input_url("https://user:pass@example.com/")

    def test_rejects_disabled_platform_before_network(self):
        called = False

        def validator(_url):
            nonlocal called
            called = True
            return _url

        with self.assertRaises(HostedPolicyError):
            read_public_url("https://t.me/example", validator=validator)
        self.assertFalse(called)

    def test_success_response_uses_canonical_receipt(self):
        payload = {
            "source_type": "twitter",
            "title": "hello",
            "content": "post text",
            "url": "https://x.com/a/status/1",
            "media_type": "text",
            "fetched_at": "2026-10-07T00:00:00Z",
            "extra": {"fetch_method": "oembed", "post_id_verified": True, "media_status": "present"},
        }

        def runner(_url):
            return subprocess.CompletedProcess([], 0, json.dumps(payload), "")

        data = read_public_url(
            "https://x.com/a/status/1",
            runner=runner,
            validator=lambda u: u,
        )
        self.assertTrue(data["ok"])
        self.assertEqual(data["receipt"]["status"], "PARTIAL")
        self.assertEqual(data["source"]["content_preview"], "post text")
        self.assertFalse(data["policy"]["saved_sessions"])
        self.assertFalse(data["policy"]["external_transcription_keys"])

    def test_failed_cli_is_valid_fail_receipt(self):
        def runner(_url):
            return subprocess.CompletedProcess(
                [],
                1,
                json.dumps(
                    {
                        "ok": False,
                        "error": "blocked",
                        "error_type": "ValueError",
                    }
                ),
                "",
            )

        data = read_public_url(
            "https://example.com",
            runner=runner,
            validator=lambda u: u,
        )
        self.assertTrue(data["ok"])
        self.assertEqual(data["receipt"]["status"], "FAIL")
        self.assertEqual(data["receipt"]["reason_code"], "source_unreadable")


if __name__ == "__main__":
    unittest.main()


class LookAlikeHostTest(unittest.TestCase):
    def test_hosts_route_as_they_are_connected_to(self):
        from x_reader.routing import detect_platform
        from x_reader.utils.url_validator import canonical_url

        for url, platform in (("https://x\u3002com/a/status/1", "twitter"), ("https://\uff58.com/a/status/1", "twitter"),
                              ("https://youtube\uff0ecom/watch?v=abcdefghijk", "youtube"),
                              ("https://t\uff61me/chan/1", "telegram")):
            self.assertEqual(detect_platform(url), platform, url)
            self.assertEqual(detect_platform(canonical_url(url)), platform, url)
        self.assertEqual(canonical_url("https://x\u3002com/a/status/1?s=1"), "https://x.com/a/status/1?s=1")
        self.assertEqual(canonical_url("http://127.0.0.1:8080/p"), "http://127.0.0.1:8080/p")
        self.assertEqual(normalize_input_url("https://youtube\uff0ecom/watch?v=abcdefghijk"),
                         "https://youtube.com/watch?v=abcdefghijk")
