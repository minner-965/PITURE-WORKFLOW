from html import escape
from pathlib import Path
import json
import shutil
import sys
scope=Path(__file__).resolve().parent
sys.path.insert(0,str(scope.parent/'chronicle'))
from production import make_audio,stamps
sys.path.insert(0,str(scope.parents[3]/'矩阵制片/content'))
from caption_display import display_captions

def compose(ep,metadata,groups,layouts,animation):
    if len(layouts)!=len(groups):
        raise ValueError('Unmatched scene layout')
    work=ep.parents[2]
    project=ep/'film'
    assets=project/'assets'
    assets.mkdir(parents=True,exist_ok=True)
    timing=make_audio(ep,groups,metadata['music'])
    total=timing['duration']
    scs=timing['scenes']
    release=work.parent/'outputs'/'公众号系列'/'2025-2026'/metadata['account']
    release.mkdir(parents=True,exist_ok=True)
    stem=f'{metadata["number"]:03}-{metadata["date"]}-{metadata["title"]}'
    shots=[];caps=[];srt=[]
    footage=''
    if metadata.get('includeFootage') or metadata.get('look') in ('factory-film','parcel-story'):
        from factory_film import clips, video_tags
        footage=video_tags(clips(ep,timing))
    sequences=[];subtitles=[]
    # Preserve timed screens and explicit line breaks before display-only cleanup.
    caption_parts=[]; caption_widths=[]
    for scene in scs:
        for cue in scene['captions']:
            raw=cue['text'].replace('Q十','Q10')
            for a,b in metadata.get('captionReplace',{}).items(): raw=raw.replace(a,b)
            split=metadata.get('captionBreaks',{}).get(raw)
            if split is not None and not 0<split<len(raw): raise ValueError('字幕断行超出句长：'+raw)
            parts=[raw[:split],raw[split:]] if split is not None else [raw]
            caption_widths.append(len(parts)); caption_parts.extend(parts)
    cleaned=display_captions(caption_parts); caption_rows=[]; index=0
    for width in caption_widths:
        caption_rows.append(cleaned[index:index+width]); index+=width
    caption_index=0
    for i,(sc,(layout,rubric,body)) in enumerate(zip(scs,layouts)):
        credit=metadata['credits'][i] if 'credits' in metadata else metadata['account']
        shots.append(f'<section class="clip {layout}" id="shot{i}" data-track-kind="graphics" data-track-index="0" data-start="{sc["start"]:.6f}" data-duration="{sc["duration"]:.6f}"><header><b>{metadata["series"]}</b></header><div class="rubric">{rubric}</div>{body}<footer><span>{escape(credit)}</span></footer></section>')
        start=round(sc['start']*30)
        cue=sc['captions'][min(1,len(sc['captions'])-1)]['start']
        sequences.append(dict(start=start,end=round((sc['start']+sc['duration'])*30),classes='clip '+layout,
                              body=shots[-1].split('>',1)[1][:-len('</section>')],emphasis=max(9,round(cue*30)-start)))
        for cue in sc['captions']:
            k=len(caps)+1
            parts=caption_rows[caption_index]; caption_index+=1
            text='\n'.join(parts)
            st,en=cue['start'],cue['end']
            tone=' bright' if i in metadata['lightCaptionScenes'] else ''
            caption=escape(parts[0]) if len(parts)==1 else '<span>'+escape(parts[0])+'<br>'+escape(parts[1])+'</span>'
            caps.append(f'<p class="clip cap{tone}" id="caption{k}" data-track-kind="captions" data-track-index="1" data-start="{st:.6f}" data-duration="{en-st:.6f}">{caption}</p>')
            subtitles.append(dict(start=round(st*30),end=round(en*30),classes='clip cap'+tone,body=caption))
            srt.append(f'{k}\n{stamps(st)} --> {stamps(en)}\n{text}\n')
    common=(scope/'series.css').read_text('utf8')
    theme=(ep/'film.css').read_text('utf8')
    if metadata.get('engine')=='Remotion':
        spec=dict(frames=round(total*30),css=common+theme,shots=sequences,captions=subtitles,look=metadata['look'])
        (ep/'render-spec.json').write_text(json.dumps(spec,ensure_ascii=False),'utf8')
    timeline=animation(scs)
    html=f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>{escape(metadata["title"])}</title><script src="assets/gsap.min.js"></script><style>{common}{theme}</style></head><body><main id="main" data-composition-id="main" data-width="1080" data-height="1920" data-fps="30" data-duration="{total:.6f}">{"".join(shots)}{footage}{"".join(caps)}<audio id="mix" class="clip" data-track-kind="audio" data-track-index="2" data-start="0" data-duration="{total:.6f}" src="assets/mix.wav"></audio></main><script>window.__timelines={{}};const tl=gsap.timeline({{paused:true}});{timeline}window.__timelines.main=tl;</script></body></html>'
    (project/'index.html').write_text(html,'utf8')
    staging=ep/'encode'
    staging.mkdir(exist_ok=True)
    (staging/(stem+'.srt')).write_text('\n'.join(srt),'utf-8-sig')
    shutil.copyfile(work/'wx-redesign/assets/gsap.min.js',assets/'gsap.min.js')
    shutil.copyfile(work/'wx-redesign/hyperframes.json',project/'hyperframes.json')
    (ep/'delivery.json').write_text(json.dumps({'file':str(release/(stem+'.mp4')),'duration':total,'openerVoiceEnd':scs[0]['voiceEnd'],'source':metadata['source']},ensure_ascii=False,indent=2),'utf8')
    print(f'{stem}  {total:.2f}s  opener {scs[0]["voiceEnd"]:.2f}s',flush=True)
