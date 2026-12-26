"""Optional offline caption check for a known, isolated narration stem.

Use only a pre-matched voice-only WAV starting at video time zero. The hash
pins those exact bytes, not speaker identity or ownership. Never use a mix.
The existing receipt may be downgraded, never promoted. This is not ASR.
"""
import argparse
import array
import hashlib
import html
import json
import math
import re
import sys
import wave
from dataclasses import dataclass
from pathlib import Path

from .evidence import build_receipt, validate_evidence_receipt
from .fetchers.youtube import (
    _CUE_MARKUP, _CUE_TIME, _caption_words, _cue_intervals, _cue_seconds,
    _parse_srt, cue_coverage,
)
from .schema import from_youtube


@dataclass(frozen=True)
class Voice:
    sha256: str
    duration: float
    threshold: float
    centers_ms: tuple[int, ...]


def load_voice(path, expected_sha256, duration, threshold=-42):
    """Measure 10 ms RMS windows in a signed mono 16-bit PCM stem."""
    if not math.isfinite(duration) or duration <= 0 or not -80 <= threshold <= -15:
        raise ValueError("Invalid duration or activity threshold")
    centers = []
    power = (32768 * 10 ** (threshold / 20)) ** 2
    with Path(path).open('rb') as f:
        digest = hashlib.sha256()
        for chunk in iter(lambda: f.read(1 << 20), b''):
            digest.update(chunk)
        if digest.hexdigest() != expected_sha256:
            raise ValueError("Narration fingerprint mismatch")
        f.seek(0)
        with wave.open(f, 'rb') as w:
            rate, frames = w.getframerate(), w.getnframes()
            if (w.getnchannels(), w.getsampwidth(), w.getcomptype()) != (1, 2, 'NONE'):
                raise ValueError("Expected a mono 16-bit PCM narration WAV")
            if rate < 8000 or rate > 192000 or rate % 100 or abs(frames / rate - duration) > 0.25:
                raise ValueError("Check stem length and sampling rate")
            step = rate // 100
            for start in range(0, frames, rate):
                samples = array.array('h', w.readframes(rate))
                if len(samples) != min(rate, frames - start):
                    raise ValueError("Truncated narration")
                if sys.byteorder != 'little':
                    samples.byteswap()
                for pos in range(0, len(samples) - step + 1, step):
                    if sum(v*v for v in samples[pos:pos+step]) >= power * step:
                        centers.append((start + pos) // step * 10 + 5)
    if not centers:
        raise ValueError("No measurable narration, cannot verify coverage")
    return Voice(expected_sha256, duration, threshold, tuple(centers))


def _words(text):
    visible = html.unescape(_CUE_MARKUP.sub('', text))
    return ''.join(ch for ch in visible.casefold() if ch.isalnum())


def _timed_words(path, duration):
    """Match only timed, in-video cue text, preserving adjacent repetitions.

    Display transcripts suppress repeated lines and may include orphan text.
    Do not let a damaged cue or a trailing off-screen sentence prove a match.
    """
    data = Path(path).read_text(encoding='utf-8-sig')
    webvtt = bool(re.match(r'^WEBVTT(?:\s|$)', data))
    words = []
    for block in re.split(r'\n{2,}', data.strip()):
        lines = block.splitlines()
        if webvtt and lines and re.match(r'^(?:WEBVTT|NOTE|STYLE|REGION)(?:\s|$)', lines[0]):
            continue
        index = 0 if lines and '-->' in lines[0] else 1
        if index >= len(lines) or '-->' not in lines[index]:
            return None
        left, right = lines[index].split('-->', 1)
        first = _CUE_TIME.fullmatch(left.strip())
        last = _CUE_TIME.fullmatch(right.split()[0]) if right.strip() else None
        if not first or not last:
            return None
        start, end = _cue_seconds(first.groups()), _cue_seconds(last.groups())
        payload = [line.strip() for line in lines[index+1:] if line.strip()]
        if not 0 <= start < end <= duration or any('-->' in line for line in payload):
            return None
        if not any(_caption_words(line) for line in payload):
            continue
        if not _cue_intervals(payload, start, end, webvtt, None):
            return None
        words.extend(_words(line) for line in payload if _caption_words(line))
    return ''.join(words)


def _uncovered(voice, cues):
    """Count exact uncovered frames and group sustained gaps for review."""
    spans = sorted((round(a * 1000), round(b * 1000)) for a, b in cues)
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    spans = merged
    i = total = 0
    groups = []
    for t in voice.centers_ms:
        if t >= voice.duration * 1000:
            raise ValueError("Narration extends beyond video")
        while i < len(spans) and spans[i][1] <= t:
            i += 1
        if i < len(spans) and spans[i][0] <= t:
            continue
        total += 1
        # Ignore 60 ms caption-edge jitter only for the decision.
        edge = ((i > 0 and t - spans[i-1][1] < 60) or
                (i < len(spans) and spans[i][0] - t <= 60))
        if not groups or t - groups[-1][1] > 300 or i != groups[-1][3]:
            groups.append([t, t, 1, i, int(not edge)])
        else:
            groups[-1][1] = t
            groups[-1][2] += 1
            groups[-1][4] += int(not edge)
    gaps = [dict(start_s=(a-5)/1000, end_s=(b+5)/1000, active_s=n/100)
            for a, b, n, _, core in groups if core >= 12]
    return total / 100, gaps


def audit(video_id, captions, voice, reference=None):
    """Caller supplies matched local assets. A reference must be same-language."""
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
        raise ValueError("Invalid YouTube video ID")
    text, cues = _parse_srt(str(captions))
    coverage = cue_coverage(cues, duration=voice.duration)
    outside, gaps = _uncovered(voice, cues)
    text_check = 'UNKNOWN'
    if reference is not None:
        expected = _timed_words(reference, voice.duration)
        if not expected:
            raise ValueError("Invalid reference subtitles")
        actual = _timed_words(captions, voice.duration)
        text_check = 'MATCH' if actual == expected else 'DIFFERENT'
    url = 'https://www.youtube.com/watch?v=' + video_id
    video = dict(url=url, video_id=video_id, transcript_video_id=video_id,
                 description=text, duration=voice.duration, has_transcript=bool(text),
                 transcript_source='subtitles', page_state='unidentified', **coverage)
    receipt = build_receipt(from_youtube(video).to_dict(), url)
    before = receipt['components']['spoken_media']
    omission_check = 'UNKNOWN'
    if gaps or text_check == 'DIFFERENT':
        omission_check = 'REVIEW'
        if before == 'PASS':
            receipt['components']['spoken_media'] = 'PARTIAL'
            receipt['reason_code'] = 'transcript_coverage_unproven'
        receipt['evidence'] = (
            f"Local narration check found {len(gaps)} sustained uncovered intervals. "
            f"Normalized reference text: {text_check}. Review required. "
            "No speech recognition, page or visual verification."
        )
    else:
        if before == 'PASS' and text_check == 'MATCH' and not outside:
            omission_check = 'NO_DISCREPANCY'
        receipt['evidence'] += (
            f" Local narration check found no sustained gap. Reference text: {text_check}. "
            "This does not establish word accuracy."
        )
    errors = validate_evidence_receipt(receipt)
    if errors:
        raise ValueError(str(errors))
    return dict(video_id=video_id, voice_sha256=voice.sha256, threshold_dbfs=voice.threshold,
                active_s=len(voice.centers_ms)/100, outside_s=outside, gaps=gaps,
                text_check=text_check, timing_only=before, omission_check=omission_check,
                receipt=receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video-id', required=True)
    parser.add_argument('--duration', type=float, required=True)
    parser.add_argument('--voice', required=True)
    parser.add_argument('--voice-sha256', required=True)
    parser.add_argument('--captions', required=True)
    parser.add_argument('--reference')
    args = parser.parse_args()
    try:
        voice = load_voice(args.voice, args.voice_sha256, args.duration)
        result = audit(args.video_id, args.captions, voice, args.reference)
    except (ValueError, OSError, EOFError, wave.Error) as error:
        print(json.dumps(dict(status='UNKNOWN', error=str(error))))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return {'NO_DISCREPANCY': 0, 'REVIEW': 1, 'UNKNOWN': 2}[result['omission_check']]


if __name__ == '__main__':
    sys.exit(main())
