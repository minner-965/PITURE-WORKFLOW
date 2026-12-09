from gather import *
rt=P/'AppData/Roaming/VoiceStudio/runtime'
ck=F/'work/voicestudio'
adds=[
(P/'.codex/generated_images/01a20c7a-e407-7f20-95c1-606ab7ceedf0','inputs/generated'),
(H/'account-series/chronicle/check_speech.py','tools/asr/check_speech.original.py'),
(LOCAL/'Programs/VoiceStudio','tools/VoiceStudio'),
(rt/'.python/cpython-3.11.16-windows-x86_64-none','tools/studio-python'),
(rt/'project/.venv/Lib/site-packages','tools/studio-packages'),
(LOCAL/'OmniVoice/hf_cache/3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx','tools/speaker-check/3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx'),
(ENGINE/'preview-control.py','history/voice-service/preview-control.py'),(ENGINE/'preview-profile.py','history/voice-service/preview-profile.py'),(ENGINE/'start-preview.ps1','history/voice-service/start-preview.ps1'),
(ck/'zhenzhen_refresh/真真.ovsvoice','voices/真真-Q8.ovsvoice'),
(ck/'zhenzhen_refresh/studio-reference.wav','voices/zhenzhen/reference.wav'),(ck/'zhenzhen_refresh/reference.txt','voices/zhenzhen/reference.txt'),
(ck/'yangping_dual11/reference.wav','voices/yangping/reference.wav'),(ck/'yangping_dual11/reference.txt','voices/yangping/reference.txt'),
(P/'Downloads/doubao_client_77727709174992415777_ext.exe','installers/豆包安装器.exe'),
(ENGINE.parent/'cosyvoice','optional/cosyvoice-full'),
]
for k in ['ym','zz']: pass
# Store the two approved voice rows only, with their factory IDs and the original schema.
import sqlite3, hashlib
out=KIT/'voices'
out.mkdir(parents=True,exist_ok=True)
with sqlite3.connect((ENGINE/'preview-data/omnivoice.db').as_uri()+'?mode=ro',uri=True) as db:
 db.row_factory=sqlite3.Row
 schema=db.execute("select sql from sqlite_master where type='table' and name='voice_profiles'").fetchone()[0]
 profiles=[]
 for key,voice in [('9524645c','yangping'),('5f44ffc0','zhenzhen')]:
  row=dict(db.execute('select * from voice_profiles where id=?',(key,)).fetchone()); ref=ENGINE/'preview-data/voices'/row['ref_audio_path']
  print(key,hashlib.sha256(ref.read_bytes()).hexdigest(),flush=True)
  row['ref_audio_path']=key+'.wav'
  profiles.append(row); adds.append((ref,'voices/db-ref/'+key+'.wav'))
 (out/'roles.json').write_text(json.dumps({'ddl':schema,'profiles':profiles},ensure_ascii=False,indent=2),'utf8')
for destorig,subject in [('真真配音-工厂窗口',''),]: pass
with ThreadPoolExecutor(max_workers=3) as pool:
 res=list(pool.map(take,adds))
(BUILD/'copied2.json').write_text(json.dumps(res,ensure_ascii=False,indent=2),'utf8')
print([r for r in res if r[2]!='copied'],flush=True)
