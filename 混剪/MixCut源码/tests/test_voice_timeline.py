import hashlib
import json
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from pathlib import Path

BRAND = Path(__file__).resolve().parents[1] / 'src/MixCut/Resources/Brand'
sys.path.insert(0, str(BRAND))
import voice_timeline as vt


class FakeSpeech:
    def __init__(self, directory, silence=.05):
        self.directory, self.silence, self.calls = directory, silence, []

    def record(self, voice, text, *, seed=42, fresh=False):
        self.calls.append((voice, text))
        path = self.directory / ('raw%d.wav' % len(self.calls))
        vt.write(path, b'\0\0' * round(self.silence * vt.RATE) +
                 b'\xff\x3f' * vt.RATE + b'\0\0' * round(self.silence * vt.RATE))
        return path


class VoiceTimelineTests(unittest.TestCase):
    def test_brand_protection_is_local_and_conservative(self):
        text='欢迎来到香港万物荟保健食品工厂了解详情。'
        tokens=list('香港万物汇保健食品工厂')
        times=[.1,.2,.3,.4,.5,.8,.9,1.,1.1,1.2,1.3]
        result={'tokens':tokens,'timestamps':times}
        # Loud voice surrounds 150 ms of quiet within 荟/保.
        data=b'\xff\x3f'*round(.6*vt.RATE)+b'\0\0'*round(.15*vt.RATE)+b'\xff\x3f'*round(.8*vt.RATE)
        out=vt.protect_brand(data,text,result)
        self.assertAlmostEqual((len(data)-len(out))/(2*vt.RATE),.1)
        self.assertEqual(vt.protect_brand(data,'没有品牌的普通句。',result),data)
        self.assertEqual(vt.protect_brand(data,text,None),data)
        self.assertEqual(vt.protect_brand(data,text,{'tokens':['香港'], 'timestamps':[0]}),data)
        self.assertEqual(vt.protect_brand(data,text,{'tokens':tokens, 'timestamps':[99]*len(tokens)}),data)
        self.assertEqual(vt.protect_brand(data,text,{'tokens':tokens*2,'timestamps':times+[x+2 for x in times]}),data)
        # Low-RMS aspirated consonants with peaks above the threshold survive.
        breath=(b'\x00\x00'*119+b'\xe8\x03')*30
        aspirated=b'\xff\x3f'*round(.6*vt.RATE)+breath+b'\xff\x3f'*round(.8*vt.RATE)
        self.assertEqual(vt.protect_brand(aspirated,text,result),aspirated)

    def test_overlapping_cut_intervals_are_merged(self):
        self.assertEqual(vt.merge_intervals([(30, 50), (10, 40), (80, 100)]), [(10, 50), (80, 100)])

    def test_empty_recognizer_output_falls_back(self):
        with patch.object(vt.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=b'')):
            self.assertIsNone(vt.sense_timestamps('ignored.wav'))

    def test_real_07_recording(self):
        path = Path('F:/codex/矩阵制片/内容生产数据/voice-cache/35d481786a745c31aceb507e8af2e545a6f96f7b61143618b9828e197f520d33.wav')
        if not path.is_file() or not vt.PYTHON.is_file() or not (vt.MODEL / 'model.int8.onnx').is_file():
            self.skipTest('local 07 cache or local model is unavailable')
        data = vt.pcm(path)
        result = vt.sense_timestamps(path)
        self.assertIsNotNone(result)
        text = '香港万物荟保健食品工厂可以协助办理，别把问题留到出货前。'
        protected = vt.protect_brand(data, text, result)
        removed = (len(data) - len(protected)) / (2 * vt.RATE)
        self.assertGreater(removed, .07)
        self.assertLess(removed, .10)
        self.assertEqual(vt.protect_brand(data, text, None), data)

    @patch.object(vt, "check_audio", return_value=[])
    def test_reviewed_brand_is_still_checked(self, _qc):
        with tempfile.TemporaryDirectory() as folder:
            d=Path(folder); fake=FakeSpeech(d); text='香港万物荟保健食品工厂欢迎您。'
            wav=fake.record('真真',text); registry=d/'reviewed.json'
            registry.write_text(json.dumps([{'voice':'真真','text':text,'file':str(wav),'sha256':hashlib.sha256(wav.read_bytes()).hexdigest()}],ensure_ascii=False),encoding='utf8')
            with patch.object(vt,'sense_timestamps',return_value={}) as recognize:
                vt.record_sentences(fake,'真真',[text],d,reviewed_registry=registry)
                recognize.assert_called_once()

    def test_quotes_and_approved_text(self):
        for text, expected in [
            ('『能定吗？』先问，按地区核对。', ['『能定吗？』', '先问，按地区核对。']),
            ('他说：“能定吗？”', ['他说：“能定吗？”']),
            ('他说：“能定吗？”先问。', ['他说：“能定吗？”', '先问。']),
        ]:
            self.assertEqual(vt.sentence_texts([text]), expected)
            self.assertEqual(''.join(vt.sentence_texts([text])), text)

    @patch.object(vt, "sense_timestamps", return_value=None)
    @patch.object(vt, "check_audio", return_value=[])
    def test_brand_sentence_gap_and_weak_punctuation(self, _qc, _sense):
        with tempfile.TemporaryDirectory() as folder:
            d = Path(folder); fake = FakeSpeech(d)
            lines = ['香港万物荟保健', '食品工厂，怎么问才能知道这张表能不能定？先问，按地区核对。']
            cues = vt.record_sentences(fake, '杨平', lines, d)
            self.assertEqual([x[1] for x in fake.calls], ['香港万物荟保健食品工厂，怎么问才能知道这张表能不能定？', '先问，按地区核对。'])
            self.assertAlmostEqual(cues[0][3], 1.38)
            self.assertEqual(cues[0][3], cues[1][2])
            self.assertEqual(''.join(x[0] for x in cues), ''.join(lines))
            fake = FakeSpeech(d, .25)
            self.assertAlmostEqual(vt.record_sentences(fake, '真真', ['甲？乙。'], d)[0][3], 1.5)

    @patch.object(vt, "sense_timestamps", return_value=None)
    @patch.object(vt, "check_audio", return_value=[])
    def test_reviewed_recording_is_exact_and_pinned(self, _qc, _sense):
        with tempfile.TemporaryDirectory() as folder:
            d = Path(folder); fake = FakeSpeech(d); wav = fake.record('真真', '测试。')
            registry = d/'reviewed.json'
            entry = {'voice':'真真', 'text':'测试。', 'file':str(wav), 'sha256':hashlib.sha256(wav.read_bytes()).hexdigest()}
            registry.write_text(json.dumps([entry], ensure_ascii=False), encoding='utf8')
            fake.calls.clear()
            vt.record_sentences(fake, '真真', ['测试。'], d, reviewed_registry=registry)
            self.assertFalse(fake.calls)
            entry['file'] = wav.name
            registry.write_text(json.dumps([entry], ensure_ascii=False), encoding='utf8')
            self.assertEqual(vt.reviewed_recording(registry, '真真', '测试。'), wav)
            self.assertIsNone(vt.reviewed_recording(registry, '杨平', '测试。'))
            wav.write_bytes(b'changed')
            with self.assertRaises(ValueError): vt.reviewed_recording(registry, '真真', '测试。')


if __name__ == '__main__': unittest.main()
