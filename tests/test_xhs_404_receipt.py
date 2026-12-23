"""Xiaohongshu / rednote 404 pages must fail closed, never be reported as retrieved text."""
import json
import unittest
from unittest.mock import AsyncMock, patch

from x_reader.evidence import build_receipt
from x_reader.fetchers.xhs import _unavailable_url, _valid_note, fetch_xhs
from x_reader.cli import _read_error_payload
from x_reader.reader import UniversalReader
from x_reader.schema import from_xiaohongshu

XHS_URL = ("https://www.xiaohongshu.com/explore/6670721a000000001d01757c?xsec_source=pc_search"
           "&xsec_token=ABhGBPqJ7V5g5UQzzIFhnqO9-G6QeR58eUUIJN8OA8m8o%3D")
REDNOTE_404 = ("https://www.rednote.com/404?source=/404/sec_FxtMNAZm?redirectPath=http%3A%2F%2Fwww.rednote.com"
               "%2Fexplore%2F6670721a000000001d01757c%3Fxsec_source%3Dpc_search%26xsec_token%3DABhGBPq"
               "J7V5g5UQzzIFhnqO9-G6QeR58eUUIJN8OA8m8o%3D&error_code=300031&error_msg=Sorry%2C%20This%20Page"
               "%20Isn%27t%20Available%20Right%20Now.&uuid=sg__9102abfa-e09a-4e36-afc2-68eb5ca48911&verifyMsg=")
FOOTER = ("[Terms of Service](https://agree.rednote.com/h5/terms/ZXXY20251205003/-1)\n\n"
          "[Privacy Policy](https://agree.rednote.com/h5/terms/ZXXY20251205002/-1)\n\n"
          "Your Privacy Choices\n\n"
          "[Law Enforcement Guidelines](https://agree.rednote.com/h5/terms/ZXXY20261023001/-1)\n\n"
          "© 2026 rednote")
# Exactly what fetch_via_jina hands to the XHS fetcher for the benchmark 404 links:
# the requested URL in "url", and the unknown "Final URL:" header left in the text.
JINA_404 = {
    "title": "rednote (小红书) - global lifestyle hub",
    "content": ("Final URL: " + REDNOTE_404 + "\n\n"
                "Warning: This is a cached snapshot of the original page, consider retry with caching opt-out.\n\n"
                "Markdown Content:\n" + FOOTER),
    "url": XHS_URL,
    "source_url": XHS_URL,
    "author": "",
}
NO_SESSION = "/nonexistent/xhs-benchmark-session.json"


class Xhs404DetectionTests(unittest.TestCase):
    def test_recorded_jina_404_payload_is_rejected(self):
        self.assertFalse(_valid_note(JINA_404, JINA_404["url"]))

    def test_rednote_404_final_url_detected(self):
        self.assertTrue(_unavailable_url(REDNOTE_404))
        self.assertTrue(_unavailable_url("https://www.xiaohongshu.com/404?error_code=300031"))
        self.assertTrue(_unavailable_url("https://www.xiaohongshu.com/404/sec_abc"))
        self.assertFalse(_unavailable_url(XHS_URL))

    def test_english_unavailable_message_in_body(self):
        page = {"title": "rednote", "content": "Sorry, This Page Isn't Available Right Now.", "url": XHS_URL}
        self.assertFalse(_valid_note(page, XHS_URL))

    def test_chinese_unavailable_messages_in_body(self):
        for message in ("你访问的页面不见了", "当前内容无法展示", "该笔记已被删除", "页面不存在"):
            with self.subTest(message=message):
                page = {"title": "小红书", "content": message + "，看看其他内容吧", "url": XHS_URL}
                self.assertFalse(_valid_note(page, XHS_URL))

    def test_generic_rednote_shell_without_final_url_line(self):
        page = {"title": "rednote (小红书) - global lifestyle hub", "content": FOOTER, "url": XHS_URL}
        self.assertFalse(_valid_note(page, XHS_URL))

    def test_real_note_still_accepted(self):
        page = {"title": "周末咖啡店分享", "content": "Final URL: " + XHS_URL + "\n\n今天去了一家很棒的咖啡店，环境安静。",
                "url": XHS_URL}
        self.assertTrue(_valid_note(page, XHS_URL))
        page = {"title": "Valid note", "content": "This is the original note body.", "url": XHS_URL}
        self.assertTrue(_valid_note(page, XHS_URL))


class Xhs404FetchTests(unittest.IsolatedAsyncioTestCase):
    async def test_fetch_xhs_rejects_recorded_404(self):
        with patch("x_reader.fetchers.xhs.fetch_via_jina", return_value=dict(JINA_404)):
            with patch("x_reader.fetchers.browser.get_session_path", return_value=NO_SESSION):
                with self.assertRaises(RuntimeError):
                    await fetch_xhs(XHS_URL)

    async def test_reader_json_receipt_is_fail_not_partial(self):
        reader = UniversalReader(inbox=None)
        with patch("x_reader.fetchers.xhs.fetch_via_jina", return_value=dict(JINA_404)):
            with patch("x_reader.fetchers.browser.get_session_path", return_value=NO_SESSION):
                with patch("x_reader.utils.storage.save_to_markdown"):
                    try:
                        await reader.read(XHS_URL)
                    except Exception as exc:
                        receipt = _read_error_payload(exc, XHS_URL)["receipt"]
                    else:
                        self.fail("404 page was returned as content")
        self.assertEqual(receipt["status"], "FAIL")
        self.assertNotIn("xhs text retrieved", json.dumps(receipt, ensure_ascii=False))

    async def test_browser_rednote_404_fails_closed(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "xhs.json"
            session.write_text("{}", encoding="utf-8")
            page = {"title": "rednote (小红书) - global lifestyle hub", "content": FOOTER, "url": REDNOTE_404}
            with patch("x_reader.fetchers.xhs.fetch_via_jina", side_effect=RuntimeError("blocked")):
                with patch("x_reader.fetchers.browser.get_session_path", return_value=str(session)):
                    with patch("x_reader.fetchers.browser.fetch_via_browser", new_callable=AsyncMock,
                               return_value=page):
                        with self.assertRaisesRegex(RuntimeError, "blocked or empty"):
                            await fetch_xhs(XHS_URL)

    def test_success_receipt_unchanged_for_real_note(self):
        result = from_xiaohongshu({"title": "周末咖啡店分享", "content": "今天去了一家很棒的咖啡店。", "url": XHS_URL})
        receipt = build_receipt(result.to_dict())
        self.assertEqual(receipt["status"], "PARTIAL")


if __name__ == "__main__":
    unittest.main()
