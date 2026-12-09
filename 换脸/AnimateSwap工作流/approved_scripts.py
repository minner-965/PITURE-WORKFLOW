"""Approved scripts for the ComfyUI 杨平 swap videos (one source for every swap video, sample or batch).

Sources, both read only:
  feishu  MixCut's Feishu review table: rows the local MixCut database marks 已通过 (feishu_review_jobs),
          each re-read live from Feishu through MixCut's own CLI (`cli-anything-mixcut content request`,
          action v2-feishu-row). Used only when Feishu says 通过 and the title and body still match.
  local   scripts approved before the Feishu table existed (the user confirmed these are approved on Feishu too):
          万物荟/WWHP/run/文案修订/环节版示范五篇_20261201.md and
          矩阵制片/内容生产数据/文案送审/万物荟-四条真实素材-按环节口播已通过稿.md (审批状态 已通过).
Scripts already used by a swap video are listed in 换人片已用文案.json and skipped by `pick`.

usage:
  approved_scripts.py list [--max-seconds 36]           all approved scripts, used ones marked
  approved_scripts.py pick --max-seconds 36             the unused ones that fit the source's usable footage
  approved_scripts.py export ID OUT.txt                 write the body for the dub (wwh.cmd speak 杨平 OUT.txt ...)
  approved_scripts.py use ID VIDEO_FOLDER               record that a swap video used this script
"""
import json, re, sqlite3, subprocess, sys, tempfile, hashlib
from pathlib import Path

ROOT = Path('F:/codex'); HERE = Path(__file__).resolve().parent
CLI = ROOT / 'CLI-Anything/.venv/Scripts/cli-anything-mixcut.exe'
USED = HERE / '换人片已用文案.json'
LOCAL = [ROOT / '万物荟/WWHP/run/文案修订/环节版示范五篇_20261201.md',
         ROOT / '矩阵制片/内容生产数据/文案送审/万物荟-四条真实素材-按环节口播已通过稿.md']
CPS = 4.5   # characters per second of the 杨平 dub, for the length estimate of local scripts


def feishu():
    sys.path.insert(0, str(ROOT / '矩阵制片/content'))
    from store import DATA
    db = sqlite3.connect((Path(DATA) / 'content.sqlite3').resolve().as_uri() + '?mode=ro', uri=True)
    out = []
    for draft, payload in db.execute("SELECT draft_id,payload FROM feishu_review_jobs WHERE state='已通过'"):
        p = json.loads(payload)
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf8') as f:
            json.dump({'action': 'v2-feishu-row', 'variant_id': draft}, f)
        r = subprocess.run([str(CLI), 'content', 'request', f.name], capture_output=True, text=True, encoding='utf8')
        Path(f.name).unlink(missing_ok=True)
        try: row = json.loads(r.stdout)['result']
        except Exception: row = {'ok': False}
        ok = row.get('ok') and row.get('review_status') == '通过' and row.get('title_matches_local') and row.get('body_matches_local')
        out.append(dict(id=draft, source='feishu', title=p.get('title', '').replace('\n', ' '), body=p.get('body', ''),
                        seconds=round(float(p.get('duration') or len(p.get('body', '')) / CPS), 1), stage=p.get('stage', ''),
                        ok=bool(ok) and '（测试）' not in p.get('body', ''),
                        note='' if ok else f"飞书未确认通过或内容不一致: {row.get('review_status') or row.get('message')}"))
    return out


def local():
    out = []
    for f in LOCAL:
        t = f.read_text('utf8')
        for m in re.finditer(r'^#{2,3} (\S+?)[｜　 ]+(.+?)\n(.*?)(?=^#{1,3} |\Z)', t, re.S | re.M):
            head, title, block = m.groups()
            if '审批状态' in block and '已通过' not in block: continue
            parts = re.split(r'\*\*预计[^\n]*\n', block)
            if len(parts) < 2: continue
            body = '\n'.join(l.strip() for l in parts[1].split('---')[0].strip().splitlines() if l.strip() and not l.startswith('**'))
            if not body: continue
            out.append(dict(id='local-' + hashlib.sha1(body.encode('utf8')).hexdigest()[:10], source='local', title=title.strip(), body=body,
                            seconds=round(len(re.sub(r'\W', '', body)) / CPS, 1), stage=f.stem, ok=True, note=''))
    return out


def used(): return json.loads(USED.read_text('utf8')) if USED.exists() else {}
def everything(): return feishu() + local()


def main(a):
    cmd = a[0] if a else 'list'
    if cmd in ('list', 'pick'):
        mx = float(a[a.index('--max-seconds') + 1]) if '--max-seconds' in a else 1e9; u = used()
        for s in everything():
            if cmd == 'pick' and (not s['ok'] or s['id'] in u or s['seconds'] > mx): continue
            mark = '已用:' + u[s['id']] if s['id'] in u else ('可用' if s['ok'] else '不可用 ' + s['note'])
            print(f"{s['id']}\t{s['source']}\t{s['seconds']}s\t{mark}\t{s['title']}")
    elif cmd == 'export':
        s = next(x for x in everything() if x['id'] == a[1])
        if not s['ok']: sys.exit('这条稿在飞书上不是通过状态，不能用: ' + s['note'])
        Path(a[2]).write_text(s['body'] + '\n', 'utf8'); print('written', a[2], s['title'])
    elif cmd == 'use':
        u = used(); u[a[1]] = a[2]; USED.write_text(json.dumps(u, ensure_ascii=False, indent=1), 'utf8'); print('recorded', a[1], a[2])


if __name__ == '__main__': main(sys.argv[1:])
