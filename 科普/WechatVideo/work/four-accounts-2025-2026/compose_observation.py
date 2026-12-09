"""Bounded source-extractive business-observation composer; no model-written claims."""
import argparse,hashlib,json,re,subprocess,sys,tempfile
from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
import batch
sys.path.insert(0,str(batch.WECHAT/'_kit'))
import material_audit

# Only a narrow market-research / warehouse-planning topic is supported.
# Everything else is retained for editorial or first-party verification.
RISK=re.compile(r'海关|税|关税|清关|申报|监管|法规|法律|法院|诉讼|判决|禁令|处罚|查扣|假货|侵权|骗|医疗|药|疗效|疾病|健康|食品|化妆品|账户|支付|收款|佣金|利润|收益|税率|利率|汇率|许可证|规则|协议|费用|价格|佣金|赔偿|客服|二维码|扫码|网址|网站|网页|http|www\.',re.I)
PROMO=re.compile(r'微信|广告|赞助|报名|点击|联系|咨询|合作|转载|投稿|客服|小程序|群聊|社群|供应商|联系我们',re.I)
BAD=re.compile(r'\d|[％%]|这些|这种|这个|那些|那种|那个|因此|然而|但是|上述|其|它|他|她|我们|你|平台|社交媒体|以下|如下|例如|保证|绝对|必然|所有|第一|最佳|最高|最低|任何|始终|无需|只需|即可|应对|确保|成功率|显著|提升|提高|减少|节省|安全|解决|效果|成功',re.I)
SUBJECT=re.compile(r'(?:卖家|商家|品牌|企业|团队).{0,35}(?:需要|应当|应该|务必|需(?:综合|考虑|审慎)|可以)')

def select(item):
 body=Path(item['body_path']).read_text(encoding='utf-8-sig'); title=item['title']
 if RISK.search(title):raise ValueError('标题属于监管、健康、金额或其他待一手核验类别')
 if not re.search('跨境|出海|市场|卖家|电商',title):raise ValueError('非支持的卖家经验主题')
 found={'调研':[],'仓储':[]}
 for lineno,line in enumerate(body.splitlines(),1):
  if PROMO.search(line):continue
  for part in re.findall(r'[^。！？；]+[。！？；]',line):
   quote=part.strip(' \t•：:，,')
   if quote.startswith('但'):quote=quote[1:]
   if not 14<=len(quote)<=55 or RISK.search(quote) or BAD.search(quote) or not SUBJECT.search(quote):continue
   if '市场调研' in quote:found['调研'].append((lineno,quote))
   if '海外仓' in quote:found['仓储'].append((lineno,quote))
 if not found['调研'] or not found['仓储']:raise ValueError('未找到两条完整、独立且符合题材的原文建议')
 first,second=found['调研'][0],found['仓储'][0]
 if first[0]==second[0]:raise ValueError('两条候选位于同一段，暂不自动编排')
 return body,first,second

