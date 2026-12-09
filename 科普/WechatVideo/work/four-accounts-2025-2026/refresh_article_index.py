"""Lightweight, locked incremental refresh of the existing article index."""
import hashlib,json,msvcrt,os,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'文章目录.html';STATE=ROOT/'文章目录.输入签名.json'
MANIFEST=ROOT.parents[1]/'outputs/公众号系列/2025-2026/四个新公众号按发布时间/成片顺序.json'
PLAYLIST=MANIFEST.parent/'按顺序播放.m3u8'
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def signature():
    paths={Path(__file__).resolve(),ROOT/'queue.json',ROOT/'production-feed/sources.json',ROOT/'generate_article_index.py',MANIFEST,PLAYLIST}
    for c in ('xiaoma','kankan','analysis','baixiaomiao'):
        base=ROOT/'sources'/c;paths.add(base/'articles.json');idx=base/'public-index'
        for rel in ('amz123.json','amz520.json','articles.json','amz123-column/archive.json','amz520-column/archive.json','column-archive.json'):
            paths.add(idx/rel)
        for sub in ('cli-editions','cli-references'):
            paths.update((idx/sub).glob('*.json'))
    for parent in ('episodes','batch-projects','staging'):
        for d in (ROOT/parent).glob('*'):
            if d.is_dir():
                for n in ('plan.json','验收.json','成片人工验收.json','批量机器核验.json','修订中','成片.mp4','成片.srt','口播稿.md'):
                    paths.add(d/n)
    try:
        for item in read(ROOT/'queue.json').get('articles',[]):
            if item.get('body_path'):paths.add(Path(item['body_path']))
    except (OSError,ValueError,TypeError):pass
    try:
        for item in read(ROOT/'production-feed/sources.json').get('articles',[]):
            for version in [item.get('selected') or {},*(item.get('alternatives') or [])]:
                if version.get('path'):paths.add(Path(version['path']))
    except (OSError,ValueError,TypeError):pass
    h=hashlib.sha256()
    for p in sorted(paths,key=str):
        try:st=p.stat();line=f'{p}\0{st.st_size}\0{st.st_mtime_ns}\n'
        except OSError:line=f'{p}\0missing\n'
        h.update(line.encode('utf8'))
    return h.hexdigest()
def main():
    lock=(ROOT/'.article-index-refresh.lock').open('a+b');lock.seek(0,2)
    if not lock.tell():lock.write(b'0');lock.flush()
    for i in range(300):
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1);break
        except OSError:
            if i==299:raise RuntimeError('文章目录刷新锁等待超时')
            time.sleep(.1)
    try:
        before=signature()
        try:old=read(STATE)
        except (OSError,ValueError,TypeError):old={}
        try:st=OUT.stat();output_stamp=[st.st_size,st.st_mtime_ns]
        except OSError:output_stamp=None
        if OUT.is_file() and old.get('signature')==before and old.get('output_stamp')==output_stamp:
            print(json.dumps({'status':'unchanged','path':str(OUT)},ensure_ascii=False));return
        env=dict(os.environ,PYTHONUTF8='1',PYTHONIOENCODING='utf8')
        stable=False
        for attempt in range(3):
            before=signature()
            result=subprocess.run([sys.executable,str(ROOT/'generate_article_index.py')],env=env,check=False,capture_output=True,text=True,encoding='utf8')
            if result.returncode:raise RuntimeError('目录生成失败：'+result.stderr[-2000:])
            generated=json.loads(result.stdout.strip().splitlines()[-1]);after=signature()
            if before==after:stable=True;break
        st=OUT.stat();output_stamp=[st.st_size,st.st_mtime_ns]
        obj={'signature':after if stable else None,'output_stamp':output_stamp};tmp=None
        try:
            with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=ROOT,prefix='.index-signature-',suffix='.tmp',delete=False) as f:
                tmp=Path(f.name);json.dump(obj,f);f.write('\n');f.flush();os.fsync(f.fileno())
            os.replace(tmp,STATE)
        finally:
            if tmp:tmp.unlink(missing_ok=True)
        print(json.dumps({'status':generated.get('refresh','updated'),'stable':stable,'path':str(OUT),'counts':generated},ensure_ascii=False))
    finally:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1);lock.close()
if __name__=='__main__':main()
