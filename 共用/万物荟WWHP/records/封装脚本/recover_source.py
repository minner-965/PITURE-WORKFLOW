from pathlib import Path
from gather import BUILD,KIT
import shutil,sys,hashlib,subprocess,json
sys.path.insert(0,str(KIT/'scripts'))
from where import read_json,write_json,sha
srcrow=next(x for x in read_json(BUILD/'recycle-targets.json') if Path(x['original']).name=='11月25日.mp3')
src=Path(srcrow['real']); dest=KIT/'history/早期原附件/11月25日.mp3';dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dest)
assert sha(src)==sha(dest); probe=json.loads(subprocess.check_output([KIT/'tools/MixCut/bin/ffprobe.exe','-v','error','-show_entries','stream=codec_name,sample_rate,channels:format=duration','-of','json',str(dest)],text=True))
assert probe['streams'][0]['codec_name']=='mp3'
info=dict(original_attachment=srcrow['original'],archived_file=dest.relative_to(KIT).as_posix(),recovery='在原电脑当前用户的回收站找到该原始附件，逐字节校对后复制到历史资料。',sha256=sha(dest),bytes=dest.stat().st_size,media=probe,current_voice='现行杨平使用双11版 9524645c；该文件只作为旧稿历史附件。')
d=read_json(KIT/'records/旧路径与缺件.json');d['missing_attachments']=[];d['recovered_attachments']=[info];write_json(KIT/'records/旧路径与缺件.json',d)
r=read_json(KIT/'context/附件路径对照.json');r=[v for v in r if v[0]!=srcrow['original']];r.append([srcrow['original'],info['archived_file']]);write_json(KIT/'context/附件路径对照.json',r)
print(info['bytes'],info['sha256'],probe['format']['duration'],flush=True)