def compose(item):
 body,first,second=select(item);ep=batch.PROJECTS/item['id'];ep.mkdir(parents=True,exist_ok=True)
 is_edition=item.get('_source_kind')=='author_edition'
 if (ep/'plan.json').exists():raise ValueError('计划已存在，保留原工程')
 # Scene copy is literal source text with attribution; unsupported semantic
 # paraphrase is deliberately absent. The planned date is metadata only.
 quotes=[first[1].rstrip('。！？；'),second[1].rstrip('。！？；')]
 def field(media,hook=False):return {'form':'field','headline':'出海项目先核对' if hook else '仓储方案量力评估','tag':'原创调研示意' if hook else '仓库照片示意 · 非特定项目','media':str(media),'lines':['出海先做什么？' if hook else '原文提醒，'+quotes[1]+'。']}
 p={'articleId':item['id'],'account':item['account'],'title':item['title'],'source':item['url'],'closingMode':'industry_observation','summary':'公众号文章关于市场调研及仓储投入的两条建议摘编。','hookNote':'先核对市场与仓储投入','voiceSetting':'MixCut.settings.voices','engine':'cosyvoice-cli','treatment':'源文建议：市场调研、仓储投入与项目条件核对','scenes':[]}
 direction={'sourceKind':item.get('_source_kind','wechat'),'generatedBy':'source_extractive_v1','bodySHA256':batch.digest(item['body_path']),'visualDifference':'市场调研原创示意、仓库实景照片、调研流程与仓储投入清单；来源和共享总账可核。','sceneEvidence':[{'kind':'editorial','purpose':'提出问题','rationale':'文章讨论市场调研与仓储规划，开场不作事实断言。'},{'kind':'article','purpose':'原文调研建议','quote':first[1],'line':first[0]},{'kind':'article','purpose':'原文仓储建议','quote':second[1],'line':second[0]},{'kind':'editorial','purpose':'范围限定','rationale':'两条建议属公众号文章观点，提醒结合项目判断，不承诺效果。'}],'sourceExtracts':[{'line':first[0],'quote':first[1]},{'line':second[0],'quote':second[1]}],'sourceAssets':str((batch.ROOT/'materials/public-commons/来源与授权.json').resolve()),'usedSourceAsset':'warehouse.jpg'}
 # A scene-specific original chart and an independently sourced CC0 warehouse
 # photograph are visibly labelled as illustrations, not events in the article.
 # The stock photograph must pass the same shared ledger and reservations.
 from tempfile import TemporaryDirectory
 with TemporaryDirectory(dir=batch.PROJECTS,prefix='.compose-') as temp:
  scratch=Path(temp);image=Image.new('RGB',(1080,1080),'#e8eef1');draw=ImageDraw.Draw(image)
  font=ImageFont.truetype(r'C:\Windows\Fonts\msyhbd.ttc',64)
  draw.ellipse((240,180,840,780),outline='#3e7283',width=24)
  draw.line((540,260,540,690),fill='#3e7283',width=12);draw.line((325,475,755,475),fill='#3e7283',width=12)
  draw.text((280,860),'市场调研',font=font,fill='#214a59')
  still=scratch/'调研原创图.png';image.save(still)
  ff=batch.WECHAT/'work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe';clip=scratch/'调研原创图段.mp4'
  subprocess.run([str(ff),'-v','error','-loop','1','-i',str(still),'-t','3','-vf','pad=1080:1920:0:420:color=0xe8eef1','-r','30','-c:v','libx264','-pix_fmt','yuv420p','-y',str(clip)],check=True)
  stock=batch.ROOT/'materials/public-commons/warehouse.jpg'
  if not stock.is_file():raise ValueError('缺少已核验授权的仓库实景素材')
  # Point first to scratch for preflight; after success transfer the two original
  # assets and update the final absolute path atomically under the project.
  p['scenes']=[field(clip,True),{'form':'route','headline':'原文建议：先做调研','stops':[['市场调研','先了解目标市场']],'lines':['原文建议，'+quotes[0]+'。']},field(stock),{'form':'ledger','headline':'万物荟整理','rows':[['调研','结合目标市场'],['仓储','评估项目投入']],'detail':item['account']+'所载文章','lines':['以上是作者专栏中的经营建议，具体安排仍需结合自身情况。' if is_edition else '以上是公众号文章中的经营建议，具体安排仍需结合自身情况。']}]
  if is_edition:
   p['scenes'][0]['tag']='原创调研示意 · 作者专栏'
   p['scenes'][1]['lines']=['作者专栏建议，'+quotes[0]+'。']
  batch.write(scratch/'plan.json',p);batch.write(scratch/'batch-direction.json',direction)
  batch.preflight(scratch,item);material_audit.inspect(scratch)
  if (ep/'plan.json').exists():raise ValueError('另一工程已生成计划，保留现状')
  import shutil
  shutil.copy2(still,ep/'调研原创图.png');shutil.copy2(clip,ep/'调研原创图段.mp4')
  p['scenes'][0]['media']=str((ep/'调研原创图段.mp4').resolve())
  palettes=[('#29475b','#d9825e','#edf2f3'),('#503d52','#c08a79','#f3edf1'),('#315453','#d49262','#eef4ef'),('#5a4036','#c78d68','#f8eee4')]
  dark,accent,paper=palettes[int(hashlib.sha256(item['id'].encode()).hexdigest()[:8],16)%len(palettes)]
  css=f'body{{background:{dark}}}.field:after{{background:linear-gradient(180deg,{dark}bb,transparent 42%,transparent 64%,{dark}ee)}}.route{{background:{paper};color:{dark}}}.route .stops{{border-color:{dark}}}.route .stops li:before{{background:{accent}}}.ledger{{background:{dark}}}.bill{{background:{paper};color:{dark};border-bottom-color:{dark}}}.bill-row b{{color:{accent}}}'
  direction['palette']={'background':dark,'accent':accent,'paper':paper}
  batch.write(ep/'article.json',item);batch.write(ep/'batch-direction.json',direction);batch.write(ep/'plan.json',p)
  return ep

