"""Coverage must represent usable caption cues, including rolling captions."""
import tempfile
import unittest
from pathlib import Path

from x_reader.evidence import build_receipt
from x_reader.fetchers.youtube import _parse_srt, cue_coverage
from x_reader.schema import from_youtube


class SubtitleCoverageTest(unittest.TestCase):
    def parse(self, data, ext="vtt"):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ("captions." + ext)
            path.write_text(data, encoding="utf-8")
            return _parse_srt(str(path))

    def receipt(self, text, cues):
        video = dict(title="Example", description=text, page_state="ok",
                     url="https://www.youtube.com/watch?v=abcdefghijk",
                     has_transcript=bool(text), transcript_source="subtitles",
                     duration=60, video_id="abcdefghijk", transcript_video_id="abcdefghijk",
                     **cue_coverage(cues))
        return build_receipt(from_youtube(video).to_dict())

    def test_filtered_or_empty_cues_cannot_prove_speech(self):
        for payload in ("", "[Music]", "[Applause]", "<c>[Music]</c>", "<i></i>",
                        "<v Leo><c.green><b>[Music]</b></c></v>", "<i>&nbsp;</i>",
                        "<00:01.200><c> </c>", "<c>[Music]</c> <c>[Applause]</c>"):
            with self.subTest(payload=payload):
                text, cues = self.parse("WEBVTT\n\n00:00.000 --> 00:01.000\nHi\n\n"
                                        "00:01.000 --> 01:00.000\n" + payload + "\n")
                self.assertEqual(text, "Hi")
                self.assertEqual(self.receipt(text, cues)["components"]["spoken_media"], "PARTIAL")
                self.assertEqual(cues, [(0, 1)])

    def test_styled_speech_after_filtered_line_keeps_its_cue(self):
        for payload in ("<i>More speech</i>", "2 < 3 and 4 > 1", "&lt;i&gt;",
                        "<c>[Music]</c> Hello <c>[Applause]</c>",
                        "<i>[Music] Hello [Applause]</i>"):
            with self.subTest(payload=payload):
                text, cues = self.parse("WEBVTT\n\n00:00.000 --> 01:00.000\n"
                                        "<c>[Music]</c>\n" + payload + "\n")
                self.assertEqual(text, payload)
                self.assertEqual(cues, [(0, 60)])
                self.assertEqual(self.receipt(text, cues)["components"]["spoken_media"], "PASS")

    def test_invalid_fields_do_not_prove_speech(self):
        for end in ("00:60.000", "00:60:00.000", "60:00.000", "00:00.000"):
            with self.subTest(end=end):
                _, cues = self.parse(f"WEBVTT\n\n00:00.000 --> {end}\nHi\n")
                self.assertEqual(cues, [])

    def test_rolling_captions_keep_time_but_do_not_repeat_text(self):
        text, cues = self.parse("WEBVTT\n\n00:00.000 --> 00:32.000 align:start\nHi\n\n"
                                "00:30.000 --> 01:00.000\nHi\n")
        self.assertEqual(text, "Hi")
        self.assertEqual(cue_coverage(cues)["transcript_covered_seconds"], 60)
        receipt = self.receipt(text, cues)
        self.assertEqual(receipt["components"]["spoken_media"], "PASS")
        self.assertEqual(receipt["status"], "PARTIAL")

    def test_srt_multiline_and_pause(self):
        text, cues = self.parse("1\n00:00:00,000 --> 00:00:01,250\nHi\nthere\n\n"
                                "2\n00:00:02,000 --> 00:00:05,000\n[Music]\n\n"
                                "3\n00:00:06,000 --> 00:00:07,000\nthere\n", "srt")
        self.assertEqual(text, "Hi there there")
        self.assertEqual(cues, [(0, 1.25), (6, 7)])
