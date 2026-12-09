"""Compose original narrative cues from article and scene timing using CC0 recordings."""
from pathlib import Path
import hashlib,json,random,sys
KIT=Path(__file__).resolve().parent; ROOT=KIT.parent
for p in (ROOT/'work/revision-tools/pylib',KIT/'style-library/python',KIT/'style-library/Lemo-Opuscar'):
    if str(p) not in sys.path: sys.path.insert(0,str(p))
VERSION='science-score-2.0'
MODES={'major':[0,2,4,5,7,9,11],'dorian':[0,2,3,5,7,9,10],'minor':[0,2,3,5,7,8,10],'mixolydian':[0,2,4,5,7,9,10]}

def make_brief(plan,attempt=0,direction=None):
    from science_treatments import ask, arr, obj, TEXT
    phases=plan['scenes']; count=len(phases)
    fields=dict(theme=TEXT, title=TEXT, listeningCue=TEXT,wrongTone=TEXT, mode={'type':'string','enum':list(MODES)},tonic={'type':'integer','minimum':0,'maximum':11},
                bpm={'type':'integer','minimum':60,'maximum':118},meter={'type':'integer','enum':[3,4]},
                lead={'type':'string','enum':['vibraphone','harp','flute','clarinet','marimba','oboe','violins_pizz']},
                harmony={'type':'string','enum':['harp','marimba','cellos_pizz','violins_pizz','vibraphone']},
                bass={'type':'string','enum':['contrabass_pizz','cellos_pizz','bassoon']},
                motif=arr({'type':'integer','minimum':0,'maximum':7},4,4),rhythm=arr({'type':'number','minimum':0,'maximum':3.75},4,4),
                chord_degrees=arr({'type':'integer','minimum':0,'maximum':6},count,count),
                section_tempi=arr({'type':'integer','minimum':55,'maximum':125},count,count),phases=arr(TEXT,count,count))
    fields["phrases"]=arr(obj(dict(degrees=arr({"type":"integer","minimum":-4,"maximum":12},3,8),
        beats=arr({"type":"number","minimum":0,"maximum":15},3,8),
        dynamics={"type":"number","minimum":.20,"maximum":.60},
        answer_degree={"type":"integer","minimum":0,"maximum":6})),count,count)
    seed=int(hashlib.sha256((plan.get('source',plan['title'])+str(attempt)).encode()).hexdigest()[:7],16)
    direction=direction or {}
    animated_context=json.dumps(dict(reason=direction.get("reason"),
        changes=direction.get("axes"),revision=direction.get("review"),priorInstruments=direction.get("lastTimbre"), actions=(direction.get("board") or {}).get("actions",[])),ensure_ascii=False)
    brief=ask("你是纪录片配乐师，按真实文章与每段的动作设计室内乐配器。避免循环和固定和声。旋律有动机、应答与收束。",
              plan['title']+" "+plan.get('summary','')+json.dumps([{k:v for k,v in sc.items() if k in ('focus','lines','headline','visual')} for sc in phases],ensure_ascii=False)+
              " 画面转折："+animated_context[:1550]+f" 此为第{attempt+1}次创作，旋律节拍点rhythm从0起在小节内递增，提供每段调内和弦及微调速度。用英文各写一句描述期待的实际声音 listeningCue 以及与本篇相冲突的声音 wrongTone；给每段独立写一个3至8音的主题或应答，degrees与beats数量相同，beats以拍计并严格递增，短镜要留气口。",fields,seed,1450)
    brief['scene_actions']=[dict(focus=sc.get('focus',sc.get('headline','')),action=sc.get('visual',''),phase=ph) for sc,ph in zip(phases,brief['phases'])]
    return brief


