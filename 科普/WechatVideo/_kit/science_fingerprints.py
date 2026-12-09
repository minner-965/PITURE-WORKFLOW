"""Temporal visual fingerprints for science-video review; not a semantic verdict."""
import json
import subprocess
from pathlib import Path

import numpy as np


def fingerprint(video, ffmpeg='ffmpeg', ffprobe='ffprobe', samples=40):
    video = Path(video)
    probe = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', str(video)], capture_output=True, check=True)
    duration = float(json.loads(probe.stdout)['format']['duration'])
    if duration <= 0 or samples < 10:
        raise ValueError('Invalid video duration or sample count')
    fps = samples / duration
    proc = subprocess.run([ffmpeg, '-v', 'error', '-i', str(video), '-vf', f'fps={fps:.9f},scale=32:32:flags=area,format=gray', '-frames:v', str(samples), '-f', 'rawvideo', '-'], capture_output=True, check=True)
    raw = np.frombuffer(proc.stdout, dtype=np.uint8)
    if raw.size % 1024 or raw.size < 10240:
        raise ValueError('Insufficient decoded frames')
    frames = raw.reshape(-1, 32, 32).astype(np.float32) / 255
    # Per-frame contrast normalization makes uniform color/brightness changes less influential.
    mean = frames.mean(axis=(1, 2), keepdims=True)
    std = frames.std(axis=(1, 2), keepdims=True)
    norm = np.clip((frames - mean) / np.maximum(std, .05), -3, 3)
    low = norm.reshape(len(norm), 8, 4, 8, 4).mean(axis=(2, 4))
    gx = np.abs(np.diff(frames, axis=2, append=frames[:, :, -1:]))
    gy = np.abs(np.diff(frames, axis=1, append=frames[:, -1:, :]))
    edges = (gx + gy).reshape(len(norm), 8, 4, 8, 4).mean(axis=(2, 4))
    motion = np.abs(np.diff(low, axis=0, prepend=low[:1])).mean(axis=(1, 2))
    transitions = np.argsort(motion)[-min(5, len(motion)):].tolist()
    return {'version': 1, 'duration': duration, 'frames': len(norm), 'low': np.round(low, 3).tolist(), 'edges': np.round(edges, 3).tolist(), 'motion': np.round(motion, 3).tolist(), 'transition_indices': sorted(map(int, transitions)), 'dimensions': {'opening': [0, max(1, len(norm)//10)], 'main': [len(norm)//10, len(norm)*8//10], 'information': 'edge spatial sequence', 'transitions': sorted(map(int, transitions)), 'ending': [len(norm)*9//10, len(norm)]}}


def compare(a, b):
    """Return measurements for human review; never declare semantic uniqueness."""
    def sample(values, n=40):
        x = np.asarray(values, dtype=float)
        return x[np.linspace(0, len(x)-1, n).astype(int)]
    x, y = sample(a['low']), sample(b['low'])
    ex, ey = sample(a['edges']), sample(b['edges'])
    mx, my = sample(a['motion']), sample(b['motion'])
    def distance(u, v): return round(float(np.mean(np.abs(u-v))), 4)
    return {'opening': distance(x[:4], y[:4]), 'main': distance(x[4:32], y[4:32]), 'information_edges': distance(ex, ey), 'transitions_motion': distance(mx, my), 'ending': distance(x[-4:], y[-4:]), 'requires_human_review': True}


def audio(path, ffmpeg='ffmpeg', mode='auto'):
 p=subprocess.run([ffmpeg,'-v','error','-i',str(path),'-vn','-ac','2','-ar','11025','-f','f32le','-'],capture_output=True,check=True)
 x=np.frombuffer(p.stdout,dtype='<f4').reshape(-1,2); side=(x[:,0]-x[:,1])/2
 mono=x.mean(axis=1); signal=side if mode == 'side' or (mode == 'auto' and np.std(side)>0.001) else mono
 n=2048; hop=1024; frames=np.lib.stride_tricks.sliding_window_view(signal,n)[::hop]; spec=np.abs(np.fft.rfft(frames*np.hanning(n),axis=1)); freq=np.fft.rfftfreq(n,1/11025); valid=freq>55
 pitches=np.zeros(len(freq),int); pitches[valid]=np.rint(69+12*np.log2(freq[valid]/440)).astype(int)
 chroma=np.zeros((len(spec),12))
 for k in range(12): chroma[:,k]=spec[:,valid & (pitches%12==k)].sum(axis=1)
 chroma/=np.maximum(chroma.sum(axis=1,keepdims=True),1e-9)
 melody=np.argmax(chroma,axis=1); intervals=(np.diff(melody)+6)%12-6
 bins=np.array_split(spec,16,axis=1); timbre=[float(np.mean(b)) for b in bins]; scale=sum(timbre) or 1
 return {'duration_seconds':len(signal)/11025, 'source':'侧声道' if signal is side else '混合单声道','limitation':'侧声道仍可能含旁白且丢失居中音乐；单声道无法分离旁白，特征仅供人工复核。','chroma_mean':np.round(chroma.mean(axis=0),5).tolist(),'chroma_sequence':np.round(chroma[::max(1,len(chroma)//120)],4).tolist(),'melody_interval_hist':np.histogram(intervals,bins=np.arange(-6,8))[0].tolist(),'timbre':np.round(np.array(timbre)/scale,5).tolist()}
