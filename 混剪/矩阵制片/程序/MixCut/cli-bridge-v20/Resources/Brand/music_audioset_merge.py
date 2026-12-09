"""Reconcile already measured windows with the independent AudioSet results."""
import json,os
from pathlib import Path
from runtime_root import runtime_root
from music_full_vocal_worker import classify
review=runtime_root()/'内容生产数据/配乐库/全曲人声复核.json'
source=Path(os.environ.get('MIXCUT_AUDIOSET_REVIEW',str(runtime_root()/'内容生产数据/配乐库/AudioSet独立复核.json')))
def main():
 if not review.is_file() or not source.is_file():return
 data=json.loads(review.read_text('utf8')); ast=json.loads(source.read_text('utf8')).get('tracks',{})
 for row in data.get('tracks',[]):
  evidence=ast.get(row['sha256'])
  if not evidence:continue
  status,matched,reason=classify(row['all_windows'],row['asr'],evidence)
  row.update(status=status,reason=reason,windows=matched if status=='确认唱歌' else row['all_windows'],audioset_source=str(source),audioset_windows=len(evidence.get('windows',[])))
 from music_manual_review import apply_manual_review
 data['tracks']=[apply_manual_review(row) for row in data.get('tracks',[])]
 tmp=review.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8');os.replace(tmp,review)
if __name__=='__main__':main()
