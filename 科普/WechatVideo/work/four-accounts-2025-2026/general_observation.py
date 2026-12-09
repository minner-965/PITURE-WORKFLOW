"""Conservative local extraction for attributable, qualitative observations."""
import hashlib,re,subprocess,tempfile,shutil,json,os,time,sys,msvcrt
from contextlib import contextmanager
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import batch,compose_observation as base

# Sentence-level screening, not a classification of the entire article.  Risky
# original assertions go to individual review even when their title is benign.
RISK=re.compile(r'\d|[零一二三四五六七八九十百千万亿]+(?:年|月|日|元|件|人|次|倍|%)|[%％]|关税|税率|税法|税务|海关|监管|法律|法规|违规|违法|处罚|判决|法院|诉讼|查扣|禁令|疾病|治疗|疗效|健康|成分|认证|安全|官方|证明|保证|一定|必须|所有|永久|零风险|最低|最高|第一|最佳|成功|利润|收益|价格|金额|增长|下降|提升|降低|数据|调查|统计|用户|消费者|专家|政府|记者|报道称|据悉|透露|发现|表示|显示|声称|宣称|分析师|案例|采购|购买|付费|补贴|赔偿|退款|产品质量|二维码|扫码|网址|http|www\.',re.I)
CONTEXT=re.compile(r'^(?:但|而|又|因此|所以|此外|其中|对此|同时|相反|反之|相较|相比|然而|由此|不过|与此同时|这意味着|这样|这|那|它|他|她|其|该|我们|你|我|据|还有|比如|例如)|(?:他们|她们|它们|这种|这些|那些|上述|该公司|该平台|这一|这里|我们|你们)')
SUBJECT=re.compile(r'卖家|商家|品牌|团队|企业|产品|市场|商品|款式|物流|运营|内容|营销|仓储|海外仓|供应链|跨境|平台')
STOP={'跨境','电商','卖家','商家','这个','市场','中国','美国','企业','平台','产品','商品','一个','不是','如何','哪些','什么','注意','文章','分享','海外','行业','已经','正在','来了'}

TOPICS = {
    '物流': ('海外仓','仓储','物流','供应链','快递','运输','备货','履约'),
    '产品': ('穿戴甲','选品','家电','产品','商品','包装','款式','设计','新品'),
    '营销': ('营销','广告','流量','内容','品牌','直播','推广','渠道'),
    '经营': ('低价','定价','折扣','亚马逊','TikTok','Temu','沃尔玛','运营','团队','职场','企业','商家','卖家','跨境','平台','市场','电商'),
}
# Preserve full source sentences; reject dependent fragments and sensitive
# conclusions needing specialist review. Numbers remain intact, not rewritten.
MANUAL = re.compile(r'法律|律师|治疗|治愈|疗效|疾病|药物|服用|致癌|死亡|刑事|诈骗|判处|税率|征税|关税|处罚|违法|违规|合规|免税|监管|禁令|二维码|扫码|https?://|www\.', re.I)
DEPENDENT = re.compile(r'^(?:但|而|又|因此|所以|此外|其中|对此|同时|相反|反之|相较|相比|然而|由此|不过|与此同时|这意味着|这样|这|那|它|他|她|其|该|我们|你|我|据|还有|比如|例如)|(?:他们|她们|它们|这种|这些|那些|上述|该公司|该平台|这一|这里|我们|你们)')
RHETORIC = re.compile(r'绝非偶然|深刻折射|必然结果|理性抉择|行业真相|光环效应|本质是|空前|无可匹敌|重新定义|颠覆|盛宴|里程碑|风口|史无前例')
ACTOR = re.compile(r'亚马逊|TikTok|Temu|沃尔玛|卖家|商家|品牌|团队|企业|产品|市场|商品|款式|物流|运营|内容|营销|仓储|海外仓|供应链|跨境|平台|业务|订单|渠道|客户|消费者|系统|公司|仓库|工厂|商品|服务|用户|选品|广告|利润|增长|设计')

