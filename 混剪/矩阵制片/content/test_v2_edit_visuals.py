import copy
import sqlite3
import unittest
from unittest.mock import patch
import studio
import v2_generation as v


class VisualEditTests(unittest.TestCase):
    def setUp(self):
        self.event_db = sqlite3.connect(':memory:')
        self.event_db.row_factory = sqlite3.Row
        self.addCleanup(self.event_db.close)
        self.event_db.execute('CREATE TABLE settings(id INTEGER PRIMARY KEY, data TEXT)')
        self.event_db.execute('INSERT INTO settings VALUES(1,?)', ('{"voices":["真真"]}',))
        self.row={'id':'a','title_lines':['标题','副题'], 'lines':['甲','乙','丙'],
                  'shots':['画甲','画乙','画丙'], 'shot_files':[{'file':'甲.mp4'},{'file':'乙.mp4'},{'file':'丙.mp4'}], 'last_render':{'file':'old.mp4'}}
        self.ref={'id':'r','rev':1,'duration':20,'drafts':[], 'v2':{'kind':'spoken','variants':[self.row]}}
        self.request={'action':'v2-edit','id':'r','rev':1,'variant':'a','title_lines':['标题','副题'], 'lines':['乙','新句','甲'], 'shots':['画甲','画乙','画丙'], 'shot_files':copy.deepcopy(self.row['shot_files'])}

    def run_edit(self, model, save=None):
        with patch.object(studio,'settings',return_value={'rules':{'categories':[]}}), patch.object(studio,'policy_key',return_value='p'), patch.object(studio,'load_ref',return_value=self.ref), patch.object(studio,'save_with_policy',side_effect=save) as saved, patch.object(studio,'state',return_value={}), patch.object(v,'recent_voice_rate',return_value=None), patch.object(v,'audit_attribution'), patch.object(v,'review_v2',return_value={'a':{'level':'pass'}}):
            studio.dispatch(self.event_db,self.request,model)
            return saved.call_args.args[1]['v2']['variants'][0]

    def test_move_preserves_bindings_and_changed_line_is_rematched(self):
        class Model:
            def __init__(self): self.prompts=[]
            def ask(self,prompt,schema,validate):
                self.prompts.append(prompt); result={'shots':['工人操作机器']}; validate(result); return result
        model=Model(); row=self.run_edit(model)
        self.assertEqual(row['shots'],['画乙','工人操作机器','画甲'])
        self.assertEqual(row['shot_files'],[{'file':'乙.mp4'},{},{'file':'甲.mp4'}])
        self.assertEqual(len(model.prompts),1)
        self.assertIn('新句',model.prompts[0]); self.assertNotIn('甲',model.prompts[0])
        self.assertNotIn('last_render',row)

    def test_explicit_new_description_and_file_are_kept(self):
        self.request['shots'][1]='手工画面'
        self.request['shot_files'][1]={'file':'新文件.mp4'}
        row=self.run_edit(None)
        self.assertEqual(row['shots'][1],'手工画面')
        self.assertEqual(row['shot_files'][1],{'file':'新文件.mp4'})

    def test_model_or_save_failure_does_not_mutate_or_save(self):
        class Fail:
            def ask(self,*args): raise ValueError('配镜失败')
        original=copy.deepcopy(self.ref)
        with self.assertRaisesRegex(ValueError,'配镜失败'): self.run_edit(Fail())
        self.assertEqual(self.ref,original)
        self.request['shots'][1]='手工画面'
        with self.assertRaisesRegex(ValueError,'保存冲突'): self.run_edit(None,lambda *args: (_ for _ in ()).throw(ValueError('保存冲突')))
        self.assertEqual(self.ref,original)

    def test_unchanged_lines_never_call_model_and_clear_all_files(self):
        self.request.update(lines=['甲','乙','丙'],shot_files=[])
        row=self.run_edit(None)
        self.assertEqual(row['shots'],['画甲','画乙','画丙'])
        self.assertEqual(row['shot_files'],[{},{},{}])


if __name__ == '__main__': unittest.main()
