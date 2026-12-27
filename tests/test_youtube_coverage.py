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

    def test_youtube_placeholder_preserves_timing_but_empty_line_ends_it(self):
        _, cues = self.parse("WEBVTT\n\n00:00.000 --> 00:02.000\n \nHi\n\n"
                             "00:02.000 --> 00:04.000\n\nDetached\n")
        self.assertEqual(cues, [(0, 2)])

    def test_speaker_markers_and_sound_only_cues(self):
        text, cues = self.parse("WEBVTT\n\n00:00.000 --> 00:03.000\n&gt;&gt; [music]\n"
                                ">> [Applause]\n\n00:03.000 --> 00:04.000\n>> 你好\n")
        self.assertEqual(text, ">> 你好")
        self.assertEqual(cues, [(3, 4)])

    def test_timed_music_tail_does_not_fill_previous_speech(self):
        _, cues = self.parse("WEBVTT\n\n00:02.039 --> 00:11.229 align:start\n \n"
                             "Hello<00:02.360><c> there</c><00:03.929><c> [music]</c>\n")
        self.assertEqual([(round(a * 1000), round(b * 1000)) for a, b in cues], [(2039, 3929)])

    def test_rolling_row_does_not_fill_music_before_speech_resumes(self):
        _, cues = self.parse("WEBVTT\n\n00:00.000 --> 00:03.000\nprevious\n"
                             "Hello<00:01.000><c>[Music]</c><00:02.000><c>again</c>\n")
        self.assertEqual(cues, [(0, 1), (2, 3)])

    def test_impossible_word_timing_cannot_prove_speech(self):
        for marker in ("00:00.500", "00:03.001", "00:77.000"):
            _, cues = self.parse("WEBVTT\n\n00:00.000 --> 00:03.000\n"
                                 f"Hello<00:01.000> again<{marker}> [Music]\n")
            self.assertEqual(cues, [])

    def test_timeline_clips_small_overhang_and_rejects_mismatches(self):
        info = cue_coverage([(0, 60.5), (61, 63)], duration=60)
        self.assertEqual(info["transcript_end_seconds"], 60)
        self.assertEqual(info["transcript_covered_seconds"], 60)
        self.assertEqual(cue_coverage([(0, 160)], duration=60), {})
        self.assertEqual(cue_coverage([(0, float("inf"))], duration=60), {})
        self.assertEqual(self.receipt("hello", [(0, 60.5)])["components"]["spoken_media"], "PARTIAL")

    def test_receipt_states_what_was_measured(self):
        receipt = self.receipt("hello", [(0, 30)])
        self.assertEqual(receipt["components"]["spoken_media"], "PASS")
        self.assertIn("Subtitle timing", receipt["evidence"])
        self.assertIn("longest gap 30.000s including edges", receipt["evidence"])
        self.assertIn("Audio and transcript accuracy were not verified", receipt["evidence"])
        self.assertEqual(receipt["status"], "PARTIAL")

    def test_inline_timeline_continues_across_line_breaks(self):
        for sep in (" ", "\n"):
            _, cues = self.parse("WEBVTT\n\n00:00.000 --> 01:00.000\n"
                                 f"Hello<00:01.000> there{sep}<00:02.000> [Music]\n")
            self.assertEqual(cues, [(0, 2)])
        _, cues = self.parse("WEBVTT\n\n00:00.000 --> 01:00.000\nHello\n<00:32.000> [Music]\n")
        self.assertEqual(cues, [(0, 32)])

    def test_reversed_inline_times_across_lines_are_invalid(self):
        _, cues = self.parse("WEBVTT\n\n00:00.000 --> 01:00.000\n"
                             "Hi<00:30.000> there\n<00:02.000> again\n")
        self.assertEqual(cues, [])

    def test_only_confirmed_rollover_is_ignored_before_timed_music(self):
        for row, expected in (("Earlier", [(0, 1), (3, 4)]), ("New", [(0, 1), (1, 4)])):
            _, cues = self.parse("WEBVTT\n\n00:00.000 --> 00:01.000\n<c>Earlier</c>\n\n"
                                 f"00:01.000 --> 00:04.000\n{row}\n[Music]<00:03.000> back\n")
            self.assertEqual(cues, expected)