def classify(title, body=''):
    for category, words in TOPICS.items():
        for word in words:
            if word in title and word not in ('亚马逊','TikTok','Temu','沃尔玛','跨境','电商','平台','产品','商品','市场','商家','卖家','企业'):return category,word
    # A title may be a question or nickname. Derive an actual repeated
    # business object from the source, not from a made-up title label.
    ranked=[]
    for category,words in TOPICS.items():
        for word in words:
            if word in ('跨境','电商','平台','产品','商品','市场','商家','卖家','企业'):continue
            lines=sum(word in line for line in body.splitlines())
            if lines>=2:ranked.append((lines,len(word),category,word))
    if ranked:
        _,_,category,word=max(ranked);return category,word
    raise ValueError('正文未见重复且明确的业务对象')

def choose(item):
    body=Path(item['body_path']).read_text(encoding='utf-8-sig')
    category,topic=classify(item['title'],body)
    # A source-specific bounded adaptation, selected only when both exact
    # passages occur; maintain the explicit future-plan qualifier.
    warehouse=('菜鸟推出了定制化仓配一体服务','2026年，菜鸟计划扩大欧洲、北美、亚太等关键市场的仓网覆盖和自动化升级')
    if topic=='海外仓' and all(x in body for x in warehouse):
        ln=[next(i for i,line in enumerate(body.splitlines(),1) if quote in line) for quote in warehouse]
        return (ln[0],warehouse[0],{topic}),(ln[1],warehouse[1],{topic}),topic
    candidates=[]
    for n,line in enumerate(body.splitlines(),1):
        if base.PROMO.search(line):continue
        for raw in re.findall(r'[^。！？；]+[。！？；]',line):
            sentence=raw.strip(' \t•：:，,')
            if not 14<=len(sentence)<=65 or MANUAL.search(sentence) or DEPENDENT.search(sentence) or not ACTOR.search(sentence):continue
            if re.search(r'^(?:[0-9]+[、.．]|后者|前者|由|随着|对于|在去年|在今年|可以|重点|作为|结果|展望|莫愁|再者|而|同时|此外|在确定)|(?:其|后者|前者|这些|那些|去年|今年|上述|数据显示|再创新高|激增|盛宴|成功|突破|最好|最佳|最高|最低|绝对|稳赚|颠覆|爆发|或许|可能|业内|据悉|传言|降维打击|深远的影响|无缝对接|全流程|？|!|！)', sentence):continue
            if not ACTOR.search(sentence[:18]):continue
            if sentence.count('“') != sentence.count('”') or sentence.count('（') != sentence.count('）'):continue
            # Prefer direct topic links, but retain self-contained distinct
            # business observations rather than falsely joining fragments.
            hits={w for w in TOPICS[category] if w in sentence and w not in ('跨境','电商','平台','产品','商品','市场','商家','卖家','企业')}
            if not hits or topic not in sentence:continue
            score=(topic in sentence)*3+len(hits)+int(20<=len(sentence)<=45)
            candidates.append((n,sentence,hits,score))
    candidates.sort(key=lambda x:(-x[3],x[0]))
    for a in candidates:
        for b in candidates:
            if a[0]!=b[0] and a[1]!=b[1] and (a[2]&b[2]):
                aa,bb=sorted([a,b],key=lambda x:x[0]);return aa[:3],bb[:3],topic
    raise ValueError('没有两段独立完整且可直接归因的业务句')

class SemanticBusy(RuntimeError):
    """The single local model is in use; the article may be retried."""

