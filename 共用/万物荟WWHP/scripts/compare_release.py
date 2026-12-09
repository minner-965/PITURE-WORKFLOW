"""Compare the chosen historical release with a new export, down to decoded streams."""
from pathlib import Path
import subprocess,json
from where import KIT,RUN,FF,FP,sha,read_json,environment
def compare(code,other=None):
    reference=next((r for r in read_json(KIT/'records/releases.json') if r['code']==code),None)
    if reference is None:raise ValueError(f'查不到编号 {code}')
    target=Path(other).resolve(strict=True) if other is not None else RUN/reference['path']
    source=KIT/reference['path']
    new_hash=sha(target);gold=sha(source)
    if gold!=reference['sha256']:raise RuntimeError('原件校验失败')
    if new_hash==gold:print(f'{code} MP4 逐字节一致：{gold}');return
    def probe(file):return json.loads(subprocess.check_output([FP,'-v','error','-show_entries','stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames,sample_rate,channels,duration','-of','json',file],env=environment()))['streams']
    def stream(file,kind):
        options=['-map','0:v:0','-an','-c:v','rawvideo','-threads:v','1','-pix_fmt','yuv420p'] if kind=='video' else ['-map','0:a:0','-vn','-c:a','pcm_s16le','-ar','48000','-ac','2']
        return subprocess.check_output([FF,'-v','error','-i',file,*options,'-f','hash','-hash','sha256','-'],env=environment(),text=True).strip()
    report={'原件':gold,'新件':new_hash,'原流信息':probe(source),'新流信息':probe(target),'解码一致':{k:stream(source,k)==stream(target,k) for k in ['video','audio']}}
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if report['原流信息']!=report['新流信息'] or not all(report['解码一致'].values()):raise SystemExit('音画或技术参数有变化，请复核人声、最后一字、字幕时点与首帧。')
