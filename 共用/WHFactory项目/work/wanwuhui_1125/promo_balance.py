"""Balance Yangping and the approved promotional bed from separate sources."""
import hashlib
import json
import math
from pathlib import Path
import subprocess

import numpy as np
from scipy.io import wavfile

from brief import FILMS, LIB, ROOT
from media_index import FF
from promo.remix import foreground_curve
from sound import RATE, analyse, save


def db(ratio):
    return 20 * math.log10(max(1e-12, ratio))


def rms(x):
    return math.sqrt(float(np.mean(np.square(x), dtype=np.float64)))


def read_wav(path):
    rate, samples = wavfile.read(path)
    if rate != RATE or samples.dtype != np.int16:
        raise ValueError(f'Expected 48 kHz PCM16 in {path}')
    return samples.astype(np.float64) / 32768


def common_gain(before, after):
    # The stereo-linked limiter uses the same gain for both channels. Recover its
    # gain from actual PCM and interpolate where PCM quantisation dominates.
    if before.shape != after.shape:
        raise ValueError(f'Master length mismatch: {before.shape} vs {after.shape}')
    power = np.einsum('ij,ij->i', before, before)
    active = np.flatnonzero(power > 1e-5)
    projection = np.einsum('ij,ij->i', before, after)
    gain = np.interp(np.arange(len(power)), active, projection[active] / power[active])
    error = rms(after - before * gain[:, None]) / rms(after)
    if db(error) > -57:
        raise ValueError(f'Master cannot be transparently split into stems: {db(error):.1f} dB')
    return gain


def master_stems(stage, voice, music, talking, rule, _balance_pass=0, _headroom_db=0, effects=None, _effect_pass=0):
    """Linked limiter, loudness gain, then verify the actual AAC true peak."""
    from sound import pcm
    stage=Path(stage);stage.mkdir(parents=True,exist_ok=True)
    effects=np.zeros_like(music) if effects is None else effects
    if effects.shape!=music.shape: raise ValueError('特效音分轨长度不符')
    combined=voice[:,None]+music+effects
    # Set programme headroom from integrated loudness before linked limiting;
    # do not scale the whole programme from its single largest peak.
    premaster=stage/'premaster-float.wav'
    subprocess.run([FF,'-nostdin','-v','error','-y','-f','f32le','-ar',str(RATE),'-ac','2','-i','pipe:0','-c:a','pcm_f32le',str(premaster)],input=combined.astype('<f4').tobytes(),check=True)
    premaster_loudness=analyse(premaster)
    pre_gain=10**(max(-24.,min(24.,-15.0-float(premaster_loudness['input_i'])))/20)
    prelimited=combined*pre_gain
    limited=stage/'limited.wav'
    ceiling=10**((float(rule['mix_peak_ceiling_dbfs'])-_headroom_db)/20)
    subprocess.run([FF,'-nostdin','-v','error','-y','-f','f32le','-ar',str(RATE),'-ac','2','-i','pipe:0','-af',f'alimiter=limit={ceiling:.7f}:attack=5:release=80:level=false:latency=1','-c:a','pcm_s16le',str(limited)],input=prelimited.astype('<f4').tobytes(),check=True)
    limited_audio=read_wav(limited);curve=common_gain(prelimited,limited_audio)*pre_gain
    limited_loudness=analyse(limited)
    master_gain=10**((-15.0-float(limited_loudness['input_i']))/20)
    for attempt in range(5):
        if np.max(np.abs(combined*curve[:,None]*master_gain))>=.999 or np.max(np.abs(voice*curve*master_gain))>=.999 or np.max(np.abs(music*curve[:,None]*master_gain))>=.999:
            if _headroom_db>=6:raise ValueError('响度定标将造成 PCM 削波')
            return master_stems(stage,voice,music,talking,rule,_balance_pass,_headroom_db+1,effects,_effect_pass)
        pcm(stage/'voice-master.wav',voice*curve*master_gain)
        pcm(stage/'music-master.wav',music*curve[:,None]*master_gain)
        pcm(stage/'effects-master.wav',effects*curve[:,None]*master_gain)
        v=read_wav(stage/'voice-master.wav');m=read_wav(stage/'music-master.wav')
        e=read_wav(stage/'effects-master.wav')
        pcm(stage/'mix.wav',v[:,None]+m+e)
        probe=stage/'mix-check-aac.m4a'
        subprocess.run([FF,'-nostdin','-v','error','-y','-i',str(stage/'mix.wav'),'-c:a','aac','-b:a','224k',str(probe)],check=True)
        measured=analyse(probe);peak=float(measured['input_tp'])
        if peak<=-1.7:break
        master_gain*=10**((-1.8-peak)/20)
    else:raise ValueError('AAC 真峰无法满足 -1.7 dBTP')
    music_present=rms(m)>1e-8
    margin=db(rms(v[talking])/max(rms(m[talking]),1e-12)) if music_present else None
    if music_present and abs(margin-float(rule['speaking_margin_target_db']))>.08 and _balance_pass<3:
        return master_stems(stage,voice,music*10**((margin-float(rule['speaking_margin_target_db']))/20),talking,rule,_balance_pass+1,_headroom_db,effects,_effect_pass)
    if music_present and abs(margin-float(rule['speaking_margin_target_db']))>float(rule['speaking_margin_tolerance_db']):raise ValueError('最终分轨说话音量差不合格')
    # QC uses absolute 100 ms windows, while events may start on 40 ms frames.
    # Inspect the actual post-limiter stems on that same grid and uniformly
    # attenuate the entire effects track if any audible speech window is close
    # to the 6 dB limit. Uniform scaling preserves each source waveform.
    local_gaps=[]
    for start in range(0,len(v)-4799,4800):
        vr=rms(v[start:start+4800]); er=rms(e[start:start+4800])
        if vr>.005 and er>1e-5:local_gaps.append(db(vr/er))
    min_gap=min(local_gaps) if local_gaps else None
    if min_gap is not None and min_gap < 9.0:
        if _effect_pass >= 4:raise ValueError('无法满足人声与特效音电平差')
        factor=10**((min_gap-10.0)/20)
        return master_stems(stage,voice,music,talking,rule,_balance_pass,_headroom_db,effects*factor,_effect_pass+1)
    rendered=read_wav(stage/'mix.wav'); residual=db(rms(rendered-(v[:,None]+m+e))/max(rms(rendered),1e-12))
    if residual>-80:raise ValueError('分轨加和残差过大')
    return dict(effect_min_local_gap_db=round(min_gap,2) if min_gap is not None else None,speaking_margin_db=round(margin,2) if margin is not None else None,speaking_margin_target_db=float(rule['speaking_margin_target_db']),speaking_margin_pass=True,pre_limiter_gain_db=round(db(pre_gain),2),master_gain_db=round(db(master_gain),2),aac_loudness=measured,stem_sum_residual_db=round(residual,2),voice_master=str(stage/'voice-master.wav'),music_master=str(stage/'music-master.wav'),effects_master=str(stage/'effects-master.wav'),effects_master_sha256=hashlib.file_digest(open(stage/'effects-master.wav','rb'),'sha256').hexdigest(),mix_master=str(stage/'mix.wav'),voice_master_sha256=hashlib.file_digest(open(stage/'voice-master.wav','rb'),'sha256').hexdigest(),music_master_sha256=hashlib.file_digest(open(stage/'music-master.wav','rb'),'sha256').hexdigest(),mix_master_sha256=hashlib.file_digest(open(stage/'mix.wav','rb'),'sha256').hexdigest(),active_definition='foreground_curve(narration)>0.65; 10ms')