@contextmanager
def semantic_lock(*, defer_if_busy=False):
    directory=batch.ROOT/'production-feed'/'semantic-cache';directory.mkdir(parents=True,exist_ok=True)
    with (directory/'model.lock').open('a+b') as f:
        if f.tell()==0:f.write(b'0');f.flush()
        while True:
            f.seek(0)
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1);break
            except OSError:
                if defer_if_busy:raise SemanticBusy('本地语义模型正忙')
                time.sleep(1.2)
        try:yield directory
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def release_owned_model(process):
    """Stop only the server this call started, after its request has ended."""
    if process is None or process.poll() is not None:return
    if os.name=='nt':
        import ctypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.FreeConsole()
        if kernel.AttachConsole(process.pid):
            try:
                kernel.SetConsoleCtrlHandler(None,True)
                if kernel.GenerateConsoleCtrlEvent(0,0):
                    try:process.wait(timeout=8)
                    except subprocess.TimeoutExpired:pass
            finally:
                kernel.FreeConsole();kernel.SetConsoleCtrlHandler(None,False)
    if process.poll() is None:
        process.terminate();process.wait(timeout=20)

def context_excerpt(paragraph, side, limit=500):
    """Retain nearest complete sentences and disclose any omitted context."""
    if len(paragraph)<=limit:return paragraph
    parts=re.findall(r'[^。！？；]+[。！？；]',paragraph)
    if not parts or ''.join(parts)!=paragraph:raise ValueError('相邻段落无法按完整句切分')
    selected=[];size=0
    for part in (reversed(parts) if side=='前文' else parts):
        if len(part)+size>limit:break
        selected.append(part);size+=len(part)
    if not selected:raise ValueError('相邻段落的最近句过长，无法独立核对')
    if side=='前文':selected.reverse()
    return ('[前文有省略]' if side=='前文' else '')+''.join(selected)+('[后文有省略]' if side=='后文' else '')

