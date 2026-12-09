"""Local pre-stage lane: source-backed draft/assets only, no audio or rendering."""
import argparse, json, os, time
from pathlib import Path
import batch, general_observation as general, local_worker

ROOT=Path(__file__).resolve().parent

def emit(event, **fields):
    print(json.dumps({'event':event,'pid':os.getpid(),**fields},ensure_ascii=False),flush=True)

def run_one(attempted):
    if (ROOT/'production-feed'/'pause-new-drafts').exists():
        emit('paused_new_drafts');return 'idle'
    feed={x['article_id']:x for x in batch.read(ROOT/'production-feed'/'sources.json')['articles']}
    guard=None; chosen=None
    try:
        with batch.lock():
            rows,_=batch.snapshot();protected,_=local_worker.protected_deliveries(rows)
            for x in rows:
                aid=x['id'];ep=Path(x['project'])
                if aid in attempted or aid in protected or aid not in feed or x['other'] or (ep/'plan.json').exists() or (ep/'修订中').exists():continue
                try:
                    item=local_worker.selected_item(x,feed[aid])
                    # Semantic judgement runs after releasing the shared
                    # selection lock; no lexical title gate blocks a source.
                    g=batch.episode_lock(ep);g.__enter__()
                except (ValueError,OSError,KeyError,TypeError):continue
                guard=g;chosen=(x,item,ep);attempted.add(aid);break
    except ValueError:
        emit('selection_busy');return 'busy'
    if not chosen:
        emit('no_candidate');return 'idle'
    x,item,ep=chosen
    try:
        general.compose(item);batch.preflight(ep,item)
        evidence=batch.read(ep/'batch-direction.json');plan=batch.read(ep/'plan.json')
        assets=[str(Path(sc['media']).resolve()) for sc in plan['scenes'] if sc.get('media')]
        if len(assets)<2 or not all(Path(f).is_file() for f in assets):raise ValueError('素材未完整落盘')
        row={'state':'machine_draft_preflight_passed','human_review':False,'film_produced':False,'article_id':x['id'],'source_kind':item.get('_source_kind','wechat'),'source_sha256':batch.digest(item['body_path']),'evidence_count':sum(e.get('kind')=='article' for e in evidence['sceneEvidence']),'asset_paths':assets}
        batch.write(ep/'前置准备.json',row)
        emit('prepared',id=x['id'],position=x['position_hint'],title=x['title'],project=str(ep),source_kind=row['source_kind'],film_produced=False)
        return 'prepared'
    except general.SemanticBusy as e:
        attempted.discard(x['id'])
        emit('waiting_writing_model',id=x['id'],reason=str(e));return 'waiting'
    except (ValueError,OSError,KeyError,TypeError) as e:
        emit('rejected',id=x['id'],reason=str(e));return 'rejected'
    finally:guard.__exit__(None,None,None)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--lane',type=int,choices=range(1,6),required=True);p.add_argument('--limit',type=int,default=1);a=p.parse_args()
    if a.limit<1 or a.limit>100:p.error('limit must be 1–100')
    # The same shared selection lock and per-article OS lock are used by the
    # render workers; no model, recorder, UI, remote service or delivery runs.
    attempted=set();success=0;rejections=0
    while success<a.limit and rejections<30:
        state=run_one(attempted)
        if state=='busy':time.sleep(1.2);continue
        if state=='waiting':time.sleep(60);continue
        if state=='idle':break
        if state=='prepared':success+=1
        else:rejections+=1
    emit('done',lane=a.lane,prepared=success,rejected=rejections)

if __name__=='__main__':main()
