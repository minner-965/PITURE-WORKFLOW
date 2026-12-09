import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import store
import v2_batches


class ConfiguredVoicesTest(unittest.TestCase):
    def test_read_only_isolation_and_restoring_voice(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'MIXCUT_CONTENT_DATA': tmp}):
            path = Path(tmp) / 'content.sqlite3'
            with self.assertRaises(sqlite3.OperationalError):
                store.configured_voices()
            self.assertFalse(path.exists())
            db = sqlite3.connect(path)
            db.execute('CREATE TABLE settings(id INTEGER PRIMARY KEY, rev INTEGER, data TEXT)')
            db.execute('INSERT INTO settings VALUES(1,0,?)', (json.dumps({'voices':['真真']}),))
            db.execute('CREATE TABLE voice_rotation(identity TEXT PRIMARY KEY, voice TEXT, created_at TEXT)')
            db.execute('INSERT INTO voice_rotation VALUES(?,?,?)', ('old','杨平','time'))
            db.commit()
            self.assertEqual(store.configured_voices(), ['真真'])
            self.assertEqual(v2_batches.rotation_voice(db, 'old'), '真真')
            with self.assertRaisesRegex(ValueError, '未启用'):
                store.require_enabled_voice(db, '杨平')
            db.execute('UPDATE settings SET data=?', (json.dumps({'voices':['真真','杨平']}),))
            db.commit()
            self.assertEqual(store.configured_voices(), ['真真','杨平'])
            self.assertEqual(v2_batches.rotation_voice(db, 'old'), '杨平')
            store.require_enabled_voice(db, '杨平')
            db.close()

    def test_handoff_refuses_disabled_qualified_historical_film(self):
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE settings(id INTEGER PRIMARY KEY, rev INTEGER, data TEXT)')
        db.execute('INSERT INTO settings VALUES(1,0,?)', (json.dumps({'voices':['真真']}),))
        batch = {'status':'已出片','items':[{'film':{'voice':'杨平'}}]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(v2_batches, 'load_batch', return_value=batch), \
             patch.object(v2_batches, 'batch_folder', return_value=Path(tmp)), \
             patch('render.require_current_voice') as proof:
            with self.assertRaisesRegex(ValueError, '未启用'):
                v2_batches.handoff(db, 'old')
            proof.assert_not_called()
        db.close()

    def test_direct_render_selects_enabled_voice_before_audition_without_mutating_script(self):
        import approved_narration, v2_video
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE settings(id INTEGER PRIMARY KEY, rev INTEGER, data TEXT)')
        db.execute('INSERT INTO settings VALUES(1,0,?)', (json.dumps({'voices':['真真']}),))
        original = {'id':'v', 'voice':'杨平', 'title_lines':['标题','副题'],
                    'lines':['一句口播'], 'shots':['现场'], 'approval':{'id':'a'}}
        ref = {'v2':{'kind':'spoken','voice':'杨平'}}
        class ReachedAudition(Exception): pass
        def audition(copy, directory):
            self.assertIsNot(copy, original)
            self.assertEqual(copy['voice'], '真真')
            self.assertIs(copy['approval'], original['approval'])
            raise ReachedAudition()
        with tempfile.TemporaryDirectory() as tmp, \
             patch('visual_index.local_visual_catalog', return_value={}), \
             patch.object(v2_video, '_recent_ranges', return_value=[]), \
             patch.object(approved_narration, 'load_approved_narration', side_effect=audition):
            with self.assertRaises(ReachedAudition):
                v2_video.render_variant(db, ref, {}, original, tmp)
        self.assertEqual(original['voice'], '杨平')
        db.close()

    def test_approved_other_voice_is_skipped_for_fresh_recording(self):
        import approved_narration
        variant = {'id':'v','voice':'真真','status':'已通过','approval':{'id':'a','status':'已通过','text_hash':'hash'}}
        entry = {'variant_id':'v','approval_id':'a','text_hash':'hash','voice':'杨平'}
        with tempfile.TemporaryDirectory() as tmp:
            registry = Path(tmp)/'内容生产数据'/'已批准干声'/'登记.json'
            registry.parent.mkdir(parents=True)
            registry.write_text(json.dumps({'entries':[entry]},ensure_ascii=False),encoding='utf8')
            with patch.object(approved_narration,'runtime_root',return_value=Path(tmp)), \
                 patch.object(v2_batches,'script_hash',return_value='hash'):
                self.assertIsNone(approved_narration.load_approved_narration(variant))


if __name__ == '__main__':
    unittest.main()
