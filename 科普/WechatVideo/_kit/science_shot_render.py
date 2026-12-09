import argparse, hashlib, json, os, shutil, subprocess, tempfile
from pathlib import Path

KIT=Path(__file__).resolve().parent
WORK=KIT.parent/'work'
HF=WORK/'hyperframes-tools/hyperframes.ps1'
REM=WORK/'account-series/remotion-studio'
MC=WORK/'customs-work-20261130/01/motion-canvas'
FF=WORK/'hyperframes-tools/ffmpeg/bin/ffmpeg.exe'
PROBE=WORK/'hyperframes-tools/ffmpeg/bin/ffprobe.exe'
POWERSHELL=shutil.which('pwsh') or 'powershell'

def run(cmd, **kwargs):
    print(' '.join(map(str,cmd)),flush=True)
    subprocess.run(list(map(str,cmd)),check=True,**kwargs)

def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()

def probe(p):
    return json.loads(subprocess.check_output([str(PROBE),'-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=width,height,nb_read_frames,r_frame_rate,pix_fmt,color_range,color_space,color_transfer,color_primaries','-of','json',str(p)]))['streams'][0]

def closure(ep):
    # Conservative source closure: include all episode inputs, excluding rendered outputs.
    base=ep/'directed'
    return {str(p.relative_to(ep)).replace('\\','/'):sha(p) for p in sorted(base.rglob('*')) if p.is_file() and 'shots' not in p.relative_to(base).parts and not any(x.startswith('.') for x in p.relative_to(base).parts)}

def copy_project(ep,target):
    directed=ep/'directed'
    shutil.copytree(directed,target/'directed',ignore=shutil.ignore_patterns('shots','__pycache__'),dirs_exist_ok=True)
    art=directed/'art'
    if art.exists(): shutil.copytree(art,target/'public',dirs_exist_ok=True)
    else: (target/'public').mkdir(exist_ok=True)

def version(engine):
    p={'HyperFrames':WORK/'hyperframes-tools/runtime/node_modules/hyperframes/package.json','Remotion':REM/'node_modules/remotion/package.json','Motion Canvas':MC/'node_modules/@motion-canvas/core/package.json'}[engine]
    d=json.loads(p.read_text(encoding='utf-8'));return {'name':d['name'],'version':d['version']}

