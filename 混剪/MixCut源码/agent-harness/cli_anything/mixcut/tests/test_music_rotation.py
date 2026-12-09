import hashlib, json, os, sqlite3, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, r'F:\codex\矩阵制片\content')
import music_rotation

class MusicRotationTests(unittest.TestCase):
    def test_discovery_topic_rotation_withdrawal_and_reanalysis(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td); rules=base/'WHFactory/project/work/wanwuhui_1125';rules.mkdir(parents=True)
            library=base/'library';library.mkdir(); cache=base/'analysis.json'
            (rules/'制作规则.json').write_text(json.dumps({'music':{'library_root':str(library)}}),encoding='utf8')
            def add(name, content, vocal):
                file=library/name;file.write_bytes(content)
                return {'file':str(file),'sha256':hashlib.sha256(content).hexdigest(),'decoded':True,
                        'scores':{'contrast':20,'brand':40,'sunny':40,'business':40},'bpm_estimate':100,
                        'mood':'明亮稳健','vocal':vocal}
            quiet='采样未检出明显人声（未做全曲复核）'
            rows=[add('a.mp3',b'a',quiet),add('b.m4a',b'b',quiet),add('voice.mp3',b'v','疑似人声')]
            cache.write_text(json.dumps({'tracks':rows},ensure_ascii=False),encoding='utf8')
            env={'MIXCUT_MATRIX_WORKSPACE':str(base),'MIXCUT_MUSIC_ANALYSIS':str(cache)}
            with patch.dict(os.environ,env),patch.object(music_rotation,'DATA',base):
                db=sqlite3.connect(':memory:')
                a=music_rotation.reserve_music(db,'a',topic='香港城市街景'); b=music_rotation.reserve_music(db,'b',topic='香港城市街景')
                self.assertNotEqual(a,b);self.assertNotEqual(a.name,'voice.mp3');self.assertEqual(a,music_rotation.reserve_music(db,'a',topic='香港城市街景'))
                self.assertEqual(music_rotation.music_selection_details(db,'a')['style'],'明亮稳健')
                self.assertEqual(music_rotation.reserve_music(db,'c',topic='香港城市街景'),a)
                music_rotation.withdraw_music(db,a.name,'静音'); self.assertNotEqual(music_rotation.reserve_music(db,'d',topic='香港城市街景'),a)
                self.assertIn(a.suffix,{'.mp3','.m4a'}); self.assertIn(b.suffix,{'.mp3','.m4a'})
    def test_any_window_vocal_rule(self):
        # Test each analyzed track regardless of additions to or removals from the library.
        p=Path(r'F:\codex\WHFactory\runtime\mixcut-store\内容生产数据\配乐库\bgm音频分析.json')
        rows=json.loads(p.read_text(encoding='utf8'))['tracks']
        self.assertIsInstance(rows,list)
        for row in rows:
            expected=any(x['singing']>=x['instrumental'] for x in row['sample_scores'])
            self.assertEqual(row['vocal']=='疑似人声',expected,row['file'])

if __name__=='__main__':unittest.main()