def compose(ep,plan,timing,attempt=0):
    import numpy as np
    import soundfile as sf
    from core.audio import sampler as S
    ep=Path(ep); ep.mkdir(parents=True,exist_ok=True); duration=float(timing['duration']); scenes=timing['scenes']
    if not 0<duration<=3600 or not scenes: raise ValueError('无效时间轴')
    bp=ep/'配乐构思.json'
    dp=ep/'创作方向.json'
    direction=json.loads(dp.read_text('utf-8-sig')) if dp.is_file() else {}
    if bp.exists() and attempt==0 and not direction.get('attempt',0):
        brief=json.loads(bp.read_text('utf-8-sig'))
    elif attempt==1 and (ep/'配乐修订构思.json').is_file() and not direction.get('attempt',0):
        brief=json.loads((ep/'配乐修订构思.json').read_text('utf-8-sig'))
    else:
        if attempt and (ep/'配乐听感核对.json').is_file():
            prior=json.loads((ep/'配乐听感核对.json').read_text('utf8'))
            direction=dict(direction,review=prior.get("reason"),lastTimbre=prior.get("timbre"))
        brief=make_brief(plan,attempt,direction)
    mode=brief['mode']; scale=MODES[mode]; tonic=int(brief['tonic']); bpm=float(brief['bpm']); meter=int(brief['meter']); beat=60/bpm
    if not 0<=tonic<=11 or not 50<=bpm<=140 or meter not in (3,4) or len(brief['motif'])<3: raise ValueError('配乐构思无效')
    lead=brief['lead']; harmony_inst=brief['harmony']; seed=int.from_bytes(hashlib.sha256(json.dumps([brief,timing],ensure_ascii=False,sort_keys=True).encode()).digest()[:4],'big'); S.seed(seed)
    events=[]; melody=[]; harmony=[]; sections=[]; motif=brief['motif']; rhythm=brief['rhythm']; actions=brief.get('scene_actions',[])
    def pitch(degree,octave=4): return (octave+1)*12+tonic+scale[degree%7]+12*(degree//7)
    for i,sc in enumerate(scenes):
        start=float(sc['start']); end=float(sc.get('end',start+sc.get('duration',0)))
        if not 0<=start<end<=duration+.05: raise ValueError('场景时间越界')
        phase='conflict' if i<len(scenes)/3 else 'resolve' if i>=2*len(scenes)/3 else 'examine'; degree=int(brief['chord_degrees'][i]); beat=60/float(brief['section_tempi'][i]); triad=[pitch(degree+j,3) for j in (0,2,4)]; harmony.append(triad)
        for j,n in enumerate(triad): events.append((start+.05+j*.09,harmony_inst,n,min(2,max(.2,end-start-.1)),.28,-.3))
        # Let the section landing and the bass answer the printed or routed movement.
        bass=brief['bass']
        events.append((start+.03,bass,pitch(degree,2),min(1.5*beat,end-start-.03),.36,-.12))
        pulse=start+meter*beat
        while pulse<end-.4:
            events.append((pulse,bass,pitch(degree+(4 if int((pulse-start)/beat)%2 else 0),2),min(.8*beat,end-pulse-.05),.24,-.12))
            pulse+=meter*beat
        phrase=[]
        authored=brief.get("phrases",[])
        if authored:
            line=authored[i]
            degrees=line["degrees"];beats=line["beats"]
            if len(degrees)!=len(beats) or not degrees or any(b<=a for a,b in zip(beats,beats[1:])):
                from science_history import RepeatError
                raise RepeatError("乐句的音符与位置未能逐一对齐","music")
            beat_unit=min(beat,max(.06,(end-start-.30)/(beats[-1]+1)))
            positions=[start+.09+p*beat_unit for p in beats]
            for j,(step,on) in enumerate(zip(degrees,positions)):
                off=positions[j+1] if j+1<len(positions) else min(end-.06,on+beat_unit*1.4)
                length=min(max(.08,(off-on)*.75),end-on-.025)
                if length<=.05:continue
                note=pitch(step,4)
                velocity=float(line["dynamics"])*(.93 if j%2 else 1.)
                events.append((on,lead,note,length,velocity,.25))
                item=dict(time=round(on,3),pitch=note,duration=round(length,3),instrument=lead)
                melody.append(item);phrase.append(item)
            if end-start>2:
                answer=[pitch(line["answer_degree"]+d,3) for d in (0,2,4)]
                for j,n in enumerate(answer):
                    on=start+(end-start)*.60+j*.07
                    events.append((on,harmony_inst,n,min(1.2,max(.12,end-on-.04)),.19,-.24))
        t=end if authored else start+.25
        j=0
        while t<end-.25:
            # Answering phrase reverses the initial contour; final note resolves to tonic.
            idx=j%len(motif); step=motif[idx] if i%2==0 else motif[-1-idx]; note=pitch(step+(degree if phase!='resolve' else 0),4)
            if i==len(scenes)-1 and t+beat*1.5>=end: note=pitch(0,4)
            length=min(beat*(.55 if phase=='conflict' else .9),end-t-.05)
            if length>.1:
                events.append((t,lead,note,length,.42 if j==0 else .34,.3)); item={'time':round(t,3),'pitch':note,'duration':round(length,3),'instrument':lead};melody.append(item);phrase.append(item)
            gap=(rhythm[(idx+1)%len(rhythm)]-rhythm[idx]) if idx+1<len(rhythm) else meter-rhythm[-1]; t+=beat*max(.4,gap); j+=1
        sections.append({'start':start,'end':end,'phase':brief['phases'][i],'bpm':brief['section_tempi'][i],'action':actions[i] if i<len(actions) else {},'chord':triad,'phrase':phrase})
    audio=S.render(events,dur=duration); peak=float(np.max(np.abs(audio)))
    if peak<.0001: raise ValueError('采样演奏静音')
    audio*=min(.65/peak,1); fade=min(int(.3*S.SR),len(audio)//2);audio[:fade]*=np.linspace(0,1,fade)[:,None];audio[-fade:]*=np.linspace(1,0,fade)[:,None]
    sf.write(str(ep/'music.wav'),audio,S.SR,subtype='PCM_16')
    idx=KIT/'style-library/Lemo-Opuscar/core/audio/instruments/index.json'; license_file=idx.parent/'vcsl/LICENSE'
    record={'version':VERSION,'theme':brief['theme'],'title':brief['title'],'attempt':attempt,'brief':brief,'key':f'{["C","C#","D","Eb","E","F","F#","G","Ab","A","Bb","B"][tonic]} {mode}','sections':sections,'score':{'melody':melody,'harmony':harmony,'timbre':[lead,harmony_inst,bass]},'source':{'library':'Versilian Community Sample Library / VS Chamber Orchestra: Community Edition','license':'CC0 1.0','license_file':str(license_file),'index_sha256':hashlib.sha256(idx.read_bytes()).hexdigest(),'credits':S.credits([lead,harmony_inst,bass]),'sampler':str(KIT/'style-library/Lemo-Opuscar/core/audio/sampler.py')},'evaluation':{'peak':peak,'status':'音频已生成，主题审查见配乐听感核对.json，实际画面与历史配乐比对见创作复核.json'}}
    (ep/'配乐创作.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');return {'path':str(ep/'music.wav'),**record}
