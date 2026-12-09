import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, 'F:/codex/矩阵制片/content')
import render
import voice_timeline


class VoiceIdentityTests(unittest.TestCase):
    def test_lock_serializes_separate_processes(self):
        with tempfile.TemporaryDirectory() as folder:
            code = '''
import sys,time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from render import voice_cache_lock
root=Path(sys.argv[2])
with voice_cache_lock(root, 'abcd' + '0'*60):
    marker=root/'entered'
    if marker.exists(): (root/'collision').write_text('bad')
    marker.write_text('active')
    time.sleep(.4)
    marker.unlink()
'''
            command = [sys.executable, '-c', code, str(Path(render.__file__).parent), folder]
            processes = [subprocess.Popen(command) for _ in range(2)]
            for process in processes:
                self.assertEqual(process.wait(timeout=10), 0)
            self.assertFalse((Path(folder) / 'collision').exists())

    def test_corrupt_cache_recovers_and_parallel_same_key_synthesizes_once(self):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            root = Path(folder)
            (root / 'voice.gguf').write_bytes(b'voice')
            (root / 'base.gguf').write_bytes(b'base')
            profiles = {'杨平': {'engine':'cosyvoice-cli', 'voice_file':'voice.gguf',
                'base_model':'base.gguf', 'voice_sha256':hashlib.sha256(b'voice').hexdigest(),
                'base_model_sha256':hashlib.sha256(b'base').hexdigest(), 'tempo':1.0}}
            calls = []
            def fake_run(args, **kwargs):
                if '--prompt-speech' in args:
                    calls.append(1); time.sleep(.15)
                Path(args[-1]).write_bytes(b'audio-data')
            with patch.object(render, 'DATA', root), patch.object(render, 'FACTORY', root), \
                 patch.object(render, 'run', side_effect=fake_run), patch.object(render, 'probe', return_value=(1, ['audio'])):
                speakers = [render.Speech(stack, profiles=profiles) for _ in range(2)]
                with ThreadPoolExecutor(max_workers=2) as pool:
                    paths = list(pool.map(lambda s: s.record('杨平', '同一句。'), speakers))
                self.assertEqual(paths[0], paths[1]); self.assertEqual(len(calls), 1)
                source = paths[0].with_suffix('.source.json')
                for corrupt in (None, '{', '{}'):
                    if corrupt is None: source.unlink()
                    else: source.write_text(corrupt, encoding='utf8')
                    self.assertEqual(speakers[0].record('杨平', '同一句。'), paths[0])
                    self.assertTrue(render.valid_voice_cache(paths[0], '杨平', '同一句。', speakers[0].voice_identity('杨平')))
                self.assertEqual(len(calls), 4)

    def test_identity_is_pinned_seeded_and_revalidated_after_file_change(self):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            root = Path(folder); (root / 'voice.gguf').write_bytes(b'voice'); (root / 'base.gguf').write_bytes(b'base')
            config = {'杨平': {'engine':'cosyvoice-cli', 'voice_file':'voice.gguf', 'base_model':'base.gguf',
                'voice_sha256':hashlib.sha256(b'voice').hexdigest(), 'base_model_sha256':hashlib.sha256(b'base').hexdigest(), 'tempo':1.0}}
            sent_seeds=[]
            def fake_run(args, **kwargs):
                if '--seed' in args: sent_seeds.append(args[args.index('--seed')+1])
                Path(args[-1]).write_bytes(b'pcm')
            with patch.object(render, 'DATA', root), patch.object(render, 'FACTORY', root), \
                 patch.object(render, 'run', side_effect=fake_run), patch.object(render, 'probe', return_value=(1, ['audio'])):
                speech=render.Speech(stack, profiles=config)
                with self.assertRaises(ValueError): render.Speech(stack, profiles={}).record('杨平','同一句。')
                new=speech.record('杨平','同一句。'); self.assertEqual(speech.record('杨平','同一句。'),new)
                self.assertNotEqual(speech.record('杨平','同一句。',fresh=True),new)
                alt=speech.record('杨平','同一句。',seed=123); self.assertNotEqual(alt,new); self.assertEqual(sent_seeds[-1],'123')
                identity=speech.voice_identity('杨平')
                registry=root/'registry.json'; entry={'voice':'杨平','text':'同一句。','file':str(new),'sha256':hashlib.sha256(new.read_bytes()).hexdigest()}
                registry.write_text(json.dumps([entry]),encoding='utf8')
                self.assertIsNone(voice_timeline.reviewed_recording(registry,'杨平','同一句。',identity))
                entry['identity']=identity; registry.write_text(json.dumps([entry]),encoding='utf8')
                self.assertEqual(voice_timeline.reviewed_recording(registry,'杨平','同一句。',identity),new)
                (root/'voice.gguf').write_bytes(b'alter')
                with self.assertRaises(ValueError): speech.voice_identity('杨平')
                (root/'voice.gguf').write_bytes(b'voice'); speech.voice_identity('杨平')
                (root/'base.gguf').write_bytes(b'bad!')
                with self.assertRaises(ValueError): speech.voice_identity('杨平')

    def test_registry_missing_or_wrong_digest_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            root=Path(folder); (root/'voices').mkdir(); (root/'voice').write_bytes(b'voice'); (root/'base').write_bytes(b'base')
            config={'杨平':{'engine':'cosyvoice-cli','voice_file':'voice','base_model':'base',
                'voice_sha256':hashlib.sha256(b'voice').hexdigest(),'base_model_sha256':hashlib.sha256(b'base').hexdigest()}}
            (root/'voices/音色登记.json').write_text(json.dumps(config),encoding='utf8')
            with patch.object(render,'FACTORY',root):
                speech=render.Speech(stack); speech.voice_identity('杨平'); (root/'base').unlink()
                with self.assertRaises(ValueError): speech.voice_identity('杨平')

    def test_reviewed_zhenzhen_is_reused_only_for_pinned_legacy_approval(self):
        registry=Path('F:/codex/矩阵制片/内容生产数据/已审核逐句配音.json')
        entries=json.loads(registry.read_text(encoding='utf8')); entry=next(e for e in entries if e['voice']=='真真')
        identity={'version':'20261125','engine':'voicestudio','profile':'5f44ffc0','tempo':1.1}
        self.assertEqual(voice_timeline.reviewed_recording(registry,'真真',entry['text'],identity),Path(entry['file']))
        self.assertIsNone(voice_timeline.reviewed_recording(registry,'真真',entry['text'],dict(identity,tempo=1.0)))
        yang=next(e for e in entries if e['voice']=='杨平')
        self.assertIsNone(voice_timeline.reviewed_recording(registry,'杨平',yang['text'],{'engine':'cosyvoice-cli'}))


if __name__ == '__main__':
    unittest.main()
