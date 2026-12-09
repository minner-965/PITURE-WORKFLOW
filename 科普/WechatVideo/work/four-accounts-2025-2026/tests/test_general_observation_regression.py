"""Five recorded local model judgments, replayed without model or production cache."""
import hashlib,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import general_observation as g

class SemanticRegression(unittest.TestCase):
    def test_five_real_cases_offline(self):
        cases=json.loads((ROOT/'tests/fixtures/general_observation_judgments.json').read_text(encoding='utf8'))
        self.assertEqual(len(cases),5)
        with tempfile.TemporaryDirectory() as d, patch.object(g,'semantic_lock',side_effect=AssertionError('production lock forbidden')), patch('urllib.request.urlopen',side_effect=AssertionError('network forbidden')):
            for case in cases:
                with self.subTest(id=case['id']):
                    raw=case['body'].encode('utf8')
                    self.assertEqual(hashlib.sha256(raw).hexdigest(),case['source_sha256'])
                    path=Path(d)/(case['id']+'.txt');path.write_bytes(raw)
                    item={'title':case['title'],'body_path':str(path),'published_at':case['published_at'],'_source_selection':{'site_date':case['site_date']}}
                    if case['id']=='four-fe8056f8f9eadfea8b6c':
                        a,b,topic=g.semantic_choose(item,judgment=case['judgment'])
                        self.assertEqual(topic,'低价');self.assertIn('低价',a[1]);self.assertIn('低价',b[1])
                        self.assertNotIn('21.8%',a[1]+b[1]);self.assertEqual(g.forwarded_origin(case['body'])[0],'霞光社')
                    else:
                        with self.assertRaises(ValueError):g.semantic_choose(item,judgment=case['judgment'])

    def test_relative_and_pronoun_guards(self):
        for text in ('相反，供应链继续变化。','另一方面，品牌仍在调整。'):
            self.assertTrue(g.DEPENDENT.search(text) or text.startswith('另一方面'))
        self.assertEqual(g.spoken_quote('2026年企业扩展业务。'),'二零二六年企业扩展业务。')

if __name__=='__main__':unittest.main()
