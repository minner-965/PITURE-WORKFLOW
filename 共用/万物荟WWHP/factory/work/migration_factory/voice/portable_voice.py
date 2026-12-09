"""Factory voice entry: use the authoritative registered voices only."""
import argparse, shutil, sys
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, 'F:/codex/矩阵制片/content')
from render import Speech
from store import configured_voices

def main():
    p=argparse.ArgumentParser()
    p.add_argument('action', choices=('prepare','verify','start','status','stop','speak','desktop'))
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--port',type=int,default=43917)
    p.add_argument('--voice',choices=('zhenzhen','yangping'))
    p.add_argument('--text-file',type=Path)
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    if args.action not in ('prepare','verify','speak'):
        raise RuntimeError('旧角色服务不再作为工厂配音入口，请使用音色登记和共享合成接口')
    with ExitStack() as stack:
        speech=Speech(stack)
        for name in ('杨平','真真'):
            identity=speech.voice_identity(name)
            if args.action != 'speak': print(name,identity)
        if args.action=='speak':
            if not args.text_file or not args.output: raise ValueError('speak 需要 --text-file 和 --output')
            line=args.text_file.read_text(encoding='utf-8-sig').strip()
            if not line: raise ValueError('空文案')
            if args.output.exists(): raise FileExistsError(args.output)
            args.output.parent.mkdir(parents=True,exist_ok=True)
            voice = {'zhenzhen':'真真', 'yangping':'杨平'}.get(args.voice) if args.voice else configured_voices()[0]
            if voice not in configured_voices(): raise ValueError('音色未在 MixCut 设置中启用')
            audio=speech.record(voice,line)
            shutil.copy2(audio,args.output)
            print(args.output)

if __name__=='__main__': main()
