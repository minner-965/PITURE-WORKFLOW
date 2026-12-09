from pathlib import Path
import hashlib,json,subprocess,sys
EP=Path(__file__).resolve().parent
ROOT=EP.parents[2]
WORKSPACE=ROOT.parent
PY=ROOT/'_kit/runtime/python/python.exe'
sys.path.insert(0,str(ROOT/'_kit'))
from setup_workspace import env
E=env()
def run(*args): subprocess.run([str(x) for x in args],check=True,env=E)
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
t=json.loads((EP/'timing.json').read_text(encoding='utf8'))
if not t.get('aligned') or t.get('planSHA256')!=digest(EP/'plan.json') or t.get('narrationSHA256')!=digest(EP/'narration.wav'):
 raise SystemExit('已核字幕、口播或分镜不匹配；请先校对，不自动改稿或重录。')
for script in ('生成画面.py','生成画面视频.py'):run(PY,'-X','utf8',EP/script)
m=json.loads((EP/'镜头清单.json').read_text(encoding='utf8'))
assets=[{'kind':'sha256','value':s['sha256']} for s in m['镜头']]
(EP/'picture-plan.json').write_text(json.dumps({'planSHA256':t['planSHA256'],'frames':round(t['duration']*30),'forms':['片剂动作示意','官网证据','批号与停用提示卡','项目动作'],'assets':assets,'renderer':'生成画面.py + 生成画面视频.py（Pillow / FFmpeg）'},ensure_ascii=False,indent=2),encoding='utf8')
run(PY,'-X','utf8',WORKSPACE/'.agents/skills/wanwuhui-science-video/scripts/finish.py',EP)
# Keep the local preview synchronized with the finished film, without retaining old layout assets.
film=EP/'film';film.mkdir(exist_ok=True)
(film/'index.html').write_text('''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>这批片剂检出了什么</title><style>html,body{margin:0;background:#142e2d;height:100%;display:grid;place-items:center}video{height:100vh;max-width:100vw;object-fit:contain}</style></head><body><video controls playsinline src="../成片.mp4"></video></body></html>''',encoding='utf8')
run(PY,'-X','utf8',WORKSPACE/'矩阵制片/delivery.py','single',EP)
print('成片 SHA-256:',digest(EP/'成片.mp4'))