def semantic_choose(item, *, judgment=None, defer_if_busy=False):
    """Local Qwen selects only numbered source sentences; validate every byte."""
    body=Path(item['body_path']).read_text(encoding='utf-8-sig');source_hash=batch.digest(item['body_path'])
    title=item['title'];_,topic=classify(title,body)
    rows=body.splitlines();sentences=[]
    for n,line in enumerate(rows,1):
        if base.PROMO.search(line):continue
        for raw in re.findall(r'[^。！？；]+[。！？；]',line):
            v=raw.strip(' \t•：:，,')
            if 14<=len(v)<=85 and not MANUAL.search(v) and not RHETORIC.search(v) and not DEPENDENT.search(v) and ACTOR.search(v):sentences.append((n,v))
    # Original order and nearby paragraphs let the model judge references.
    if len(sentences)<2:raise ValueError('语义筛选：正文不足两段可核句子')
    focus=[];exposed=[];prompt_chars=0
    for n,v in sentences:
        prev=rows[n-2] if n>1 else '';nxt=rows[n] if n<len(rows) else ''
        try:prev=context_excerpt(prev,'前文');nxt=context_excerpt(nxt,'后文')
        except ValueError:continue
        entry=f'{n}: {v} [前文:{prev}] [后文:{nxt}]'
        if prompt_chars+len(entry)>5200:break
        focus.append(entry);exposed.append((n,v));prompt_chars+=len(entry)
        if len(focus)>=30:break
    if len(exposed)<2:raise ValueError('语义筛选：完整相邻段落超过本地上下文或不足两句')
    prompt='标题：'+title+'\n来源日期：'+str((item.get('_source_selection') or {}).get('site_date') or item.get('published_at') or '')+'\n编号原句及相邻上下文：\n'+'\n'.join(focus[:30])
    prompt+='\n请先识别标题核心问题，从原句挑两条直接说明核心问题、独立可读、无歧义的完整句子。只返回原文逐字原句及其行号；主体和时间短语必须逐字在句中，无法确认时以空字符串表示；不要选择背景广告、无关人物、模糊预测、只讲价格或无法独立理解的句子。不够两条返回空数组。核心短语必须逐字来自标题。'
    fields={'core_quote':{'type':'string'},'selections':{'type':'array','items':{'type':'object','properties':{'line':{'type':'integer'},'quote':{'type':'string'},'subject':{'type':'string'},'time_scope':{'type':'string'},'independent':{'type':'boolean'}},'required':['line','quote','subject','time_scope','independent'],'additionalProperties':False},'minItems':0,'maxItems':2}}
    selector='configured-writer-selector-v1'
    key=hashlib.sha256((source_hash+'\n'+title+'\n'+str((item.get('_source_selection') or {}).get('site_date') or item.get('published_at') or '')+'\n'+selector).encode()).hexdigest()
    cache=batch.ROOT/'production-feed'/'semantic-cache'/(key+'.json')
    def read_cached():
        record=json.loads(cache.read_text(encoding='utf8'))
        if record.get('source_sha256')!=source_hash or record.get('title')!=title:raise ValueError('语义缓存来源不匹配')
        return record['result']
    if judgment is not None:
        result=judgment
    elif cache.is_file():
        result=read_cached()
    else:
        with semantic_lock(defer_if_busy=defer_if_busy):
            if cache.is_file():
                result=read_cached()
            else:
                sys.path.insert(0,str(batch.WECHAT/'work/account-series/2025-2026'));import editor
                try:
                    with editor.writing_session() as writer:
                        result=editor.complete_fields('你是审稿员。仅选择编号原文完整句子，不生成新事实；有歧义时返回空数组。',prompt,fields,13,400)
                        writer_metadata=dict(writer.metadata)
                except __import__('writing_model').WritingWaitError as error:
                    raise SemanticBusy(str(error)) from error
                tmp=cache.with_suffix('.tmp');tmp.write_text(json.dumps({'source_sha256':source_hash,'title':title,'selector':selector,'writingModel':writer_metadata,'result':result},ensure_ascii=False,indent=2),encoding='utf8');os.replace(tmp,cache)
    core=result.get('core_quote','');chosen=result.get('selections',[])
    if not core or core not in title or not isinstance(chosen,list) or len(chosen)!=2:raise ValueError('语义筛选：主题或两条相关原句未获模型确认')
    allowed=set(exposed);out=[]
    for x in chosen:
        n=x.get('line');quote=x.get('quote','');subject=x.get('subject','')
        if (n,quote) not in allowed or not x.get('independent') or not subject or subject not in quote:raise ValueError('语义筛选：原句、行号、主体或独立性校验失败')
        if DEPENDENT.search(quote) or re.search(r'他们|她们|它们|其|他|她|它|一方面|另一方面|另一个|上述|该公司|该平台|这一|这些|那些|去年|今年|当地时间|当月|当日|当天|次日|近日|此前|近日|不久前',quote):raise ValueError('语义筛选：句中存在未解析指代或相对时间')
        time_scope=x.get('time_scope','')
        if time_scope and time_scope not in quote:raise ValueError('语义筛选：时间范围不是句内原文')
        out.append((n,quote,{topic}))
    if out[0][0]==out[1][0]:raise ValueError('语义筛选：两句必须来自不同段落')
    common=[w for words in TOPICS.values() for w in words if w in out[0][1] and w in out[1][1] and w not in ('跨境','电商','平台','产品','商品','市场')]
    if not common:raise ValueError('语义筛选：两句没有可核共同业务对象')
    if topic not in common:topic=max(common,key=lambda w:(w in title,len(w)))
    out.sort(key=lambda x:x[0]);return out[0],out[1],topic

def spoken_quote(text):
    digits='零一二三四五六七八九'
    return re.sub(r'(?<![0-9])(?:19|20)[0-9]{2}(?=年)',lambda m:''.join(digits[int(c)] for c in m.group()),text)

def forwarded_origin(source_text):
    match=re.search(r'(?:以下文章(?:转载)?自|以下文章来源于|文章来源于|转载自)[\s：:]*([\u4e00-\u9fffA-Za-z0-9]{2,16})',source_text)
    return (match.group(1),match.group(0)) if match else ('','')

