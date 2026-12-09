"""Transcribe with the packaged optional Whisper tool from any Unicode Windows path."""
import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

BUNDLE=Path(__file__).resolve().parents[4]


def main():
    parser=argparse.ArgumentParser(description='用随包 Whisper large-v3-turbo 生成 TXT 和 SRT。')
    parser.add_argument('input',type=Path)
    parser.add_argument('--output-prefix',type=Path,help='输出文件名前缀，默认放在输入所在目录')
    parser.add_argument('--replace',action='store_true',help='覆盖已有同名转录输出')
    args=parser.parse_args()
    source=args.input.resolve(strict=True)
    prefix=(args.output_prefix or source.with_name(source.stem+'.whisper')).resolve()
    output=[Path(str(prefix)+suffix) for suffix in ('.txt','.srt')]
    if not args.replace and any(p.exists() for p in output):
        parser.error('已有转录文件。请换输出前缀，或加 --replace 更新它。')
    prefix.parent.mkdir(parents=True,exist_ok=True)
    binary=BUNDLE/'runtime/MixCut/bin'
    # This whisper.cpp executable reads its arguments through the Windows
    # narrow-argv entry point. Pass only ASCII paths, resolved from Unicode cwd.
    with tempfile.TemporaryDirectory(dir=BUNDLE,prefix='whisper-job-') as tmp:
        scratch=Path(tmp)
        relative=Path(scratch.name)
        subprocess.run([binary/'ffmpeg.exe','-nostdin','-v','error','-i',source,
            '-map','0:a:0','-ac','1','-ar','16000','-c:a','pcm_s16le',scratch/'input.wav'],check=True)
        subprocess.run([binary/'whisper-cli.exe','-m','runtime/mixcut-store/whisper-models/ggml-large-v3-turbo.bin',
            '-ng','-t','2','-l','zh','-f',str(relative/'input.wav'),'-otxt','-osrt',
            '-of',str(relative/'result')],cwd=BUNDLE,check=True)
        for suffix in ('.txt','.srt'):
            f=scratch/('result'+suffix)
            if not f.is_file() or not f.stat().st_size:
                raise RuntimeError('没有产生有效转录文件：'+str(f))
        for target in output:
            with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as out:
                tmp_out=Path(out.name)
                try:
                    with (scratch/('result'+target.suffix)).open('rb') as src:
                        shutil.copyfileobj(src,out)
                except BaseException:
                    out.close()
                    tmp_out.unlink(missing_ok=True)
                    raise
            try:
                os.replace(tmp_out,target)
            finally:
                tmp_out.unlink(missing_ok=True)
            print(target,flush=True)


if __name__=='__main__':
    main()
