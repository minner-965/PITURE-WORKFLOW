"""Factory music is supplied and approved through the local bgm directory."""
from runtime_paths import path as runtime_path
import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from store import ROOT, connect
from music_rotation import withdraw_music
RULES=ROOT/'WHFactory/project/work/wanwuhui_1125/制作规则.json'
LIBRARY=Path(os.environ.get('MIXCUT_DOUYIN_MUSIC_ROOT', str(runtime_path('media_library') / '配乐（抖音）')))
def _disabled(*args,**kwargs):
    raise ValueError('目前无法验证完整曲目及商业使用授权，搜索结果不能自动入库或进入轮换')
def search_music(keyword):
    """Search works as leads, never treat a work's audio as a licensed track."""
    from material_search import search_material
    result = search_material(keyword, '抖音')
    if result.get('error'):
        raise ValueError(result['error'])
    return [dict(item, status='待核实完整曲目及授权') for item in result.get('items', [])]


def _hash(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''): h.update(block)
    return h.hexdigest()


def _validate_proof(candidate):
    """A provider must substantiate both the master and the usage grant."""
    for key in ('title', 'author', 'source_url', 'audio_url', 'track_id', 'rights_url'):
        if not isinstance(candidate.get(key), str) or not candidate[key].strip():
            raise ValueError('缺少曲目来源或授权证据：'+key)
    for key in ('source_url', 'audio_url', 'rights_url'):
        u=urlsplit(candidate[key])
        if u.scheme != 'https' or not u.hostname or u.username or u.password:
            raise ValueError('来源或授权链接无效：'+key)
    if candidate.get('asset_kind') != 'complete_original_track' or candidate.get('commercial_use') is not True:
        raise ValueError('未证明完整原曲及商业使用权限')
    duration=candidate.get('duration_seconds')
    if not isinstance(duration,(int,float)) or isinstance(duration,bool) or not 30 <= duration <= 3600:
        raise ValueError('原曲时长无效或过短')
    return float(duration)


def _audit(path, sha):
    """Use existing whole-track analysis and independent vocal review."""
    from runtime_root import runtime_root
    root=runtime_root(); audit=root/'内容生产数据'/'配乐库'
    analysis=LIBRARY/'音频分析.json'
    python=Path(str(runtime_path('studio_python')))
    env=dict(os.environ, MIXCUT_MUSIC_ROOT=str(LIBRARY), MIXCUT_MUSIC_ANALYSIS=str(analysis),
             PYTHONPATH=str(runtime_path('workspace') / '万物荟/WWHP/tools/studio-packages'))
    subprocess.run([str(python),str(Path(__file__).with_name('music_analyze.py'))],env=env,check=True,timeout=1800,capture_output=True)
    rows=json.loads(analysis.read_text('utf8')).get('tracks',[])
    row=next((x for x in rows if x.get('sha256')==sha and x.get('decoded')),None)
    if not row or row.get('vocal')=='疑似人声': raise ValueError('音频未通过解码或采样人声检查')
    if any(s.get('speech',float('-inf')) >= s.get('instrumental',float('inf')) for s in row.get('sample_scores',[])):
        raise ValueError('采样检测到疑似讲话')
    feat=row.get('full_track_features') or {}
    if feat.get('seconds',0)<30 or feat.get('rms_dbfs',-100)<-45 or feat.get('rms_dbfs',0)>-2:
        raise ValueError('音频时长或电平未通过检查')
    review=audit/'全曲人声复核.json'
    try: reviews=json.loads(review.read_text('utf8')).get('tracks',[])
    except (OSError,ValueError): reviews=[]
    vocal=next((x for x in reviews if x.get('sha256')==sha),None)
    if not vocal:
        # Existing worker audits this isolated candidate directory in the background.
        subprocess.Popen([str(python),str(Path(__file__).with_name('music_pipeline.py')),'--worker'],env=env,
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return {'status':'待全曲人声复核','analysis':row}
    if vocal.get('status')!='全曲复核未确认唱歌': raise ValueError('全曲人声检查未通过或仍不确定')
    return {'status':'已批准','analysis':row,'vocal_review':vocal}


def import_candidate(candidate, *unused):
    """Download a separately identified master; approval requires audio evidence."""
    if not isinstance(candidate,dict): return _disabled()
    expected=_validate_proof(candidate)
    from downloads import copy_media
    from benchmarks import probe
    LIBRARY.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=LIBRARY) as tmp:
        part=Path(tmp)/'track.m4a'
        copy_media(candidate['audio_url'],part,candidate['source_url'])
        duration,kinds=probe(part)
        if 'audio' not in kinds or 'video' in kinds or abs(duration-expected)>max(2,expected*.03):
            raise ValueError('下载内容不是完整音频原曲')
        digest=_hash(part); target=LIBRARY/(digest+'.m4a')
        if not target.exists(): os.replace(part,target)
    receipt={'sha256':digest,'file':str(target),'source':{k:v for k,v in candidate.items() if k!='audio_url'},
             'actual_seconds':duration,'status':'待审核'}
    side=LIBRARY/(digest+'.json')
    side.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf8')
    try: receipt.update(_audit(target,digest))
    except Exception as exc:
        receipt.update(status='未通过',reason=str(exc))
        side.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf8')
        raise
    side.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf8')
    return receipt


