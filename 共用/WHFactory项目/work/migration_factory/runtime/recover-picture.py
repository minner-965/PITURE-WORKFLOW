"""Reassemble the preserved 01–03 original picture tracks and check their old hashes."""
import argparse
import json
import os
from pathlib import Path
import subprocess


def recover(project, bin_folder, destination, codes):
    work=project/'work/wanwuhui_1125'
    destination.mkdir(parents=True,exist_ok=True)
    for code in codes:
        folder=work/code
        saved=json.loads((work/'promo'/code/'verification.json').read_text('utf8'))
        final=destination/f'{code}-历史画面轨.mp4'
        temp=destination/f'{code}-assembling.tmp.mp4'
        ff=bin_folder/'ffmpeg.exe'
        subprocess.run([ff,'-nostdin','-v','error','-y','-f','concat','-safe','0',
                        '-i',folder/'shots.ffconcat','-map','0:v:0','-c:v','copy','-an',
                        '-movflags','+faststart',temp],check=True)
        digest=subprocess.check_output([ff,'-nostdin','-v','error','-i',temp,'-map','0:v:0',
                    '-c:v','copy','-f','hash','-hash','sha256','-'],encoding='utf8').strip()
        if digest!=saved['encoded_video_hash']:
            raise ValueError(f'{code}: {digest} differs from {saved["encoded_video_hash"]}')
        os.replace(temp,final)
        print(code,digest,final,flush=True)


if __name__=='__main__':
    root=Path(__file__).resolve().parents[4]
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('codes',nargs='*',default=['01','02','03'])
    parser.add_argument('--project',type=Path,default=root/'project')
    parser.add_argument('--bin',type=Path,default=root/'runtime/MixCut/bin')
    parser.add_argument('--output',type=Path,default=root/'project/outputs/历史画面复原')
    args=parser.parse_args()
    if not set(args.codes).issubset({'01','02','03'}):
        parser.error('支持 01、02、03')
    recover(args.project,args.bin,args.output,args.codes)