def remix(code, stage, rules):
    music_rule = rules['music']
    reference = ROOT / 'promo' / code
    report = json.loads((reference / 'verification.json').read_text(encoding='utf-8'))
    music_file = Path(report['source'])
    # 归档复现：原分轨只能与交付凭证记录的原配乐一起使用。
    if not music_file.is_file():
        raise ValueError(f'{code}: 归档复现的原配乐不可用；新片请使用 MixCut')
    narration = ROOT / code / 'narration.wav'
    if hashlib.sha256(narration.read_bytes()).hexdigest() != report['voice_sha256']:
        raise ValueError(f'{code}: saved narration changed')
    voice = read_wav(narration)
    old_pcm = read_wav(reference / 'mix.wav')
    old_sum = np.fromfile(reference / 'sum.f32', '<f4').reshape(-1, 2).astype(np.float64)
    if len(voice) != RATE * FILMS[code]['seconds'] or old_sum.shape != (len(voice), 2):
        raise ValueError(f'{code}: stem durations do not match')
    # This dry reference and the archived sum precede ALL limiting and mastering.
    # Apply the previous master curve to each original stem, then rebalance once.
    dry_pre = voice * 10 ** ((-16.2 - float(analyse(narration)['input_i'])) / 20)
    old_curve = common_gain(old_sum, old_pcm)
    old_voice = dry_pre * old_curve
    old_bed = (old_sum - dry_pre[:, None]) * old_curve[:, None]
    talking = foreground_curve(voice) > .65
    voice = old_voice * 10 ** (music_rule['voice_delta_db'] / 20)
    bed = old_bed.copy()
    bed *= rms(voice[talking]) / (rms(bed[talking]) * 10**(music_rule['speaking_margin_target_db']/20))
    stats = master_stems(stage,voice,bed,talking,music_rule)
    stats.update(voice=rules['voice']['profile_name'],source_voice_sha256=report['voice_sha256'],music=str(music_file),music_start=report['source_start'],bpm=report['bpm'],new_margin_db=stats['speaking_margin_db'],wav_loudness=analyse(stage/'mix.wav'))
    save(stage / 'balance.json', stats)
    print('Mix',code,'speech above BGM',stats['new_margin_db'],flush=True)
    return stats