def approve_candidate(sha256):
    side=LIBRARY/(sha256+'.json'); receipt=json.loads(side.read_text('utf8'))
    path=LIBRARY/(sha256+'.m4a')
    if _hash(path)!=sha256: raise ValueError('曲目内容已变化')
    receipt.update(_audit(path,sha256))
    side.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf8')
    return receipt


def auto_supplement(keyword, *, provider=None, excluded=()):
    """Search leads, record metadata; release only separately evidenced masters."""
    from downloads import upstream
    LIBRARY.mkdir(parents=True,exist_ok=True)
    for side in sorted(LIBRARY.glob('*.json')):
        try:
            receipt=json.loads(side.read_text('utf8'))
            if receipt.get('status')=='待全曲人声复核': receipt=approve_candidate(receipt['sha256'])
            track=LIBRARY/(receipt.get('sha256','')+'.m4a')
            if receipt.get('status')=='已批准' and track.is_file() and _hash(track)==receipt['sha256'] and str(track) not in excluded and track.name not in excluded:
                return track
        except (OSError,ValueError,KeyError,subprocess.SubprocessError): continue
    if provider is not None:
        for candidate in provider(keyword):
            try:
                receipt=import_candidate(candidate)
                track=Path(receipt['file'])
                if receipt['status']=='已批准' and str(track) not in excluded and track.name not in excluded:
                    return track
            except (ValueError,OSError,subprocess.SubprocessError): continue
        raise ValueError('来源没有提供通过审核的完整授权原曲')
    leads=search_music(keyword or '企业宣传 纯音乐')
    audit=[]
    for item in leads[:5]:
        try:
            detail=upstream('抖音',item['url'],item['id'])
            music=detail.get('music') or {}
            audit.append({'work_url':item['url'],'music':{k:v for k,v in music.items() if k!='play_urls'},
                          'status':'待核实完整原曲及商业授权'})
        except (ValueError,OSError,KeyError) as exc:
            audit.append({'work_url':item.get('url'),'status':'获取失败','reason':str(exc)})
            if any(word in str(exc) for word in ('验证','验证码','登录','verify_check')):
                (LIBRARY/'搜索记录.json').write_text(json.dumps({'keyword':keyword,'items':audit},ensure_ascii=False,indent=2),encoding='utf8')
                raise ValueError(str(exc)) from exc
    (LIBRARY/'搜索记录.json').write_text(json.dumps({'keyword':keyword,'items':audit},ensure_ascii=False,indent=2),encoding='utf8')
    raise ValueError('没有找到具备完整原曲和商业授权证据且通过音质审核的配乐')


import_video_candidate=_disabled

def main():
    p=argparse.ArgumentParser(description='撤回工厂配乐');p.add_argument('track');p.add_argument('--reason',required=True);a=p.parse_args()
    db=connect()
    try: print(json.dumps(withdraw_music(db,a.track,a.reason),ensure_ascii=False,indent=2))
    finally: db.close()
if __name__=='__main__':main()
