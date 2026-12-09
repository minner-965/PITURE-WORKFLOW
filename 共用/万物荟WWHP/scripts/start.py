"""万物荟项目迁移入口，Windows x64，使用同包依赖。"""
import argparse, hashlib, json, os, shutil, subprocess, sys, tempfile
from contextlib import nullcontext
from pathlib import Path
from where import KIT, RUN, WORK, PY, FF, FP, sha, read_json, write_json, environment, native
from prepare import setup
def execute(args,env=None,**kwargs):
    subprocess.run([str(a) for a in args],env=env or environment(),check=True,**kwargs)
def verify():
    from concurrent.futures import ThreadPoolExecutor
    from itertools import islice
    errors=[]; count=0; total=0; progress=20000
    def check(entry):
        path=native(KIT/entry['path'])
        try:
            return path.stat().st_size==entry['bytes'] and sha(path)==entry['sha256']
        except OSError:
            return False
    with (KIT/'MANIFEST.sha256.jsonl').open(encoding='utf8') as stream, ThreadPoolExecutor(max_workers=4) as pool:
        for batch in iter(lambda:list(islice(stream,96)),[]):
            rows=[json.loads(line) for line in batch]
            for row,ok in zip(rows,pool.map(check,rows)):
                count+=1;total+=row['bytes']
                if not ok:errors.append(row['path'])
            if count>=progress:
                print(f'已核对 {count:,} 项',flush=True);progress+=20000
    for directory in read_json(KIT/'EMPTY-DIRECTORIES.json'):
        if not native(KIT/directory).is_dir():errors.append(directory+'/')
    if errors:raise RuntimeError('校验失败：'+chr(10).join(errors[:100]))
    print(f'校验通过，{count:,} 个文件，{total:,} 字节。',flush=True)
def probe():
    import importlib.metadata,platform
    print(platform.platform(),sys.version,flush=True)
    for name in ['numpy','Pillow','scipy','pypinyin','sherpa-onnx']: print(name,importlib.metadata.version(name))
    for file in [FF,FP, KIT/'tools/whisper-models/ggml-large-v3-turbo.bin',KIT/'tools/q8/models/CosyVoice3-2512_Q8_0.gguf',KIT/'tools/q8/models/frontend-onnx/campplus.int8.onnx',KIT/'tools/q8/models/frontend-onnx/speech_tokenizer_v3.int8.onnx',KIT/'tools/sensevoice/model.int8.onnx',KIT/'tools/studio-python/python.exe']:
        if not file.is_file():raise FileNotFoundError(file)
    from contextlib import ExitStack
    sys.path.insert(0, str(KIT.parent.parent / '矩阵制片/content'))
    from render import Speech
    with ExitStack() as stack:
        speech=Speech(stack)
        for name in ('杨平','真真'): print(name, speech.voice_identity(name))
    expected=read_json(KIT/'records/reference.json')
    for entry in expected:
        if sha(KIT/entry['path'])!=entry['sha256']:raise ValueError(entry['path'])
        meta=json.loads(subprocess.check_output([FP,'-v','error','-show_streams','-of','json',str(KIT/entry['path'])],env=environment()))
        video=next(r for r in meta['streams'] if r['codec_type']=='video')
        if int(video['nb_frames'])!=entry['frames']:raise ValueError(f"片号 {entry['code']} 帧数不符")
    print('依赖、角色和成片基准通过。')
def safe_output(dst):
    dst=dst.resolve()
    if dst.exists(): raise FileExistsError(f'已有同名输出，请指定新文件名：{dst}')
    dst.parent.mkdir(parents=True,exist_ok=True)
    return dst
