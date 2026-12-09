from pathlib import Path
import json
import numpy as np
from scipy.io import wavfile
from scipy import signal

here = Path(__file__).resolve().parent

def analyse(file):
    sr,pcm = wavfile.read(file)
    x = pcm.astype(np.float64)/32768
    delta = np.abs(np.diff(x))
    peak4 = np.abs(signal.resample_poly(x,4,1)).max()
    frame = sr//100
    env = (x[:len(x)//frame*frame].reshape(-1,frame)**2).mean(1)**.5
    voice = np.flatnonzero(env > max(.003, .04*np.percentile(env,80)))
    after = len(x)/sr - (voice[-1]+1)/100
    prev = x[:-1]
    flat = (np.diff(x) == 0) & (abs(prev) > .5)
    spans = np.flatnonzero(np.diff(np.r_[False,flat,False])).reshape((-1,2))
    artifacts = np.abs(x[1:-1] - (x[:-2]+x[2:])/2)
    if not file.with_suffix('.asr.json').is_file():return
    trace = json.loads(file.with_suffix('.asr.json').read_text('utf8'))
    return dict(file=file.name, heard=trace['text'], seconds=round(len(x)/sr,3),true_peak=round(20*np.log10(peak4),2),
                fullscale_count=int((np.abs(x)>=32766/32768).sum()), flat_runs_above_half=int(sum(b-a>=2 for a,b in spans)),
                max_jump=round(float(delta.max()),4),max_impulse=round(float(artifacts.max()),4),
                end_residual=round(float(abs(x[-1])),5), last_activity=round(float((voice[-1]+1)/100),2),tail=round(after,3),
                max_asr_gap=round(float(np.diff(trace['timestamps']).max(initial=0)),2))

results=[row for file in sorted(here.glob('close-*.wav')) if (row:=analyse(file))]
(here/'inspection.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),'utf8')
for row in results: print(json.dumps(row,ensure_ascii=False))