def render(ep,shot):
    sid=shot['id'];engine=shot['engine']; frames=int(shot['frames'])
    if not sid or Path(sid).name!=sid or frames<1: raise ValueError('Invalid shot id or frames')
    if engine not in ('HyperFrames','Remotion','Motion Canvas'): raise ValueError('Unknown engine '+engine)
    src=(ep/shot['source']).resolve()
    if not src.is_relative_to(ep) or not src.exists(): raise ValueError('Invalid source: '+str(src))
    outdir=ep/'directed/shots';outdir.mkdir(parents=True,exist_ok=True)
    out=outdir/(sid+'.mp4');receipt=outdir/(sid+'.engine.json')
    inputs=closure(ep); fingerprint=hashlib.sha256(json.dumps([shot,inputs,version(engine),sha(Path(__file__)),sha(KIT/'science-shot-remotion.cjs')],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if out.exists() and receipt.exists():
        old=json.loads(receipt.read_text(encoding='utf-8'))
        if old.get('input_fingerprint')==fingerprint and old.get('sha256')==sha(out) and int(probe(out)['nb_read_frames'])==frames:
            print('Cached:',sid,flush=True);return out
    host={'HyperFrames':WORK/'hyperframes-tools','Remotion':REM,'Motion Canvas':MC}[engine]
    with tempfile.TemporaryDirectory(prefix='.science-shot-',dir=host) as td:
        tmp=Path(td);copy_project(ep,tmp)
        rel=src.relative_to(ep/'directed'); source=tmp/'directed'/rel
        raw=tmp/'raw.mp4'
        if engine=='Remotion':
            entry=tmp/'entry.jsx'; entry.write_text("import React from 'react';\nimport {registerRoot,Composition} from 'remotion';\nimport Shot from "+json.dumps('./directed/'+rel.as_posix())+";\nconst Root=()=> <Composition id=\"Shot\" component={Shot} durationInFrames={"+str(frames)+"} fps={30} width={1080} height={1920}/>;\nregisterRoot(Root);\n",encoding='utf-8')
            cmd=['node',KIT/'science-shot-remotion.cjs',entry,tmp/'public',raw]
        elif engine=='HyperFrames':
            project=source if source.is_dir() else source.parent
            art=tmp/'public';shutil.copytree(art,project/'public',dirs_exist_ok=True)
            cmd=[POWERSHELL,'-NoProfile','-File',HF,'render',project,'--quality','delivery','--sdr','--workers','2','-o',raw]
        else:
            # Vite project lives beneath the installed engine so Node resolves its packages.
            (tmp/'src').mkdir();scene=tmp/'src/scene.tsx';scene.write_text(source.read_text(encoding='utf-8'),encoding='utf-8')
            # Keep imports relative to original source directory by using a forwarding module.
            scene.write_text("export {default} from "+json.dumps('../directed/'+rel.as_posix())+";",encoding='utf-8')
            (tmp/'src/project.ts').write_text("import {makeProject} from '@motion-canvas/core'; import scene from './scene?scene'; export default makeProject({scenes:[scene]});",encoding='utf-8')
            meta={'version':0,'shared':{'background':None,'range':[0,None],'size':{'x':1080,'y':1920},'audioOffset':0},'preview':{'fps':30,'resolutionScale':1},'rendering':{'fps':30,'resolutionScale':1,'colorSpace':'srgb','exporter':{'name':'@motion-canvas/ffmpeg','options':{'fastStart':True,'includeAudio':False}}}}
            (tmp/'src/project.meta').write_text(json.dumps(meta),encoding='utf-8')
            shutil.copy(MC/'src/render-browser.ts',tmp/'src/render-browser.ts');shutil.copy(MC/'render.html',tmp/'render.html');shutil.copy(MC/'vite.config.js',tmp/'vite.config.js');shutil.copy(MC/'render.mjs',tmp/'render.mjs');shutil.copy(MC/'package.json',tmp/'package.json')
            cmd=['node',tmp/'render.mjs','--output',raw]
        run(cmd,cwd=tmp)
        actual=probe(raw)
        if int(actual['nb_read_frames'])<frames: raise RuntimeError(f'{sid}: engine produced {actual["nb_read_frames"]} frames, requires {frames}')
        # Use engine range and matrix tags when present; untagged YUV defaults to limited range and FFmpeg's 601 matrix. Browser source pixels use sRGB.
        source_range='full' if actual.get('color_range')=='pc' or actual.get('pix_fmt','').startswith('yuvj') else 'limited'
        source_matrix={'bt709':'709','bt470bg':'170m','smpte170m':'170m'}.get(actual.get('color_space'),'170m')
        source_transfer='709' if actual.get('color_transfer')=='bt709' else 'iec61966-2-1'
        filter_chain=f'zscale=matrixin={source_matrix}:transferin={source_transfer}:primariesin=709:rangein={source_range}:matrix=709:transfer=709:primaries=709:range=limited,format=yuv420p'
        part=out.with_suffix('.tmp.mp4')
        convert=[FF,'-y','-i',raw,'-an','-frames:v',frames,'-vf',filter_chain,'-r','30','-c:v','libx264','-crf','16','-preset','fast','-color_range','tv','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-movflags','+faststart',part]
        run(convert,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        info=probe(part)
        if int(info['nb_read_frames'])!=frames or info['width']!=1080 or info['height']!=1920: raise RuntimeError('Invalid rendered result '+str(info))
        os.replace(part,out)
        data={'engine':engine,'package':version(engine),'source':shot['source'],'inputs':inputs,'input_fingerprint':fingerprint,'sha256':sha(out),'frames':frames,'engine_video':actual,'actual_engine_frames':int(actual['nb_read_frames']),'command':list(map(str,cmd)),'conversion':list(map(str,convert)),'video':info}
        receipt.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    return out

def build_picture(ep,dest):
    ep=Path(ep).resolve();dest=Path(dest).resolve();shots=json.loads((ep/'visual-project.json').read_text(encoding='utf-8-sig'))['shots']
    files=[render(ep,s) for s in shots];dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.picture-',dir=dest.parent) as td:
        listing=Path(td)/'concat.txt';listing.write_text(''.join("file '"+str(p).replace('\\','/').replace("'","'\\''")+"'\n" for p in files),encoding='utf-8')
        tmp=Path(td)/'picture.mp4'
        # Concat rounds each MP4 duration to milliseconds. Snap presentation and
        # decoding timestamps to the 30-fps grid, preserving B-frame order.
        frame_clock = ('setts=pts=round(PTS*TB*30)/(30*TB)'
                       ':dts=round(DTS*TB*30)/(30*TB):duration=1/(30*TB)')
        run([FF,'-y','-f','concat','-safe','0','-i',listing,'-map','0:v:0',
             '-c','copy','-bsf:v',frame_clock,'-video_track_timescale','90000',
             '-movflags','+faststart',tmp],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        expected=sum(int(s['frames']) for s in shots);info=probe(tmp)
        if int(info['nb_read_frames'])!=expected: raise RuntimeError('Picture frame count mismatch')
        os.replace(tmp,dest)
    dest.with_suffix('.json').write_text(json.dumps({'frames':expected,'sha256':sha(dest),'shots':[{'id':s['id'],'sha256':sha(p)} for s,p in zip(shots,files)],'video':info},indent=2),encoding='utf-8')
    return dest

def main():
    p=argparse.ArgumentParser();p.add_argument('ep',type=Path);p.add_argument('--only',nargs='+');p.add_argument('--still');p.add_argument('--frame',type=int,default=0);p.add_argument('--output',type=Path);a=p.parse_args();ep=a.ep.resolve();shots=json.loads((ep/'visual-project.json').read_text(encoding='utf-8-sig'))['shots']
    selected=[s for s in shots if (not a.only or s['id'] in a.only) and (not a.still or s['id']==a.still)]
    if not selected or (a.only and set(a.only)!={s['id'] for s in selected}): raise ValueError('Unknown shot ID')
    if a.still and (not a.output or a.frame<0 or a.frame>=int(selected[0]['frames'])): raise ValueError('Still requires --output and valid --frame')
    for s in selected:
        out=render(ep,s)
        if a.still:
            a.output.parent.mkdir(parents=True,exist_ok=True);run([FF,'-y','-i',out,'-vf',f'select=eq(n\\,{a.frame})','-frames:v','1',a.output],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
if __name__=='__main__': main()
