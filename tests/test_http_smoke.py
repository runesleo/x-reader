import http.client
import json
import re
import subprocess
import threading
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from importlib.resources import files

from x_reader.web_app import EvidenceRequestHandler, ThreadingHTTPServer


FIXTURE = {
    "source_type": "twitter",
    "source_name": "@dontbesilent",
    "title": "fixture post",
    "content": "fixture post text",
    "url": "https://x.com/dontbesilent/status/2103875422522077377",
    "media_type": "text",
    "fetched_at": "2026-09-28T00:00:00Z",
    "extra": {
        "fetch_method": "oembed", "post_id_verified": True,
        "media_status": "present",
        "media_probe_method": "fxtwitter",
    },
}


class HttpFixtureSmokeTest(unittest.TestCase):
    def test_bilingual_product_and_app_routes(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), EvidenceRequestHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            origin = "https://xreader.leolabs.me"
            for path, canonical_path, marker in (
                ("/", "/en", "Turn a URL into source content your AI agent can actually use."),
                ("/en", "/en", "Universal content reader for AI agents"),
                ("/zh", "/zh", "把一个链接，真正读成 AI 能用的内容。"),
                ("/app", "/app", "Paste a source. Check what was actually read."),
            ):
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                conn.request("GET", path)
                response = conn.getresponse()
                body = response.read().decode("utf-8")
                self.assertEqual(response.status, 200, path)
                self.assertIn("text/html", response.getheader("Content-Type") or "")
                self.assertIn(marker, body, path)
                self.assertEqual(
                    re.findall(r'<link rel="canonical" href="([^"]+)"', body),
                    [origin + canonical_path],
                    path,
                )
                if path != "/app":
                    self.assertIn('href="/app"', body, path)
                conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_crawler_files_list_only_live_canonical_pages(self):
        origin = "https://xreader.leolabs.me"
        server = ThreadingHTTPServer(("127.0.0.1", 0), EvidenceRequestHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        try:
            conn.request("GET", "/robots.txt")
            robots = conn.getresponse()
            self.assertEqual(robots.status, 200)
            self.assertEqual(robots.getheader("Content-Type"), "text/plain; charset=utf-8")
            self.assertEqual(robots.read().decode("utf-8").splitlines(), [
                "User-agent: *", "Disallow:", "", f"Sitemap: {origin}/sitemap.xml",
            ])

            conn.request("GET", "/sitemap.xml")
            sitemap = conn.getresponse()
            self.assertEqual(sitemap.status, 200)
            self.assertEqual(sitemap.getheader("Content-Type"), "application/xml; charset=utf-8")
            xml = ElementTree.fromstring(sitemap.read())
            namespace = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            self.assertEqual(xml.tag, f"{{{namespace['s']}}}urlset")
            self.assertEqual(
                [loc.text for loc in xml.findall("s:url/s:loc", namespace)],
                [f"{origin}/en", f"{origin}/zh", f"{origin}/app"],
            )
        finally:
            conn.close()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_root_accepts_tracking_query_string(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), EvidenceRequestHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection(
                "127.0.0.1",
                server.server_port,
                timeout=3,
            )
            conn.request("GET", "/?utm_source=chatgpt.com")
            response = conn.getresponse()
            body = response.read().decode("utf-8")
            self.assertEqual(response.status, 200)
            self.assertIn("text/html", response.getheader("Content-Type") or "")
            self.assertIn("<title>x-reader · Universal content reader for AI agents</title>", body)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_public_images_are_served(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), EvidenceRequestHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        try:
            for name, content_type, signature in (
                ("favicon.ico", "image/x-icon", b"\x00\x00\x01\x00"),
                ("og.png", "image/png", b"\x89PNG\r\n\x1a\n"),
            ):
                with self.subTest(name=name):
                    conn.request("GET", "/" + name)
                    response = conn.getresponse()
                    body = response.read()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.getheader("Content-Type"), content_type)
                    self.assertTrue(body.startswith(signature))
                    self.assertEqual(body, files("x_reader.web").joinpath(name).read_bytes())
        finally:
            conn.close()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_http_post_projects_fixture_into_partial_receipt(self):
        def fake_run_cli(_url):
            return subprocess.CompletedProcess([], 0, json.dumps(FIXTURE), "")

        with patch("x_reader.web_app.validate_public_url", side_effect=lambda u: u), patch(
            "x_reader.web_app.run_cli", side_effect=fake_run_cli
        ):
            server = ThreadingHTTPServer(("127.0.0.1", 0), EvidenceRequestHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection(
                    "127.0.0.1",
                    server.server_port,
                    timeout=3,
                )
                body = json.dumps({"url": FIXTURE["url"]})
                conn.request(
                    "POST",
                    "/api/read",
                    body=body,
                    headers={"Content-Type": "application/json"},
                )
                response = conn.getresponse()
                payload = json.loads(response.read().decode("utf-8"))
                self.assertEqual(response.status, 200)
                self.assertTrue(payload["ok"])
                self.assertEqual(payload["receipt"]["status"], "PARTIAL")
                self.assertEqual(payload["receipt"]["components"]["post_text"], "PASS")
                self.assertEqual(
                    payload["receipt"]["components"]["attached_media"],
                    "PARTIAL",
                )
                self.assertEqual(payload["receipt"]["fetch_method"], "oembed")
                self.assertEqual(payload["source"]["content_preview"], "fixture post text")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
