from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, os, subprocess, shutil, sys
BUILD=Path(__file__).resolve().parent
KIT=BUILD/'kit'
P=Path.home()
D=P/'Documents/Codex'
F=D/'2026-11-23/https-github-com-roshangh-mixcut-windows'
MAIN=D/'2026-11-24/https-pcp-kuaizi-co-creative-v5share'
SHE=D/'2026-11-24/she'
H=D/'2026-11-24/h/work'
R=H/'revision-tools'
PY=P/'.cache/codex-runtimes/codex-primary-runtime/dependencies'
LOCAL=P/'AppData/Local'
VOICE=P/'AppData/Roaming/OmniVoice'
MSG=P/'xwechat_files/wxid_9bsemgr1zrzc12_12ed/msg'
ENGINE=VOICE/'engines/cosyvoice-gguf'
SOURCES=[
(MAIN,'project'),(F,'factory'),(Path('E:/素材共享'),'media'),(SHE/'outputs','openings/outputs'),(D/'2026-11-24/开场配音修订','history/chatterbox'),
(PY/'python','tools/python'),(R/'pylib','tools/pylib'),(R/'typefaces','tools/typefaces'),(R/'sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17','tools/sensevoice'),
(LOCAL/'Programs/MixCut','tools/MixCut'),(LOCAL/'MixCut/whisper-models','tools/whisper-models'),(LOCAL/'MixCut/demucs-models','tools/demucs-models'),
(ENGINE/'runtime','tools/q8/runtime'),(ENGINE/'models/q8_0','tools/q8/models'),(ENGINE/'models/frontend-onnx','tools/q8/models/frontend-onnx'),
(P/'AppData/Local/Temp/SKILL.md','.agents/skills/rewrite-wanwuhui-videos/SKILL.md'),(P/'Desktop/2.PNG','inputs/2.PNG'),
(P/'Desktop/真真配音-同事导入包.zip','voices/真真配音-同事导入包.zip'),(P/'Desktop/真真配音-Q8离线引擎-Windows64.zip','voices/真真配音-Q8离线引擎-Windows64.zip'),
(MSG/'file/2026-11/双11保健品双渠道冠军分化.mp3','inputs/voice/双11保健品双渠道冠军分化.mp3'),
(H/'account-series/2025-2026/素材索引/library.json','tools/legacy/library.json'),(P/'.cache/audioseal','tools/audioseal'),
(P/'Downloads/MIXCUT Installer.exe','installers/MixCut.exe')]
for _,stem,_ in json.loads((MAIN/'work/copy-1125/sources.json').read_text('utf-8-sig')):
    SOURCES.append((MSG/('video/2026-11/'+stem+'.mp4'),'inputs/originals/'+stem+'.mp4'))
for row in json.loads((F/'work/voicestudio/zhenzhen_refresh/sources.json').read_text('utf-8-sig')):
    stem=row['source']; SOURCES.append((MSG/('video/2026-11/'+stem+'.mp4'),'inputs/voice/'+stem+'.mp4'))
for face in ['msyh.ttc','msyhbd.ttc','msyhl.ttc','consola.ttf','simhei.ttf','simsun.ttc']:
    SOURCES.append((Path(os.environ['WINDIR'])/'Fonts'/face,'tools/fonts/'+face))
def take(row):
    src,rel=row
    dst=KIT/rel
    if not src.exists(): return [str(src),rel,'absent']
    if src.is_dir():
        dst.mkdir(parents=True,exist_ok=True)
        args=['robocopy',str(src),str(dst),'/E','/XJ','/MT:4','/COPY:DAT','/DCOPY:T','/R:2','/W:1','/NFL','/NDL','/NJH','/NJS','/NP']
        completed=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        if completed.returncode>=8: raise IOError(f'{rel}: robocopy {completed.returncode} {completed.stdout[-400:]!r}')
    else:
        dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
    return [str(src),rel,'copied']
if __name__=='__main__':
    KIT.mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=[]
        for row in pool.map(take,SOURCES):
            print(row[1],row[2],flush=True);results.append(row)
    (BUILD/'copied.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),'utf8')