def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='cmd',required=True)
    for v in ('verify','init','doctor','index'):sub.add_parser(v)
    a=sub.add_parser('render');a.add_argument('codes',nargs='*',default=['10','11','12']);a.add_argument('--brand-preview',action='store_true');a.add_argument('--voice',choices=['真真','杨平'])
    a=sub.add_parser('record');a.add_argument('args',nargs=argparse.REMAINDER)
    a=sub.add_parser('speak');a.add_argument('voice',choices=['真真','杨平']);a.add_argument('textfile',type=Path);a.add_argument('output',type=Path);a.add_argument('--seed',type=int,default=42)
    a=sub.add_parser('transcribe');a.add_argument('input',type=Path);a.add_argument('outdir',type=Path)
    c=sub.add_parser('compare');c.add_argument('code');c.add_argument('file',nargs='?');
    a=sub.add_parser('baseline');a.add_argument('code');a.add_argument('output',type=Path)
    a=sub.add_parser('add');a.add_argument('spec',type=Path)
    a=sub.add_parser('legacy');a.add_argument('codes',nargs='*',choices=['01','02'],default=['01','02'])
    a=sub.add_parser('openings')
    args=p.parse_args()
    if args.cmd=='verify':return verify()
    if args.cmd=='compare':
        from compare_release import compare
        return compare(args.code,args.file)
    if args.cmd=='baseline':
        matches=[r for r in read_json(KIT/'records/releases.json') if r['code']==args.code]
        if not matches:raise SystemExit('没有对应的交付编号，参见 records/releases.json')
        src=KIT/matches[0]['path'];dest=safe_output(args.output)
        if sha(src)!=matches[0]['sha256']:raise ValueError(src)
        shutil.copy2(src,dest);print(dest);return
    if args.cmd=='transcribe':
        file=args.input.resolve(strict=True);dest=args.outdir.resolve()
        dest.mkdir(parents=True,exist_ok=True);prefix=dest/file.stem
        for ext in ('.txt','.srt','.json'):
            if Path(str(prefix)+ext).exists():raise FileExistsError(prefix)
        # This Windows build of whisper.cpp takes narrow argv. Give it ASCII
        # paths relative to KIT, even when the project or output name is Chinese.
        scratch_root = KIT / 'run'
        scratch_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='whisper-', dir=scratch_root) as job:
            scratch = Path(job)
            relative = scratch.relative_to(KIT)
            execute([FF, '-nostdin', '-v', 'error', '-i', file, '-vn', '-ar', '16000',
                     '-ac', '1', '-c:a', 'pcm_s16le', scratch / 'audio.wav'])
            execute([FF.with_name('whisper-cli.exe'), '-m', 'tools/whisper-models/ggml-large-v3-turbo.bin',
                     '-f', relative / 'audio.wav', '-l', 'zh', '-t', '4', '-otxt', '-osrt', '-oj',
                     '-of', relative / 'result'], cwd=KIT)
            # Stage on the destination volume. Windows rename rejects an existing
            # target, including one written by a concurrent transcription.
            with tempfile.TemporaryDirectory(dir=dest) as staging:
                outputs = []
                for ext in ('.txt', '.srt', '.json'):
                    staged = Path(staging) / ('result' + ext)
                    shutil.copyfile(scratch / staged.name, staged)
                    outputs.append((staged, Path(str(prefix) + ext)))
                published = []
                try:
                    for staged, target in outputs:
                        staged.rename(target)
                        published.append(target)
                except OSError:
                    for target in published:
                        target.unlink(missing_ok=True)
                    raise
        print(prefix);return
    if args.cmd=='speak':
        from contextlib import ExitStack
        sys.path.insert(0, str(KIT.parent.parent / '矩阵制片/content'))
        from render import Speech
        txt=args.textfile.resolve(strict=True)
        line=txt.read_text('utf-8-sig').strip()
        if not line:raise ValueError('空文案')
        dst=safe_output(args.output)
        with ExitStack() as stack:
            wav=Speech(stack).record(args.voice,line,seed=args.seed)
            shutil.copy2(wav,dst)
        print(dst);return
    if args.cmd=='doctor':return probe()
    setup()
    if args.cmd=='legacy':
        from legacy import recover
        return recover(args.codes)
    if args.cmd=='init':probe();print('工作副本',WORK);return
    if args.cmd=='add':
        from register import register
        return register(args.spec)
    if args.cmd=='openings':
        work=RUN/'openings-project'
        shutil.copytree(KIT/'project',work,dirs_exist_ok=True)
        for n in ['reference-sources.json','openings04-10.json']:
            file=work/'work'/n
            write_json(file,[[k,str(KIT/'inputs/generated'/Path(v).name)] for k,v in read_json(file)])
        for n in ['package.py','package04-10.py']:
            f=work/'work'/n
            f.write_text(f.read_text('utf-8-sig').replace('C:/Windows/Fonts/msyh.ttc', (KIT/'tools/fonts/msyh.ttc').as_posix()),'utf8')
            execute([PY,'-X','utf8',f],cwd=work)
        print(work/'outputs');return
    if args.cmd=='index':return execute([PY,'-X','utf8',WORK/'fresh_library.py'])
    if args.cmd=='record':
        from register import validate_company_ending
        config=read_json(WORK/'制作规则.json')
        sys.path.insert(0, str(KIT.parent.parent / '矩阵制片/content'))
        from store import configured_voices
        from render import Speech
        from contextlib import ExitStack
        with ExitStack() as stack:
            voice_id = Speech(stack).voice_identity(configured_voices()[0])
        from itertools import takewhile
        selected=list(takewhile(lambda x: not x.startswith('--'),args.args)) or config['zhenzhen_production']['episodes']
        for code in (str(v) for v in selected if str(v).isdigit() and int(v)>=13):
            spec=next((s for s in config['zhenzhen_production'].get('series',[]) if code in s['episodes']),config['zhenzhen_production'])
            script=read_json(WORK/spec['scripts'])[code]
            prior=WORK/'new'/code/('voice-' + hashlib.sha256(json.dumps(voice_id, sort_keys=True, ensure_ascii=False).encode('utf8')).hexdigest()[:16])/'raw.source.json'
            old_script=read_json(prior).get('script') if prior.exists() else None
            if old_script!=''.join(''.join(b) for b in script['blocks']):
                validate_company_ending(script)
        execute([PY,'-X','utf8',WORK/'new/record_zhenzhen.py',*args.args])
        return
    sys.path.insert(0, str(KIT.parent.parent / '矩阵制片/content'))
    from store import configured_voices
    if args.voice and args.voice not in configured_voices():
        raise ValueError('音色未在 MixCut 设置中启用')
    codes=args.codes or ['10','11','12']
    config=read_json(WORK/'制作规则.json')
    def new_voice_needed(code):
        if code not in config['zhenzhen_production']['episodes']:return True
        spec=next((s for s in config['zhenzhen_production'].get('series',[]) if code in s['episodes']),config['zhenzhen_production'])
        script=read_json(WORK/spec['scripts'])[code]
        from contextlib import ExitStack
        sys.path.insert(0, str(KIT.parent.parent / '矩阵制片/content'))
        from render import Speech
        with ExitStack() as stack:
            identity=Speech(stack).voice_identity(args.voice or configured_voices()[0])
        folder=WORK/'new'/code/('voice-' + hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode('utf8')).hexdigest()[:16])
        if not (folder/'raw.wav').exists() or not (folder/'raw.source.json').exists():return True
        src=read_json(folder/'raw.source.json')
        return (src.get('script')!=''.join(''.join(b) for b in script['blocks']) or src.get('identity')!=identity or src.get('sha256')!=sha(folder/'raw.wav'))
    if not args.brand_preview:
        from register import validate_company_ending
        for code in codes:
            if code.isdigit() and int(code)>=13 and new_voice_needed(code):
                spec=next((s for s in config['zhenzhen_production'].get('series',[]) if code in s['episodes']),config['zhenzhen_production'])
                validate_company_ending(read_json(WORK/spec['scripts'])[code])
    need=not args.brand_preview and any(new_voice_needed(c) for c in codes)
    flags=(['--brand-preview'] if args.brand_preview else [])+(['--voice',args.voice] if args.voice else [])
    with nullcontext(None) as url:
        env=environment()
        if url:env['WWHP_STUDIO_URL']=url
        execute([PY,'-X','utf8',WORK/'produce_final.py',*codes,*flags],env=env)
if __name__=='__main__':main()
