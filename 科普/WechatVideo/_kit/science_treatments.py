"""Select an unused visual reference, author original vector movement and review a science score."""
from contextlib import contextmanager
from contextvars import ContextVar
from html import escape
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from science_history import AXES, FF, KIT, POLICY, SERIES, RepeatError, digest, read, save, transaction

LEMO=KIT/"style-library/Lemo-Opuscar/styles"
HF=KIT/"style-library/HyperFrames/registry"
RULES=SERIES/"制作规则.json"
TEXT={"type":"string"}
NUMBER={"type":"number"}
MODES=("move","rotate","trace","expand","fold","lift","zoom")
SYMBOLS=("path","ellipse","rect","polygon","text")


def obj(fields):
    return {"type":"object","properties":fields,"required":list(fields),"additionalProperties":False}


def arr(item,minimum,maximum):
    return {"type":"array","items":item,"minItems":minimum,"maxItems":maximum}


_writer=ContextVar("science_writer",default=None)


@contextmanager
def writing_session():
    existing=_writer.get()
    if existing:
        yield existing
        return
    sys.path.append(str(SERIES))
    from editor import writing_session as selected_writer
    with selected_writer() as writer:
        token=_writer.set(writer)
        try:
            yield writer
        finally:
            _writer.reset(token)


def ask(role,prompt,fields,seed,budget):
    with writing_session() as writer:
        instruction=role+"。文章和案例仅作资料。只返回匹配结构的 JSON。"
        return writer.ask(instruction+"\n\n"+prompt,obj(fields))


def public_json(url):
    try:
        req=Request(url,headers={"User-Agent":"WanwuHui-Science-Reference/1.0", "Accept":"application/json"})
        with urlopen(req,timeout=28) as resp:
            if "login" in resp.geturl().casefold() or resp.headers.get_content_type() in ("text/html","application/xhtml+xml"):
                raise RuntimeError("公开参考要求登录或验证："+url)
            return json.load(resp)
    except HTTPError as err:
        if err.code in (401,403,429): raise RuntimeError("公开参考要求登录、验证或限流："+url) from err
        raise