def topic_hook(title, topic, first, second):
    evidence=first+' '+second
    # Questions identify a concrete relationship attested by both the title
    # and the selected source sentences; unsupported topics stay for review.
    rules=(('海外仓',r'仓配|仓储|配送',r'仓网|自动化','海外仓如何配货？'),
           ('低价',r'低价',r'低价','低价竞争如何持续？'),
           ('广告',r'广告',r'广告','广告投放如何调整？'),
           ('物流',r'物流',r'物流','物流服务如何衔接？'),
           ('穿戴甲',r'穿戴甲|款式',r'穿戴甲|款式','穿戴甲款式怎么选？'))
    for key,left,right,question in rules:
        if key in title and re.search(left,first) and re.search(right,second):return question
    raise ValueError('开场缺少标题和两条原文共同支持的具体关系')

def fact_heading(text, topic):
    labels=(('供应链','供应链与产品'),('海外仓','海外仓与履约'),('仓储','仓储与配送'),('物流','物流与运输'),('设计','产品设计'),('款式','款式与选择'),('品牌','品牌与市场'),('营销','营销方式'),('广告','广告投放'),('渠道','渠道安排'),('低价','低价与经营'),('团队','团队与分工'),('运营','运营工作'))
    for key,label in labels:
        if key in text:return label
    return topic+'相关观察'