def compose_nail(item):
    """A second bounded topic: only the two literal, non-numeric source claims."""
    if RISK.search(item['title']):raise ValueError('标题涉及需一手核验的高风险类别')
    body=Path(item['body_path']).read_text(encoding='utf-8-sig')
    first='从简约线条到华丽图案';second='卖家需要更加注重关联产品的选择和营销策略的制定'
    if '穿戴甲' not in body or first not in body or second not in body:raise ValueError('不符合穿戴甲款式与配套选择的精确源文条件')
    lines=body.splitlines();line1=next(i for i,v in enumerate(lines,1) if first in v);line2=next(i for i,v in enumerate(lines,1) if second in v)
    if line1==line2:raise ValueError('两条不同主题证据未分段')
    ep=batch.PROJECTS/item['id'];ep.mkdir(parents=True,exist_ok=True)
    if (ep/'plan.json').exists():raise ValueError('计划已存在，保留现状')
    with tempfile.TemporaryDirectory(dir=batch.PROJECTS,prefix='.compose-nail-') as d:
        scratch=Path(d);font=ImageFont.truetype(r'C:\Windows\Fonts\msyhbd.ttc',55)
        im=Image.new('RGB',(1080,1080),'#f7edf0');dr=ImageDraw.Draw(im);dr.text((125,100),'穿戴甲款式',font=font,fill='#724b59')
        for i,color in enumerate(['#dfb7b7','#bf8b9d','#e8c9a8','#a77c91','#dfadad']):
            x=135+i*170;dr.rounded_rectangle((x,330,x+125,720),62,fill=color,outline='#845c6a',width=4)
            if i%2:dr.line((x+20,495,x+105,550),fill='#f9f1ed',width=10)
        dr.text((125,900),'原创图示 · 不代表具体商品',font=ImageFont.truetype(r'C:\Windows\Fonts\msyhbd.ttc',33),fill='#724b59');one=scratch/'款式原创图.png';im.save(one)
        im=Image.new('RGB',(1080,1080),'#f7edf0');dr=ImageDraw.Draw(im);dr.text((125,100),'产品与配套',font=font,fill='#724b59');dr.rounded_rectangle((165,320,435,750),45,fill='#d9a9b4');dr.rounded_rectangle((650,420,870,750),35,fill='#b68c9d');dr.rounded_rectangle((700,340,820,420),12,fill='#765968');dr.text((160,850),'原创图示 · 非特定产品',font=ImageFont.truetype(r'C:\Windows\Fonts\msyhbd.ttc',33),fill='#724b59');two=scratch/'配套原创图.png';im.save(two)
        clip=scratch/'款式原创图段.mp4';ff=batch.WECHAT/'work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe';subprocess.run([str(ff),'-v','error','-loop','1','-i',str(one),'-t','3','-r','30','-c:v','libx264','-pix_fmt','yuv420p','-y',str(clip)],check=True)
        p={'articleId':item['id'],'account':item['account'],'title':item['title'],'source':item['url'],'closingMode':'industry_observation','summary':'原文讨论穿戴甲款式与关联产品的选择。','hookNote':'款式和配套如何一起看','voiceSetting':'MixCut.settings.voices','engine':'cosyvoice-cli','treatment':'作者文章中的款式范围和配套产品建议','scenes':[
         {'form':'product','headline':'穿戴甲款式怎么选','detail':'原创图示 · 非特定商品','media':str(clip),'lines':['款式和配套怎么选？']},
         {'form':'compare','headline':'原文提到不同款式','sides':[['简约','线条风格'],['装饰','华丽图案']],'lines':['文章提到，穿戴甲的款式从简约线条到华丽图案都有。']},
         {'form':'field','headline':'留意配套产品','tag':'原创场景示意','media':str(two),'lines':['文章提醒卖家，要重视关联产品的选择和营销方案。']},
         {'form':'route','headline':'万物荟整理','stops':[['款式','结合产品定位'],['配套','一起评估选择']],'lines':['观察款式与配套时，也要结合自己的产品定位。']}]}
        direction={'sourceKind':item.get('_source_kind','wechat'),'generatedBy':'source_extractive_v1','bodySHA256':batch.digest(item['body_path']),'visualDifference':'原创甲片款式、双栏对照、配套示意与选款流程；不展示第三方商品。','sceneEvidence':[{'kind':'editorial','purpose':'提出款式与配套问题','rationale':'两项均来自原文主题，不作外部事实断言。'},{'kind':'article','purpose':'款式范围','quote':first,'line':line1},{'kind':'article','purpose':'相关产品建议','quote':second,'line':line2},{'kind':'editorial','purpose':'项目适用条件','rationale':'结合项目定位为审慎建议，不承诺效果。'}],'sourceExtracts':[{'line':line1,'quote':first},{'line':line2,'quote':second}]}
        if item.get('_source_kind')=='author_edition':
            p['scenes'][0]['detail']='原创图示 · 作者专栏版'
            p['scenes'][1]['lines']=['作者专栏提到，穿戴甲的款式从简约线条到华丽图案都有。']
        batch.write(scratch/'plan.json',p);batch.write(scratch/'batch-direction.json',direction);batch.preflight(scratch,item);material_audit.inspect(scratch)
        if (ep/'plan.json').exists():raise ValueError('另一工程已生成计划，保留现状')
        import shutil
        for f in (one,two,clip):shutil.copy2(f,ep/f.name)
        p['scenes'][0]['media']=str((ep/clip.name).resolve());p['scenes'][2]['media']=str((ep/two.name).resolve())
        css='body{background:#604451}.product{background:#604451;color:#fff8f7}.product .product-detail{border-color:#e9b9aa}.route{background:#f7edf0;color:#604451}.route .stops{border-color:#a8798c}.route .stops li:before{background:#c9907e}.compare{background:#f7edf0}.compare:before{background:#604451}.field:after{background:linear-gradient(180deg,#604451bb,transparent 42%,transparent 64%,#604451ee)}'
        batch.write(ep/'article.json',item);batch.write(ep/'batch-direction.json',direction);batch.write(ep/'plan.json',p);return ep

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--id');ap.add_argument('--count',type=int,default=1);ap.add_argument('--run',action='store_true');args=ap.parse_args()
 if args.count<1:raise ValueError('count须为正整数')
 results=[];completed=0
 with batch.lock():
  items,_=batch.snapshot()
  for x in items:
   if args.id and x['id']!=args.id:continue
   if x['state'] not in ('待编稿和选材','待预检'):continue
   ep=batch.PROJECTS/x['id']
   try:
    if x['state']=='待编稿和选材':
     try:ep=compose(x['source'])
     except ValueError:ep=compose_nail(x['source'])
    elif batch.read(ep/'batch-direction.json').get('generatedBy')!='source_extractive_v1':continue
    if args.run:
     batch.render(ep,x['source']);status='已生成，机器核验；人工试听待'
    else:status='已按原句和素材编排，等待渲染'
    results.append({'id':x['id'],'status':status,'project':str(ep)});completed+=1
   except (OSError,ValueError,KeyError,subprocess.SubprocessError) as e:
    if args.id:results.append({'id':x['id'],'status':'未完成：'+str(e)})
   if completed>=args.count:break
 print(json.dumps(results,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
