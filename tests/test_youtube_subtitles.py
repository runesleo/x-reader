"""Subtitle timing and transcript extraction."""

from x_reader.fetchers.youtube import _parse_srt


def test_webvtt_short_timestamps(tmp_path):
    path = tmp_path / "subtitles.vtt"
    path.write_text(
        "\ufeffWEBVTT - captions\nKind: captions\nLanguage: en\n\n"
        "00:01.000 --> 00:02.500 align:start\nhello\n\n"
        "59:59.500 --> 01:00:01.000\nworld\n",
        encoding="utf-8",
    )
    assert _parse_srt(str(path)) == ("hello world", [(1.0, 2.5), (3599.5, 3601.0)])


def test_srt_long_timestamps(tmp_path):
    path = tmp_path / "subtitles.srt"
    path.write_text("1\n00:01:02,000 --> 00:01:03,250\nhello\n", encoding="utf-8")
    assert _parse_srt(str(path)) == ("hello", [(62.0, 63.25)])