def compose(item, *, defer_if_busy=False):
    a,b,topic=semantic_choose(item,defer_if_busy=defer_if_busy);ep=batch.PROJECTS/item['id']
    source_text=Path(item['body_path']).read_text(encoding='utf-8-sig')
    origin,origin_evidence=forwarded_origin(source_text)
    if (ep/'plan.json').exists():raise ValueError('计划已存在')
    ep.mkdir(parents=True,exist_ok=True);salt=hashlib.sha256(item['id'].encode()).digest()
    palettes=[('#163b45','#e1a975','#eef4ef'),('#492f4b','#e2a083','#f7eff1'),('#3d4430','#d19c69','#f1f3e5'),('#403b62','#e1ad86','#eeeef8')]
    dark,accent,paper=palettes[salt[0]%len(palettes)];font=ImageFont.truetype(r'C:\Windows\Fonts\msyhbd.ttc',66);small=ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc',36)
    with tempfile.TemporaryDirectory(dir=batch.PROJECTS,prefix='.general-') as t:
        d=Path(t);pictures=[];base_dark,base_paper=dark,paper
        for i in range(2):
            dark,paper=(base_dark,base_paper) if i==0 else (base_paper,base_dark)
            im=Image.new('RGB',(1080,1080),paper);draw=ImageDraw.Draw(im)
            # Topic-shaped illustrations, with alternate compositions per scene.
            if topic in ('仓储','海外仓','供应链'):
                if not i:
                    for row in range(2):
                        for col in range(3):
                            x=190+col*230;y=250+row*220;draw.rectangle((x,y,x+165,y+155),fill=accent,outline=dark,width=7);draw.line((x,y+55,x+165,y+55),fill=dark,width=5)
                    draw.line((150,650,940,650),fill=dark,width=15)
                else:
                    draw.rectangle((165,340,610,625),fill=accent,outline=dark,width=8);draw.polygon([(610,420),(790,420),(890,530),(890,625),(610,625)],fill=paper,outline=dark,width=8)
                    for cx in (310,740):draw.ellipse((cx-55,585,cx+55,695),fill=dark)
                    draw.rectangle((700,447,790,510),fill=accent,outline=dark,width=5)
            elif topic in ('物流','包装'):
                if not i:
                    draw.polygon([(230,360),(490,250),(760,360),(500,475)],fill=accent,outline=dark,width=8);draw.polygon([(230,360),(500,475),(500,730),(230,615)],fill=paper,outline=dark,width=8);draw.polygon([(500,475),(760,360),(760,615),(500,730)],fill=accent,outline=dark,width=8)
                else:
                    draw.rectangle((160,360,610,630),fill=accent,outline=dark,width=8);draw.polygon([(610,430),(790,430),(890,535),(890,630),(610,630)],fill=paper,outline=dark,width=8)
                    for cx in (300,740):draw.ellipse((cx-50,590,cx+50,690),fill=dark)
            elif topic in ('穿戴甲','款式','设计'):
                if not i:
                    for j in range(4):
                        x=200+j*170;draw.rounded_rectangle((x,270,x+125,660),60,fill=accent if j%2 else paper,outline=dark,width=8)
                        if j%2:draw.line((x+20,440,x+100,490),fill=dark,width=8)
                else:
                    draw.rounded_rectangle((220,300,475,730),35,fill=accent,outline=dark,width=8);draw.rectangle((285,225,410,300),fill=dark)
                    draw.rounded_rectangle((620,390,830,730),35,fill=paper,outline=dark,width=8);draw.rectangle((675,320,775,390),fill=accent,outline=dark,width=8)
            elif topic in ('选品','产品','商品','品牌'):
                if not i:
                    for j in range(3):
                        x=160+j*260;draw.rounded_rectangle((x,300,x+190,670),25,fill=accent if j==i else paper,outline=dark,width=8);draw.line((x+40,410,x+150,410),fill=dark,width=8)
                else:
                    draw.rectangle((230,280,650,680),fill=accent,outline=dark,width=8);draw.line((230,420,650,420),fill=dark,width=6)
                    draw.ellipse((530,320,850,640),outline=dark,width=18);draw.line((775,580,920,730),fill=dark,width=24)
            elif topic in ('低价','定价','折扣'):
                if not i:
                    draw.polygon([(190,280),(590,280),(790,480),(590,680),(190,680)],fill=accent,outline=dark,width=9)
                    draw.ellipse((245,430,310,495),fill=paper,outline=dark,width=6)
                    draw.text((380,445),'价格',font=font,fill=dark)
                else:
                    draw.line((230,300,315,650,780,650),fill=None if False else dark,width=13)
                    draw.line((300,390,820,390,780,650),fill=dark,width=13)
                    for cx in (400,690):draw.ellipse((cx-35,690,cx+35,760),fill=dark)
                    draw.text((340,455),'商品',font=font,fill=dark)
            elif topic in ('营销','广告','流量','内容'):
                if not i:
                    draw.rounded_rectangle((165,220,915,690),30,fill=paper,outline=dark,width=10)
                    for j in range(3):
                        y=300+j*115;draw.rounded_rectangle((220,y,860,y+70),12,fill=accent if j==0 else paper,outline=dark,width=5)
                    draw.line((250,760,830,760),fill=dark,width=10)
                else:
                    draw.polygon([(220,430),(450,430),(740,280),(740,640),(450,510),(220,510)],fill=accent,outline=dark,width=9)
                    draw.polygon([(310,510),(400,510),(350,710),(275,710)],fill=paper,outline=dark,width=8)
                    for off in (0,65,130):draw.arc((650-off,255-off,900+off,665+off),-35,35,fill=dark,width=8)
            else:
                if not i:
                    # Storefront and packages: a concrete business object,
                    # not a numerical chart or implied change over time.
                    draw.rectangle((180,330,900,720),fill=paper,outline=dark,width=10)
                    draw.polygon([(160,330),(920,330),(850,220),(230,220)],fill=accent,outline=dark,width=8)
                    draw.rectangle((240,420,430,720),fill=accent,outline=dark,width=8)
                    draw.rectangle((540,430,820,600),fill=paper,outline=dark,width=8)
                else:
                    # A parcel and a magnifier distinguish the second action.
                    draw.rectangle((180,270,640,690),fill=accent,outline=dark,width=10)
                    draw.line((180,410,640,410),fill=dark,width=7)
                    draw.ellipse((540,320,850,630),outline=dark,width=18)
                    draw.line((770,575,900,710),fill=dark,width=24)
            # Alternate the direction of the objects for nearby articles;
            # the scene form below varies separately by article identity.
            if salt[1]%2:im=im.transpose(Image.Transpose.FLIP_LEFT_RIGHT);draw=ImageDraw.Draw(im)
            if i:draw.arc((110,130,970,800),30,150,fill=dark,width=10)
            draw.text((160,850),topic+' · 原创主题示意',font=small,fill=dark)
            f=d/f'主题示意{i}.png';im.save(f);pictures.append(f)
        dark,paper=base_dark,base_paper
        ff=batch.WECHAT/'work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe';clip=d/'主题图段.mp4'
        subprocess.run([str(ff),'-v','error','-loop','1','-i',str(pictures[0]),'-t','3','-r','30','-c:v','libx264','-pix_fmt','yuv420p','-y',str(clip)],check=True)
        edition=item.get('_source_kind')=='author_edition';label=(('转载自'+origin) if origin else ('作者专栏' if edition else '公众号文章'))+' · '+str((item.get('_source_selection') or {}).get('site_date') or item.get('published_at') or '')[:10]; attribution=('文章转载'+origin+'提到，') if origin else '文章提到，'
        hook=topic_hook(item['title'],topic,a[1],b[1]);h1=fact_heading(a[1],topic);h2=fact_heading(b[1],topic)
        p={'articleId':item['id'],'account':item['account'],'title':item['title'],'source':item['url'],'closingMode':'industry_observation','summary':'按原文主题摘录两条观点','hookNote':'原文主题摘读','voiceSetting':'MixCut.settings.voices','engine':'cosyvoice-cli','treatment':'原文定性观点、按来源归因的短讲','scenes':[
        {'form':'product','headline':hook,'detail':'原创主题示意','media':str(clip),'lines':[hook]},
        {'form':'route','headline':h1,'stops':[[topic,'作者的相关观察']],'lines':[attribution+spoken_quote(a[1])]},
        {'form':'field','headline':h2,'tag':'原创主题示意','media':str(pictures[1]),'lines':[('转载内容还提到，' if origin else '文章还提到，')+spoken_quote(b[1])]},
        {'form':'ledger','headline':'万物荟整理','rows':[['来源',item['account']],['对象',topic]],'detail':label,'lines':['以上内容由万物荟整理。']}]}
        if topic=='海外仓' and a[1].startswith('菜鸟推出了定制化'):
            p['scenes'][1]['headline']='仓配一体服务';p['scenes'][1]['stops']=[['服务','仓储与配送一体']]
            p['scenes'][1]['lines']=['文章提到，菜鸟提供仓储配送一体服务。']
            p['scenes'][2]['headline']='计划扩大仓网'
            p['scenes'][2]['lines']=['二零二六年，菜鸟计划扩大欧洲、北美和亚太仓网，并升级自动化。']
        evidence={'notHumanReview':True,'forwardedOrigin':origin,'originEvidence':origin_evidence, 'note':'自动摘句候选；出处和行号可追溯，事实及上下文仍须按题材核验。','sourceKind':item.get('_source_kind','wechat'),'generatedBy':'general_observation_v2','bodySHA256':batch.digest(item['body_path']),'visualDifference':'素材分镜仅供参考，实际视觉须逐篇登记并经共享创作流程核验','sceneEvidence':[{'kind':'editorial','purpose':'短问题引入','rationale':'按标题中的业务对象提出问题，不添加事实。'},{'kind':'article','purpose':'原文第一段','quote':a[1],'line':a[0]},{'kind':'article','purpose':'原文第二段','quote':b[1],'line':b[0]},{'kind':'editorial','purpose':'标注来源','rationale':'标识来源与整理者，不添加事实。'}]}
        batch.write(d/'plan.json',p);batch.write(d/'batch-direction.json',evidence);batch.preflight(d,item)
        import sys;sys.path.insert(0,str(batch.WECHAT/'_kit'));import material_audit;material_audit.inspect(d)
        for path in [*pictures,clip]:shutil.copy2(path,ep/path.name)
        p['scenes'][0]['media']=str((ep/clip.name).resolve());p['scenes'][2]['media']=str((ep/pictures[1].name).resolve())
        batch.write(ep/'article.json',item);batch.write(ep/'batch-direction.json',evidence);batch.write(ep/'plan.json',p)
        # The final machine check records no human listening; callers retain
        # the exact source passages for subsequent editorial review.
    return ep

