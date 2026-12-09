"""Shorten quiet intervals in the dialogue while keeping the recorded syllables intact."""
from material import series_rules


def rule_for(plan):
    sound = series_rules['声音']
    for rule in (sound.get('口播停顿修订'), sound['口播停顿']):
        first = rule['分账号起始序号'].get(plan.get('account')) if rule else None
        if first is not None and int(plan['number']) >= first:
            return rule
    return None


def quiet_spans(signal, rate, gate_db, *, protect_soft_speech=False):
    import numpy as np
    hop = round(rate * .01)
    count = len(signal) // hop
    if not count:
        return []
    frames = signal[:count * hop].reshape(count, hop)
    limit = 10 ** (gate_db / 20)
    energy = np.mean(frames * frames, axis=1)
    quiet = (energy <= limit**2) & (np.max(np.abs(frames), axis=1) <= limit*3.16)
    if protect_soft_speech:
        # Preserve a sustained breath or soft syllable even 10 dB below the pause gate.
        soft = quiet & (energy > limit**2 * .1)
        edges = np.diff(np.r_[False,soft,False].astype(np.int8))
        for start,end in zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)):
            if end-start >= 6:
                quiet[start:end] = False
    transitions = np.diff(np.r_[False, quiet, False].astype(np.int8))
    return [(int(left)*hop, int(right)*hop) for left, right in
            zip(np.flatnonzero(transitions==1),np.flatnonzero(transitions==-1))]


def at_phrase_break(start, end, rate, times, phrase_onsets):
    # Alignment can place the next onset in the last part of a breath.
    left, right = start / rate, end / rate
    next_onsets = {at for at in phrase_onsets if left - .06 <= at <= right + .18}
    return bool(next_onsets) and not any(
        left + .12 < at < right - .12 and at not in next_onsets for at in times
    )


def compact(signal, rate, times, sentence_onsets, rule, phrase_onsets=()):
    import numpy as np
    edits = []
    pieces = []
    seams = []
    cursor = removed = 0
    mapped = times.copy()
    spans = quiet_spans(signal,rate,rule['近静音门限dBFS'],protect_soft_speech=True)
    if '断句复核门限dBFS' in rule:
        phrase_spans = [
            (start, end) for start, end in quiet_spans(signal, rate, rule['断句复核门限dBFS'])
            if end - start >= round(rule['处理起点秒'] * rate)
            and at_phrase_break(start, end, rate, times, phrase_onsets)
        ]
        # A breath can split the strict detector's gap into several pieces.
        # Use the whole reviewed break once, leaving both margins of the breath.
        spans = sorted(phrase_spans + [(a,b) for a,b in spans
                       if all(b <= start or a >= end for start,end in phrase_spans)])
    for start, end in spans:
        if start == 0 or end >= len(signal) - rate*.01 or end-start < round(rule['处理起点秒']*rate):
            continue
        sentence_stop = any(start/rate-.06 <= onset <= end/rate+.20 for onset in sentence_onsets)
        keep = round(rate * rule['句末保留秒' if sentence_stop else '句中保留秒'])
        if '断句复核门限dBFS' in rule:
            keep = min(keep, round(.70 * (end - start)))
        cut_start = start + keep//2
        cut_end = end - (keep - keep//2)
        if cut_end <= cut_start:
            continue
        pieces.append(signal[cursor:cut_start])
        seams.append(cut_start - removed)
        duration = cut_end - cut_start
        mapped -= np.clip(times - cut_start/rate, 0, duration/rate)
        edits.append(dict(start=round(start/rate,3),end=round(end/rate,3),kept=round(keep/rate,3),
                          removed=round(duration/rate,3)))
        removed += duration
        cursor = cut_end
    if not edits:
        return signal, times, []
    edited = np.concatenate([*pieces,signal[cursor:]])
    # The splice is inside the preserved quiet margins. A 3 ms ramp removes any DC step.
    n = max(1,round(rate*.003))
    fade = np.linspace(0,1,n,dtype=edited.dtype)
    for seam in seams:
        edited[seam-n:seam] *= fade[::-1]
        edited[seam:seam+n] *= fade
    return edited, mapped, edits
