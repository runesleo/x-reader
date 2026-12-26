import hashlib
import tempfile
import unittest
import wave
from pathlib import Path
from x_reader.voice_audit import load_voice, audit


class TestLocalVoiceAudit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / 'solo.wav'
        self.source = self.root / 'source.srt'
        self.sub = self.root / 'candidate.srt'
        self.cues = ['1\n00:00:00,000 --> 00:00:01,000\nOne.',
                     '2\n00:00:02,000 --> 00:00:03,000\nTwo.',
                     '3\n00:00:03,000 --> 00:00:04,000\nThree.']
        self.source.write_text('\n\n'.join(self.cues), encoding='utf8')
        self.sub.write_bytes(self.source.read_bytes())
        self.write_voice([1, 0, 1, 1])

    def write_voice(self, seconds):
        with wave.open(str(self.path), 'wb') as w:
            w.setparams((1, 2, 8000, 0, 'NONE', ''))
            for active in seconds:
                w.writeframes((b'\x00\x10\x00\xf0' if active else b'\0'*4)*4000)
        self.sha = hashlib.sha256(self.path.read_bytes()).hexdigest()

    def run_check(self, reference=True):
        voice = load_voice(self.path, self.sha, 4)
        out = audit('abcdefghijk', self.sub, voice, self.source if reference else None)
        return out['receipt']['components']['spoken_media'], out

    def test_silent_gap_and_punctuation(self):
        self.sub.write_text(self.source.read_text().replace('Two.', 'two!'))
        status, res = self.run_check()
        self.assertEqual((status, res['outside_s'], res['gaps']), ('PASS', 0, []))

    def test_first_middle_last_have_localized_gaps_without_reference(self):
        for i, second in enumerate([0, 2, 3]):
            self.sub.write_text('\n\n'.join(self.cues[:i]+self.cues[i+1:]))
            status, res = self.run_check(False)
            self.assertEqual(status, 'PARTIAL')
            self.assertEqual(res['gaps'][0]['start_s'], second)
            self.assertEqual(res['outside_s'], 1)
            self.assertEqual(res['text_check'], 'UNKNOWN')

    def test_filled_timing_does_not_prove_text(self):
        self.sub.write_text(self.source.read_text().replace('Two.', 'One.'))
        status, res = self.run_check()
        self.assertEqual((status, res['outside_s'], res['text_check']), ('PARTIAL', 0, 'DIFFERENT'))

    def test_invalid_track_and_duration(self):
        with self.assertRaises(ValueError):
            load_voice(self.path, '0'*64, 4)
        with self.assertRaises(ValueError):
            load_voice(self.path, self.sha, 60)
        self.write_voice([0]*4)
        with self.assertRaises(ValueError):
            self.run_check()

    def test_missing_subtitles_cannot_pass(self):
        self.sub.write_text('')
        status, res = self.run_check()
        self.assertNotEqual(status, 'PASS')
        self.assertEqual(res['outside_s'], 3)

    def test_extending_a_neighbor_only_hides_a_gap_from_timing(self):
        padded = self.cues[0].replace('01,000', '03,000')
        self.sub.write_text(padded + '\n\n' + self.cues[2])
        status, res = self.run_check()
        self.assertEqual((status, res['outside_s'], res['text_check']), ('PARTIAL', 0, 'DIFFERENT'))

    def test_small_jitter_is_reported_but_not_a_missing_sentence(self):
        self.sub.write_text(self.source.read_text().replace('00:00:02,000', '00:00:02,050'))
        status, res = self.run_check()
        self.assertEqual((status, res['outside_s'], res['gaps']), ('PASS', .05, []))

    def test_wrong_track_format_and_empty_reference(self):
        self.source.write_text('')
        with self.assertRaises(ValueError):
            self.run_check()
        with wave.open(str(self.path), 'wb') as w:
            w.setparams((2, 2, 8000, 0, 'NONE', ''))
            w.writeframes(b'\0'*128000)
        self.sha = hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.assertRaises(ValueError):
            self.run_check(False)

    def test_unverified_timing_never_upgraded(self):
        self.sub.write_text(self.source.read_text().replace('00:00:04,000', '00:00:40,000'))
        status, res = self.run_check()
        self.assertEqual((status, res['timing_only']), ('PARTIAL', 'PARTIAL'))

    def test_timing_pass_without_reference_leaves_omission_unknown(self):
        status, res = self.run_check(False)
        self.assertEqual((status, res['omission_check']), ('PASS', 'UNKNOWN'))
        self.assertEqual(self.run_check()[1]['omission_check'], 'NO_DISCREPANCY')
        self.sub.write_text(self.cues[0])
        self.assertEqual(self.run_check(False)[1]['omission_check'], 'REVIEW')

    def test_reference_uses_cue_text_not_deduplicated_display_text(self):
        repeated = self.source.read_text().replace('Three.', 'Two.')
        self.source.write_text(repeated)
        self.sub.write_text(repeated)
        self.assertEqual(self.run_check()[1]['text_check'], 'MATCH')
        self.sub.write_text(self.cues[0] + '\n\n' + self.cues[1].replace('03,000', '04,000'))
        self.assertEqual(self.run_check()[1]['omission_check'], 'REVIEW')

    def test_out_of_range_or_invalid_text_cannot_restore_a_missing_sentence(self):
        padded = self.cues[0].replace('01,000', '03,000')
        for start, end in ((5, 6), (2, 1)):
            stray = f'2\n00:00:0{start},000 --> 00:00:0{end},000\nTwo.'
            self.sub.write_text('\n\n'.join([padded, stray, self.cues[2]]))
            self.assertEqual(self.run_check()[1]['omission_check'], 'REVIEW')

    def test_malformed_reference_is_rejected(self):
        self.source.write_text(self.source.read_text().replace('02,000', '09,000'))
        with self.assertRaises(ValueError):
            self.run_check()
