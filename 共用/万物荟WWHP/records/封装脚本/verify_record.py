from pathlib import Path
from hashlib import sha256
import hashlib,json,wave,shutil,platform,subprocess,sys,re
from gather import BUILD,KIT
sys.path.insert(0,str(KIT/'scripts'))
from where import read_json,write_json,sha
def countfiles(root):
    return sum(f.is_file() for f in root.iterdir())
sink=KIT/'records';out=sink/'实测样本';out.mkdir(exist_ok=True)
run=BUILD/'移机验证'; work=run/'factory/work/wanwuhui_1125'
tests=[]
for row in read_json(sink/'reference.json'):
    if row['code'] not in ('10','11','12'):continue
    c=row['code'];new=run/row['path'];orig=KIT/row['path']
    recovered=sha(new);assert sha(orig)==recovered==row['sha256']
    meta=read_json(work/'new'/c/'delivery.json')
    for k in ('frames','seconds','captions','true_peak_dbtp','integrated_lufs'): assert meta[k]==row[k]
    probe=json.loads(subprocess.check_output([KIT/'tools/MixCut/bin/ffprobe.exe','-v','error','-show_entries','stream=codec_name,width,height,r_frame_rate,sample_rate,channels','-of','json',str(new)],text=True))
    v,a=probe['streams'];assert(v['width'],v['height'],v['r_frame_rate'],v['codec_name'],a['sample_rate'],a['channels'],a['codec_name'])==(1080,1920,'25/1','h264','48000',2,'aac')
    tests.append(dict(code=c,title=meta['title'],original_sha256=row['sha256'],rendered_sha256=recovered,byte_identical=True,bytes=new.stat().st_size,seconds=meta['seconds'],frames=meta['frames'],captions=meta['captions'],true_peak_dbtp=meta['true_peak_dbtp'],integrated_lufs=meta['integrated_lufs'],shots=meta['unique_shots'],streams=probe['streams']))
    write_json(out/(c+'-导出验收.json'),meta)
libs=read_json(work/'素材库索引.json');assert not libs['issues']
roles=read_json(KIT/'voices/roles.json')['profiles'];voices=[]
for text,token,n,sp in [('真真','5f44ffc0','voice-test',1.1),('杨平','9524645c','yangping-test',1.0)]:
    ref=next(r for r in roles if r['id']==token)
    model=KIT/'tools/q8/models/CosyVoice3-2512_Q8_0.gguf'
    audio=BUILD/(n+'.wav'); asr=read_json(audio.with_suffix('.asr.json')); filename=text+'-Q8-移机测试.wav';shutil.copy2(audio,out/filename)
    with wave.open(str(audio),'rb') as w:
        fmt=dict(rate=w.getframerate(),channels=w.getnchannels(),bits=8*w.getsampwidth(),frames=w.getnframes())
    assert fmt['rate']==24000 and fmt['channels']==1 and fmt['bits']==16 and fmt['frames']>24000
    voices.append(dict(role=text,id=token,reference_sha256=sha(KIT/'voices/db-ref'/ref['ref_audio_path']),engine='VoiceStudio 0.5.8 / CosyVoice 3 Q8_0 / CPU',speed=sp,test_line='都写五百毫克，怎么差了一半？',asr=asr['text'],seconds=asr['duration'],wav='records/实测样本/'+filename,digest=sha(audio),format=fmt))
whisper_dir=BUILD/'whisper-check'
whisperfile=whisper_dir/'voice-test.txt'
assert all((whisper_dir/('voice-test'+ext)).is_file() for ext in ('.txt','.json','.srt'))
wt=whisperfile.read_text('utf-8-sig').strip()
for p in whisper_dir.glob('voice-test.*'):
    if p.is_file():shutil.copy2(p,out/('真真-Whisper'+p.suffix))
ct=read_json(KIT/'context/INDEX.json')
index=dict(chat_threads=len(ct),visible_messages=sum(e['messages'] for e in ct),attachments=countfiles(KIT/'context/attachments'),memory_notes=countfiles(KIT/'memory/notes'),rollout_summaries=countfiles(KIT/'memory/rollout_summaries'),source_mp4=countfiles(KIT/'inputs/originals'))
rock=read_json(BUILD/'恢复器测试/验证.json')
suite=dict(date='2026-11-27 UTC+08:00',machine=platform.platform(),test_location='在原 Windows x64 主机的 D 盘另建工作副本验收；原工作目录在 C 盘、素材在 E 盘。接收方仍应在自己的电脑运行 init、doctor、render 和 compare。',paths=['wwh.cmd init','wwh.cmd index','wwh.cmd render 10','wwh.cmd render 11 12','wwh.cmd compare 10 / 11 / 12','wwh.cmd openings','wwh.cmd speak 真真 / 杨平','wwh.cmd transcribe','wwh.cmd add 示例（隔离工作副本）'],context=index,media_index=dict(counts=libs['counts'],unique_counts=libs['unique_counts'],unreadable=len(libs['issues'])),rerender=tests,model_sha256=sha(KIT/'tools/q8/models/CosyVoice3-2512_Q8_0.gguf'),new_speech=voices,whisper=dict(source='真真-移机新生成样句',model='ggml-large-v3-turbo.bin',text=wt,outputs='records/实测样本/真真-Whisper.{txt,srt,json}'),opening_refs=dict(set_1=12,set_2=7,verification='两套打包脚本分别验过 PNG 数量、提示词数量及 ZIP，日志见实测样本'),new_number='只在隔离工作副本登记示例 13。正式存档仍到 12。',restore_program=rock,externals='线上 Codex 与豆包需在新机登录；新文案与云端生成画面按规范复核。新配音听审与固定定稿音频分别保存。',zip_verification='独立存放在交付目录校验结果.json与SHA256.txt；包内逐文件清单见根目录 MANIFEST.sha256.jsonl。')
write_json(sink/'迁移实测.json',suite)
for key,name in [('openings.log','开场打包.log'),('init-approved.log','初始化.log'),('render10.log','10-制作日志.log'),('render1112.log','11和12-制作日志.log')]:shutil.copy2(BUILD/key,out/name)
for x in tests:print(x['code'],x['seconds'],x['frames'],x['original_sha256'],flush=True)
for x in voices:print(x['role'],x['seconds'],x['asr'],flush=True)
print(index,wt,flush=True)