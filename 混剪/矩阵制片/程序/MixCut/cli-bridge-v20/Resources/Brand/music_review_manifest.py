"""Make an honest, SHA-keyed status list; separated vocals are not proof of singing."""
from runtime_paths import path as runtime_path
import hashlib,json,os,sqlite3
from pathlib import Path
from runtime_root import runtime_root
from music_profile import build_profiles

library=Path(os.environ.get('MIXCUT_MUSIC_ROOT',str(runtime_path('bgm'))))
analysis=Path(os.environ.get('MIXCUT_MUSIC_ANALYSIS',str(runtime_root()/'内容生产数据/配乐库/bgm音频分析.json')))
audit=Path(os.environ.get('MIXCUT_DEMUCS_AUDIT',str(runtime_root()/'内容生产数据/配乐库/全曲分轨')))
review=Path(os.environ.get('MIXCUT_MUSIC_FULL_REVIEW',str(runtime_root()/'内容生产数据/配乐库/全曲人声复核.json')))
mood_path=Path(os.environ.get('MIXCUT_MUSIC_MOOD',str(runtime_root()/'内容生产数据/配乐库/全曲情绪分析.json')))
output=Path(os.environ.get('MIXCUT_MUSIC_MANIFEST',str(runtime_path('workspace') / '矩阵制片/内容生产数据/验收样例/第6步-硬胶囊换平台/配乐/全曲核查清单.md')))
def read(p):
 try:return json.loads(p.read_text('utf-8-sig'))
 except (OSError,ValueError):return {}
def main():
 rows={r['sha256']:r for r in read(analysis).get('tracks',[])}
 from music_manual_review import apply_manual_review
 reviews={r['sha256']:apply_manual_review(r) for r in read(review).get('tracks',[])}
 moods={r['sha256']:r for r in read(mood_path).get('tracks',[])}
 profiles=build_profiles(list(rows.values()),list(moods.values()))
 rules=read(Path(str(runtime_path('workspace') / 'WHFactory/project/work/wanwuhui_1125/制作规则.json')))
 withdrawn={x:'规则中撤回' for x in rules.get('music',{}).get('withdrawn_tracks',[])}
 database=Path(os.environ.get('MIXCUT_CONTENT_DATA',str(runtime_path('workspace') / '矩阵制片/内容生产数据')))/'content.sqlite3'
 if database.is_file():
  try:
   with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:withdrawn.update(dict(db.execute('SELECT track,reason FROM music_withdrawn')))
  except sqlite3.Error:pass
 counts={}
 for r in profiles.values():
  mood=r['label'];counts[mood]=counts.get(mood,0)+1
 lines=['# 配乐全曲核查清单','','分离输出不等于唱歌证据；待核项不能视为已确认无唱歌。情绪为 CLAP 全曲逐窗相似度，不是概率。','', '全曲情绪首位统计：'+'；'.join(f'{k} {v} 首' for k,v in sorted(counts.items()))+f'；已分析 {len(moods)} 首','','| 曲目 | 全曲分析 | 分离及人声核查 | 选择状态及原因 |','|---|---|---|---|']
 for p in sorted(library.iterdir()):
  if p.suffix.lower() not in ('.mp3','.m4a'):continue
  sha=hashlib.sha256(p.read_bytes()).hexdigest(); feature=rows.get(sha,{}).get('full_track_features',{})
  mood=moods.get(sha,{})
  profile=profiles.get(sha,{})
  f=f"相对画像 {profile.get('label','待分析')}（{profile.get('evidence_strength','待分析')}，差 {profile.get('margin','—')}）；CLAP {mood.get('scores','待分析')}；BPM {feature.get('bpm_estimate','—')}；瞬态/秒 {feature.get('transients_per_second','—')}；亮度 {feature.get('quarter_centroid_hz','—')}；动态比 {feature.get('dynamic_ratio_90_10','—')}；音级 {feature.get('chroma_energy','—')}"
  d=audit/sha; state='分离完成' if (d/'done.json').exists() else ('分离失败' if (d/'error.txt').exists() else '分离待完成')
  review_row=reviews.get(sha,{});status=review_row.get('status','待核')
  verified=status=='确认唱歌' and any(isinstance(w.get('start_seconds'),(int,float)) and isinstance(w.get('end_seconds'),(int,float)) and w['end_seconds']>w['start_seconds'] and w.get('evidence') for w in review_row.get('windows',[]))
  withdrawn_reason=withdrawn.get(p.name) or withdrawn.get(str(p))
  selection=('停用：'+withdrawn_reason if withdrawn_reason else ('停用：确认唱歌并有时间窗证据' if verified else ('启用：'+review_row.get('reason','尚无全曲核查，待核'))))
  lines.append(f'| [{p.name}](<{p.as_posix()}>) | {f} | {state}；{status} | {selection} |')
 output.parent.mkdir(parents=True,exist_ok=True);output.write_text('\n'.join(lines)+'\n',encoding='utf8')
 print('manifest entries:',len(lines)-8)
if __name__=='__main__':main()
