"""Create a single-reference isolated fixture; never opens a host production DB."""
import json, os, pathlib, sys
root=pathlib.Path(os.environ['MIXCUT_CONTENT_DATA'])
if (root/'content.sqlite3').exists(): raise RuntimeError('Fixture already exists')
sys.path.insert(0,sys.argv[1]); import store
fixture=json.loads(pathlib.Path(sys.argv[2]).read_text(encoding='utf-8-sig'))
refs=fixture.get('refs') or [fixture['ref']]; cfg=fixture['settings']; db=store.connect()
store.RULE_FILE.parent.mkdir(parents=True,exist_ok=True)
store.RULE_FILE.write_text(json.dumps(fixture['rules'],ensure_ascii=False,indent=2),encoding='utf-8')
with db:
 db.execute('UPDATE settings SET rev=?,data=? WHERE id=1',(cfg.get('rev',0),store.dump({k:cfg[k] for k in store.DEFAULTS})))
 for ref in refs:
  payload={k:v for k,v in ref.items() if k not in ('id','rev')}
  db.execute('INSERT INTO refs(id,rev,title,data) VALUES(?,?,?,?)',(ref['id'],ref.get('rev',0),ref['title'],store.dump(payload)))
db.close()