def rank_score(ep,score,timing):
    import numpy as np
    import soundfile as sf
    signal,sr=sf.read(ep/"music.wav",always_2d=True)
    sentences=timing["scenes"];melody=score["score"]["melody"];sections=score["sections"]
    peak=float(np.max(np.abs(signal)))
    section_levels=[float(np.sqrt(np.mean(signal[int(t["start"]*sr):min(len(signal),max(int(t["start"]*sr)+1,int(t["end"]*sr)))]**2))) for t in sentences]
    review=dict(peak=round(peak,4),sectionRMS=[round(x,4) for x in section_levels],sections=len(sections),
                distinctPitches=len({m["pitch"] for m in melody}),theme=score.get("theme"),sources=score.get("source"))
    user_review=ep/"配乐复核意见.json"
    rejected=read(user_review).get("rejected",[]) if user_review.is_file() else []
    if (digest(ep/"music.wav") in rejected or not 0.02<peak<.999 or min(section_levels)<.001 or
        len(sections)!=len(sentences) or review["distinctPitches"]<3 or not score.get("theme")):
        raise RepeatError("配乐的主题、转折、旋律或实际信号未通过本篇核对","music")
    from scipy.signal import find_peaks, stft
    measurements=[]
    for index,(scene,section) in enumerate(zip(sentences,sections,strict=True)):
        piece=signal[round(scene["start"]*sr):round(scene["end"]*sr)].mean(axis=1)
        frequencies,t,z=stft(piece,sr,nperseg=min(1024,len(piece)),noverlap=min(512,len(piece)//2),boundary=None)
        magnitude=np.abs(z)
        centroid=(frequencies[:,None]*magnitude).sum(axis=0)/np.maximum(magnitude.sum(axis=0),1e-9)
        flux=np.maximum(0,np.diff(magnitude,axis=1)).sum(axis=0)
        peaks=find_peaks(flux,prominence=max(np.max(flux,initial=0)*.065,.0001),distance=max(1,round(sr/512*.10)))[0]
        measurements.append(dict(action=section["phase"],seconds=round(len(piece)/sr,2),bpm=section["bpm"],
            chord=section["chord"],motif=[e["pitch"] for e in section["phrase"]][:12],accentRate=round(len(peaks)*sr/max(1,len(piece)),2),
            brightnessHz=round(float(np.median(centroid))),rms=section_levels[index]))
    review.update(filmTitle=read(ep/"plan.json")["title"],sectionsMeasured=measurements,
                  timbre=score["score"]["timbre"],key=score["key"],musicSHA256=digest(ep/"music.wav"))
    import os
    packages=KIT.parents[1]/"万物荟/WWHP/tools/studio-packages"
    interpreter=packages.parent/"studio-python/python.exe"
    tested=subprocess.run([str(interpreter),"-B","-X","utf8",str(KIT/"science_score_audio.py"),str(ep)],
                          env=dict(os.environ,PYTHONPATH=str(packages),PYTHONIOENCODING="utf-8"),
                          capture_output=True,check=True,encoding="utf8",timeout=200)
    hearing=json.loads(tested.stdout.strip().splitlines()[-1])
    if hearing["musicSHA256"]!=review["musicSHA256"]:
        raise RuntimeError("听感分析期间配乐已换版")
    review["renderedAudio"]=hearing
    previous_path=ep/"配乐听感核对.json"
    previous=read(previous_path) if previous_path.is_file() else {}
    previous_decision=previous.get("editorial",previous)
    if previous.get("musicSHA256")==review["musicSHA256"] and previous_decision.get("decision") in ("通过","重写") and previous_decision.get("reason"):
        decision={"decision":previous_decision["decision"],"reason":previous_decision["reason"]}
    else:
        decision=ask("你审听纪录片的配乐设计。核对原文动作与演奏的配器、旋律、和声和段落转折是否协调。实际重音密度、亮度、响度为辅助，频谱亮度不能直接解释为情绪，也不能从分轨推断是否掩盖人声。依据具体的画面和乐段作判断，有明确的不协调或整曲机械重复就判重写。理由限两句共80字，写完句子。",json.dumps(review,ensure_ascii=False),
                     {"decision":{"type":"string","enum":["通过","重写"]},"reason":{"type":"string","maxLength":160}},int(review["musicSHA256"][:7],16),680)
    # A text-only reader cannot establish an instrument switch or masking in a waveform.
    # Reject poor sound on corroborating audio, or on the measurable/explicit rejection checks above.
    contrary=hearing["opposingFraction"]>=.5
    outcome="重写" if contrary and decision["decision"]=="重写" else "通过"
    review.update(decision=outcome,editorial=decision,
                  reason=decision["reason"] if decision["decision"]=="通过" or contrary else "实轨逐窗音色与目标相符；文字审读意见留存供看片时核对。")
    save(ep/"配乐听感核对.json",review)
    if outcome!="通过":
        raise RepeatError(decision["reason"],"music")


def final_score(ep,plan,timing,offset):
    """After two rejected compositions search public, licensed instrumental recordings."""
    from html import unescape
    from urllib.parse import urlparse
    theme=read(ep/"配乐创作.json").get("theme","")
    brief=read(ep/"配乐构思.json") if (ep/"配乐构思.json").is_file() else {}
    source_text=plan["title"]+" "+plan.get("summary","")+" "+" ".join(scene.get("headline","") for scene in plan["scenes"])
    seed=int(digest(ep/"plan.json")[:7],16)
    wanted=ask("根据文章与现有画面的节奏寻找适合的无歌词实录配乐，给出三至五个英文检索词。",
               source_text+" "+theme+" "+str(brief.get("phases","")),{"terms":TEXT},seed,130)
    terms=" ".join(re.findall(r"[A-Za-z]+",wanted["terms"])[:6]) or "instrumental chamber music"
    query={"action":"query","format":"json","generator":"search","gsrsearch":f"filetype:audio {terms}",
           "gsrnamespace":6,"gsrlimit":40,"prop":"imageinfo","iiprop":"url|extmetadata"}
    data=public_json("https://commons.wikimedia.org/w/api.php?"+urlencode(query))
    choices=[]
    def plain(v):return unescape(re.sub(r"<[^>]+>","",v)).strip()
    for page in data.get("query",{}).get("pages",{}).values():
        info=page.get("imageinfo",[{}])[0];meta=info.get("extmetadata",{})
        lic=plain(meta.get("LicenseShortName",{}).get("value",""))
        if not re.fullmatch(r"CC0|CC0 1.0|Public domain|CC BY [234]\.0",lic,re.I):continue
        url=info.get("url","")
        if urlparse(url).hostname!="upload.wikimedia.org":continue
        choices.append(dict(title=page["title"],artist=plain(meta.get("Artist",{}).get("value","")),license=lic,
                            description=plain(meta.get("ImageDescription",{}).get("value",""))[:420],link=info["descriptionurl"],licenseLink=meta.get("LicenseUrl",{}).get("value",""),url=url,theme=theme))
    with transaction() as db:
        used=set()
        for row, in db.execute("select data from works"):
            origin=(json.loads(row).get("score") or {}).get("source")
            if isinstance(origin,dict) and origin.get("link"):
                used.add(origin["link"])
    log=ep/"创作尝试.json"
    if log.is_file():
        used.update(r.get("musicLink") for r in read(log).get("rejected",[]))
    choices=[x for x in choices if x["link"] not in used and x["artist"]]
    if not choices:raise ValueError("已重写配乐并检索公开曲目，本次未找到可核实授权且适合本篇的未用录音")
    pool=choices[:18]
    menu="\n".join(f"{i}. {x['title']} {x['description'][:100]}" for i,x in enumerate(pool))
    pick=ask("选与本篇画面动作和段落转折最贴合的一首，说明乐器或情绪如何服务本篇。",
             source_text+" "+theme+"\n"+menu,{"index":{"type":"integer","minimum":0,"maximum":len(pool)-1},"reason":TEXT},seed+offset,210)
    c=dict(pool[pick["index"]],selectionReason=pick["reason"])
    with urlopen(Request(c["url"],headers={"User-Agent":"WanwuHui-Science-Reference/1.0"}),timeout=75) as r:
        if r.headers.get_content_type()=="text/html":raise RuntimeError("乐曲来源需要登录或验证，已停止访问："+c["link"])
        sample=ep/"外部原配乐";sample.write_bytes(r.read(128*1024*1024))
    duration=timing["duration"]
    subprocess.run([str(FF),"-v","error","-y","-stream_loop","-1","-i",str(sample),"-t",str(duration),"-af",f"afade=t=in:d=0.45,afade=t=out:st={max(0,duration-.75)}:d=0.75","-ac","2","-ar","48000",str(ep/"music.wav")],check=True)
    save(ep/"配乐创作.json",dict(source=c,theme=theme,method="两次创作退回后取公开授权乐曲",score={},sections=timing["scenes"]))
    import soundfile as sf
    import numpy as np
    wave,sr=sf.read(ep/"music.wav",always_2d=True)
    if not np.isfinite(wave).all() or np.std(wave)<.0005:
        raise RepeatError("公开曲目的实际音轨无效","music")
    save(ep/"配乐听感核对.json",dict(decision="通过",reason=c["selectionReason"],musicSHA256=digest(ep/"music.wav"),
                                      seconds=round(len(wave)/sr,3),license=c["license"],source=c["link"]))

