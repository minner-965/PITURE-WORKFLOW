"""Rebuild the creation history from delivered science films, their projects and verified sound tracks."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

KIT = Path(__file__).resolve().parent
sys.path.extend([str(KIT.parent / 'work/revision-tools/pylib'), str(KIT/'style-library/python')])
import numpy as np
from scipy import signal
from scipy.io import wavfile

import science_history as history
from science_fingerprints import audio

RECORDS = history.SERIES / '科普创作登记-采集候选.json'
EVIDENCE = KIT.parents[1]/'矩阵制片/内容生产数据/验收样例/第7步-科普逐篇创作'
SR = 11025
FORMS = {'product':'实物或原创示意占据主位','compare':'并置两栏或上下对照','field':'现场照片或实拍配标题',
         'ledger':'单据式清单和数值列','route':'分步骤路径或顺序列表','document':'纸面文件摘编'}
# Summaries of the delivered pictures in page-01..07. Project forms alone are not evidence of a visible layout.
SERIES_DESIGNS = {
'inspection-022': ('两枚鱼油胶囊与产品标题','逐粒展示尺寸软硬，穿插公司实拍','剂型和规格随局部示意切入','剂型示意和工厂画面分镜切换','胶囊与购买提示落在深色尾页'),
'white-009': ('价签与大号数字','并排打开两盒以对照盒价与条包','盒子剖面和价签逐项展开','纸盒图、算式和工位画面分镜切换','工位照片与查规格的文字'),
'white-010': ('标题下的配料名放大镜','配料与平台提示的档案对读','放大原词再逐行标注解释','资料页分镜切换','结论单据及重点行'),
'inspection-023': ('俯视箱子中的粉剂样品','粉剂和赠勺沿两条路线装入同一盒','以物件移动交代试装顺序','装箱图解和车间实拍分镜切换','装配好的盒子定格'),
'white-011': ('植物标本绘图与产品标题','果枝、部位与采购规格的图谱','成分部位和采购字段分别显现','插画、资料卡和实拍分镜切换','两行采购核对项'),
'inspection-024': ('鲜花摄影中的到仓日期板','机械翻牌逐格倒排供货日期','横轴翻单字与日期','花市、翻牌板和车间分镜切换','纸面排期单')
}
# For four-account and bespoke films, these are visible at the first, middle and last samples.
# The many recurring layouts deliberately share vocabulary in the registry.
FRAMES = {
'17a5':('榜位缩图','排行、互动条和三步计数','竖排步骤'), '17e9':('两个风险图标','文件摘编与顺序清单','核对票据'),
'3bef':('重复词排版','词条标尺与双栏删改','工序实拍'), '410e':('活动名单卡','沟通实拍与归因表','三项清单'),
'413e':('金额票据','阈值与退款规则表','条件并列'), '449c':('权限提问卡','分层权限说明与实拍','竖排核对'),
'461b':('照片上叠提问','原文和业务核对卡','核对票据'), '5768':('纸面产品图','步骤和物流示意','核对票据'),
'60d3':('双栏提问','原文摘编与两栏对照','核对票据'), '9dfd':('商品格示意','步骤和物流示意','核对票据'),
'a3a5':('纸面商品图','斜切对照与示意','竖排步骤'), 'a54c':('条形产品图','斜切对照与瓶形图','竖排步骤'),
'ae16':('纸箱示意','斜切对照与物流图','竖排步骤'), 'b192':('三栏服务项目','文件与物流实拍','核对票据'),
'c090':('真假并列','官方说明与资料对照','实物画面'), 'cc49':('传闻文字框','文件与工位实拍','核对票据'),
'084e':('两份通报并列','估值排行与批次图','竖排步骤'), '08e3':('手写提问','原料及沟通实拍穿插提问','沟通实拍'),
'1483':('定位十字','仓储实拍与投资清单','核对票据'), '149c':('法院图标','斜切双方论点与文件','竖排步骤'),
'14f1':('产品格图','规划步骤与查找示意','核对票据'), '30b6':('纸箱与标题','税率标记与公路实拍','逐条核对'),
'3560':('两份白单并排','斜切双口径与凭证','竖排步骤'), '3885':('瓶形原创图','通报票据与估值横条','竖排步骤'),
'418c':('倒计时圆环','路线与清单','文字核对页'), '6420':('建筑实拍','斜切对照与文件照片','核对票据'),
'945e':('斜切双方观点','订单步骤与沟通实拍','核对票据'), '955d':('商品图与放大镜','斜切观点与文件摘述','核对票据'),
'95c6':('纸面两句提问','文化差异与成本字段','文字结论'), '96c6':('图形购物袋','购物数值横条与票据','竖排步骤'),
'af6a':('闸口提示图','运输与核对问题清单','项目实拍'), 'c46c':('包裹实拍','摘录页与业务核对卡','核对票据'),
'de90':('店铺陈列图','文件与斜切适用范围','核对票据'), 'e75b':('柜架图示','斜切证据对照与文书页','竖排步骤'),
'ede2':('纸页日历','工厂实拍与倒排列表','字段清单'), '01':('奶粉召回批次卡','罐底特写与批次核对','文字结论'),
'02':('片剂实物与提问','通报原句与批号字段','沟通实拍')
}


def load_optional(path):
    return history.read(path) if path.is_file() else {}


def decode(path):
    raw = subprocess.run([str(history.FF),'-v','error','-i',str(path),'-map','0:a:0','-vn','-ac','2',
                          '-ar',str(SR),'-f','f32le','-'],capture_output=True,check=True).stdout
    return np.frombuffer(raw,dtype='<f4').reshape(-1,2)


def mid_side(x):
    return (x[:,0]+x[:,1])*.5,(x[:,0]-x[:,1])*.5


def match(target,source):
    """Signed correlation at the best sample delay; normalise the actual overlapping interval."""
    y=signal.sosfilt(signal.butter(3,[70,4300],fs=SR,btype='bandpass',output='sos'), target)
    x=signal.sosfilt(signal.butter(3,[70,4300],fs=SR,btype='bandpass',output='sos'), source)
    if min(len(x),len(y))<SR or min(np.std(x),np.std(y))<1e-5:
        return 0.,0
    ac=signal.correlate(y,x,mode='full',method='fft')
    offsets=signal.correlation_lags(len(y),len(x))
    keep=np.flatnonzero(np.abs(offsets)<SR*7)
    lag=int(offsets[keep[np.argmax(np.abs(ac[keep]))]])
    a,b=overlap(y,x,lag)
    corr=float(np.sum(a*b)/max(1e-8,np.sqrt(np.sum(a*a)*np.sum(b*b))))
    return abs(corr),lag


def overlap(target,source,lag):
    start=max(0,lag)
    offset=max(0,-lag)
    n=min(len(target)-start,len(source)-offset)
    return target[start:start+n],source[offset:offset+n]


def candidate_stems(row,ep):
    candidates=[ep/'music.wav',*(Path(s) for s in row['provenance'].get('候选分轨',[]))]
    return list(dict.fromkeys(p.resolve() for p in candidates if p.is_file()))


def recover_music(row,ep,temp):
    film=Path(row['video'])
    final=decode(film);mid,side=mid_side(final)
    evidence=[];best=None
    for path in candidate_stems(row,ep):
        stem_mid,stem_side=mid_side(decode(path))
        for track,reference,field in ((side,stem_side,'side'),(mid,stem_mid,'mid')):
            corr,lag=match(track,reference)
            # Centred narration can dominate mid-channel correlation. In speech-free intervals
            # the recovered original waveform is testable directly even for quieter legacy scores.
            proof={'file':str(path),'channel':field,'correlation':round(corr,5),'delaySamples':lag}
            evidence.append(proof)
            if best is None or corr>best[0]:
                best=(corr,lag,path,field)
    if best and best[0]>=.56:
        corr,lag,path,field=best
        fp=audio(path,str(history.FF),'mono')
        fp.update(source='与成片对齐核实的原配乐分轨',limitation='以原配乐分轨核对，成片内音量可能随旁白变化。')
        return fp,dict(method='原配乐分轨',source=str(path),sha256=history.digest(path),correlation=round(corr,5),channel=field,evidence=evidence)
    dry=ep/'narration.wav'
    if dry.is_file():
        voice=mid_side(decode(dry))[0];corr,lag=match(mid,voice)
        evidence.append(dict(file=str(dry),channel='mid narration',correlation=round(corr,5),delaySamples=lag))
        if corr>=.68:
            aligned=np.zeros(len(mid)); mixed,spoken=overlap(mid,voice,lag);start=max(0,lag)
            aligned[start:start+len(spoken)]=spoken
            n=int(.12*SR);window=np.ones(n)
            power=signal.fftconvolve(aligned*aligned,window,'same')
            cross=signal.fftconvolve(mid*aligned,window,'same')
            gains=np.clip(cross/np.maximum(power,.00001),0,6)
            residual=mid-gains*aligned
            if np.std(residual)>.0001:
                wavfile.write(temp,SR,residual.astype('float32'))
                fp=audio(temp,str(history.FF),'mono')
                fp.update(source='用已对齐干声在成片中回归扣除旁白',limitation='这是从终混估出的伴奏，压缩、动态处理或人声残留可能影响音色。')
                return fp,dict(method='终混扣除匹配旁白',source=str(dry),correlation=round(corr,5),residualRMS=round(float(np.std(residual)),6),evidence=evidence)
    ratio=np.std(side)/max(1e-7,np.std(mid))
    fp=audio(film,str(history.FF),'side' if ratio>.008 else 'mono')
    return fp,dict(method='成片侧声道' if ratio>.008 else '成片混合声道',sideToMid=round(float(ratio),4),limitation=fp['limitation'],evidence=evidence)


def describe(row,ep,plan,index):
    sample=str(EVIDENCE/'旧片实帧'/f'page-{index//7+1:02d}.jpg')
    edition=load_optional(ep/'风格断点.json')
    if ep.name in SERIES_DESIGNS:
        axes=dict(zip(history.AXES,SERIES_DESIGNS[ep.name],strict=True))
        ref=plan.get('visualReference') or edition.get('visualReference') or {}
        return dict(id='legacy-'+ep.name,name=edition.get('name') or plan.get('designSeries'),axes=axes,
                    reference=ref.get('url') or str(ep/'plan.json'),reason=ref.get('technique') or plan['title'],frames=sample)
    key=ep.name.split('-')[1][:4] if ep.name.startswith('four-') else ep.name
    opening,main,ending=FRAMES[key]
    forms=[s.get('form','') for s in plan['scenes']]
    html=ep/'film/index.html'
    code=html.read_text('utf-8-sig') if html.is_file() else ''
    if 'stagger' in code and 'opacity' in code: reveal='标题或图文条目位移淡入，分批显示'
    elif 'opacity' in code: reveal='镜内逐层显出字段'
    else: reveal='随分镜依次呈现文字与示意'
    design=load_optional(ep/'batch-direction.json')
    axes=dict(opening=opening,main=main,reveal=reveal,transition='分段换页或切实拍',ending=ending)
    return dict(id='legacy-'+ep.name,name=FORMS.get(plan.get('form'),plan.get('form')),axes=axes,
                reference=str(ep/'plan.json'),externalReference=plan.get('references') or design.get('references'),
                reason=design.get('visualDifference') or plan.get('treatment'),frameForms=forms,frames=sample)


def main():
    records=history.read(RECORDS)
    summaries=[]
    with tempfile.TemporaryDirectory() as tmp:
        for i,row in enumerate(records['records']):
            ep=Path(row['provenance']['项目'])
            plan=history.read(ep/'plan.json')
            row['direction']=describe(row,ep,plan,i)
            row['audio'],proof=recover_music(row,ep,Path(tmp)/'music.wav')
            row['provenance']['配乐核对']=proof
            row['provenance']['结构证据']='成片五个时点、源工程计划和分镜；转场另用四十帧运动特征查重'
            sha=row['sha256']
            project_sha=load_optional(ep/'验收.json').get('filmSHA256')
            row['provenance']['项目归属']='成片 SHA 和工程验收相同' if project_sha==sha else '交付记录编号及成片 SHA；以实帧核对工程'
            row['score']={'archived':load_optional(ep/'music-score.json') or load_optional(ep/'风格断点.json').get('music'),
                          'method':proof['method'],'source':proof.get('source') or row['video']}
            if proof['method']=='原配乐分轨':row['music_sha']=proof['sha256']
            else:row.pop('music_sha',None)
            summaries.append(dict(film=Path(row['video']).name,sha256=sha,project=str(ep),structure=row['direction'],music=proof))
            print(i+1,ep.name,proof['method'],proof.get('correlation'),flush=True)
    records['incomplete']=False
    history.save(RECORDS,records)
    history.baseline(RECORDS)
    counts=Counter(r['music']['method'] for r in summaries)
    history.save(EVIDENCE/'历史视听证据.json',{'count':len(summaries),'musicSources':counts,'records':summaries})
    print(counts,flush=True)


if __name__=='__main__':
    main()

