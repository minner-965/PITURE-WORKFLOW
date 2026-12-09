import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/MixCut/Resources/Brand'))
import v2_batches as batches


class VoiceRotationTests(unittest.TestCase):
    def test_batch_retry_failure_and_independent_batch(self):
        with tempfile.TemporaryDirectory() as tmp, sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE script_batches(id TEXT,rev INTEGER,data TEXT)')
            drafts = {str(i): {'id': str(i), 'title_lines': ['a', 'b'], 'lines': [str(i)]} for i in range(5)}
            def add(key, ids):
                batch = {'id': key, 'name': key, 'status': '待制作', 'items': [
                    {'ref_id': 'r', 'variant_id': str(i), 'voice': '杨平'} for i in ids]}
                db.execute('INSERT INTO script_batches VALUES(?,0,?)', (key, json.dumps(batch)))
                db.commit()
            add('first', [0, 1, 2])
            add('second', [0])
            seen = []
            def fake(db, ref, draft, cfg, folder, reserved, model, voice=None):
                seen.append(voice)
                file = folder / 'film.mp4'
                file.write_bytes(draft['id'].encode())
                return {'file': str(file), 'sha256': batches.sha(file), 'seconds': 1,
                        'voice': voice, 'rendered_at': 'now', 'source_ranges': []}
            with patch.object(batches, 'DATA', Path(tmp)), patch.object(batches, 'settings', return_value={}), \
                 patch.object(batches, 'approved', side_effect=lambda db, item, cfg: (
                     {'v2': {'kind': 'spoken'}}, drafts[item['variant_id']], {})), \
                 patch.object(batches, 'render_one', side_effect=fake):
                first = batches.render(db, 'first')
                self.assertEqual([item['voice'] for item in first['items']], ['真真', '真真', '杨平'])
                batches.render(db, 'first')
                self.assertEqual(len(seen), 3)
                with patch.object(batches, 'render_one', side_effect=ValueError('failure')):
                    with self.assertRaises(ValueError): batches.render(db, 'second')
                self.assertEqual(batches.voice_rotation(db)['next_voice'], '杨平')
                batches.render(db, 'second')
                self.assertEqual(seen, ['真真', '真真', '杨平', '杨平'])
                self.assertEqual(batches.voice_rotation(db)['next_voice'], '真真')
                self.assertEqual(db.execute('SELECT COUNT(*) FROM voice_rotation').fetchone()[0], 4)

    def test_silent_film_does_not_consume_rotation(self):
        with tempfile.TemporaryDirectory() as tmp, sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE script_batches(id TEXT,rev INTEGER,data TEXT)')
            batch = {'id': 'silent', 'name': 'silent', 'status': '待制作',
                     'items': [{'ref_id': 'r', 'variant_id': 'v'}]}
            db.execute('INSERT INTO script_batches VALUES(?,0,?)', ('silent', json.dumps(batch)))
            db.commit()
            draft = {'id': 'v', 'title_lines': ['a', 'b'], 'lines': ['line']}
            def fake(db, ref, draft, cfg, folder, reserved, model, voice=None):
                self.assertIsNone(voice)
                file = folder / 'film.mp4'; file.write_bytes(b'silent')
                return {'file': str(file), 'sha256': batches.sha(file), 'seconds': 1,
                        'voice': '杨平', 'rendered_at': 'now', 'source_ranges': []}
            with patch.object(batches, 'DATA', Path(tmp)), patch.object(batches, 'settings', return_value={}), \
                 patch.object(batches, 'approved', return_value=({'v2': {'kind': 'subtitles'}}, draft, {})), \
                 patch.object(batches, 'render_one', side_effect=fake):
                batches.render(db, 'silent')
                self.assertEqual(batches.voice_rotation(db)['next_voice'], '真真')

    def test_selected_voice_reaches_renderer(self):
        import v2_video
        draft = {'id': 'x', 'title_lines': ['a', 'b'], 'lines': ['line'],
                 'shots': ['scene'], 'voice': '杨平'}
        ref = {'v2': {'kind': 'spoken'}}
        with patch.object(batches, 'check_review'), patch.object(v2_video, 'render_variant',
                return_value={'seconds': 1}) as render:
            result = batches.render_one(None, ref, draft, {}, voice='真真')
        self.assertEqual(render.call_args.args[3]['voice'], '真真')
        self.assertEqual(result['voice'], '真真')
        self.assertEqual(draft['voice'], '杨平')

    def test_single_identity_and_rollback(self):
        with sqlite3.connect(':memory:') as db:
            self.assertEqual(batches.rotation_voice(db, 'single:1'), '真真')
            db.execute('BEGIN')
            batches.rotation_commit(db, 'single:1', '真真')
            db.rollback()
            self.assertEqual(batches.voice_rotation(db)['next_voice'], '真真')
            batches.rotation_commit(db, 'single:1', '真真')
            db.commit()
            batches.rotation_commit(db, 'single:1', '真真')
            db.commit()
            self.assertEqual(db.execute('SELECT COUNT(*) FROM voice_rotation').fetchone()[0], 1)
            self.assertEqual(batches.rotation_voice(db, 'single:1'), '真真')

if __name__ == '__main__':
    unittest.main()
