"""Compare a signed local author edition and a linked public publisher article."""
from collections import Counter
from difflib import SequenceMatcher
from hashlib import sha256
from pathlib import Path
import json,re,unicodedata
import click
from cli_anything.wechat_public.public_sources_cli import fetch,SourceProblem,official_identity,atomic_new
from cli_anything.wechat_public.core.chwang_sources import read_citation

SITE='https://www.chwang.com/article/212326682783'
ARTICLE='four-28d88f0fe5180882d7e1'

def norm(text):
    return ''.join(ch.lower() for ch in unicodedata.normalize('NFKC',text) if ch.isalnum())

def shingles(s,n=20):
    return set(s[i:i+n] for i in range(max(0,len(s)-n+1)))

def coverage(text,grams,n=20):
    if not text or len(text)<n:return 0.0
    covered=bytearray(len(text))
    for i in range(len(text)-n+1):
        if text[i:i+n] in grams:covered[i:i+n]=b'\1'*n
    return round(sum(covered)/len(text),6)

def compare(a,b):
    na,nb=norm(a),norm(b);ga,gb=shingles(na),shingles(nb)
    match=SequenceMatcher(None,na,nb,autojunk=False).find_longest_match(0,len(na),0,len(nb))
    pa=[norm(x) for x in a.splitlines() if len(norm(x))>=20];pb=[norm(x) for x in b.splitlines() if len(norm(x))>=20]
    ca,cb=Counter(pa),Counter(pb);common=ca & cb
    return {'normalization':'Unicode NFKC，转小写，保留中英文及数字，去除标点和空白','shingle_length':20,
      'chars_a':len(na),'chars_b':len(nb),'coverage_a':coverage(na,gb),'coverage_b':coverage(nb,ga),
      'longest_contiguous_chars':match.size,'longest_excerpt':na[match.a:match.a+min(match.size,100)],
      'paragraph_min_chars':20,'paragraphs_a':len(pa),'paragraphs_b':len(pb),
      'exact_paragraphs_a':sum(common.values()),'exact_paragraphs_b':sum(common.values()),
      'paragraph_coverage_a':round(sum(common.values())/len(pa),6) if pa else 0,
      'paragraph_coverage_b':round(sum(common.values())/len(pb),6) if pb else 0}

def inspect(batch):
    batch=Path(batch);base=batch/'sources/xiaoma/public-index';ed=base/'cli-editions';candidates=[]
    for f in ed.glob('*.json'):
        try:
            x=json.loads(f.read_text(encoding='utf8'))
            if x.get('account_key')=='xiaoma' and x.get('catalog_id')==ARTICLE:candidates.append((f,x))
        except (OSError,ValueError):continue
    if len(candidates)!=1:raise ValueError('目标作者版收据不唯一或不存在')
    receipt,edition=candidates[0];target=(ed/edition['text_path']).resolve()
    if not target.is_relative_to(ed.resolve()) or not target.is_file() or sha256(target.read_bytes()).hexdigest()!=edition['body_sha256']:raise ValueError('作者版正文路径或哈希不符')
    rows=json.loads((batch/'queue.json').read_text(encoding='utf8'))['articles'];matches=[r for r in rows if r.get('id')==ARTICLE and r.get('account_key')=='xiaoma' and r.get('title')==edition['title']]
    if len(matches)!=1:raise ValueError('目录身份或题名不一致')
    references=[]
    for f in (base/'cli-references').glob('*.json'):
        try:
            x=json.loads(f.read_text(encoding='utf8'))
            if x.get('source_url')==SITE and x.get('status')=='publisher_link_verified':references.append((f,x))
        except (OSError,ValueError):continue
    if len(references)!=1:raise ValueError('出海网引用收据不唯一或不存在')
    refpath,reference=references[0]
    page=read_citation(fetch(SITE,20),SITE);wx=reference['linked_official_url']
    if official_identity(wx) not in page['original_links']:raise ValueError('出海网公开原文链接与收据不符')
    a=target.read_text(encoding='utf-8-sig');b=page['body'];metrics=compare(a,b)
    ga=shingles(norm(b));peers=[]
    for f in ed.glob('*.json'):
        try:
            r=json.loads(f.read_text(encoding='utf8'))
            if r.get('account_key')!='xiaoma' or r.get('catalog_id')==ARTICLE:continue
            body=(ed/r['text_path']).resolve()
            if not body.is_relative_to(ed.resolve()) or not body.is_file() or sha256(body.read_bytes()).hexdigest()!=r['body_sha256']:continue
            text=norm(body.read_text(encoding='utf-8-sig'));score=coverage(text,ga)
            peers.append({'catalog_id':r['catalog_id'],'title':r['title'],'source_url':r['source_url'],'shingle_coverage':score})
        except (OSError,ValueError,KeyError,TypeError):continue
    peers.sort(key=lambda x:x['shingle_coverage'],reverse=True)
    passed=metrics['coverage_a']>=.85 and metrics['coverage_b']>=.85 and metrics['longest_contiguous_chars']>=100 and (not peers or peers[0]['shingle_coverage']<.5)
    report={'status':'high_confidence_corroboration' if passed else 'insufficient_match','catalog_id':ARTICLE,
      'account':'小马看跨境电商','edition_title':edition['title'],'edition_url':edition['source_url'],
      'edition_date_as_displayed':edition.get('site_date',''),'edition_receipt':str(receipt.relative_to(batch)),
      'edition_sha256':edition['body_sha256'],'publisher_url':SITE,'publisher_title':page['title'],
      'publisher_date_as_displayed':page['site_date'],'publisher_metadata_utc':page['site_published_utc'],
      'publisher_body_sha256':sha256(b.encode('utf8')).hexdigest(),'publisher_reference_receipt':str(refpath.relative_to(batch)),
      'publisher_linked_wechat':wx,'publisher_link_evidence':page['link_evidence'],
      'metrics':metrics,'other_validated_editions_compared':len(peers),'highest_other':peers[0] if peers else None,
      'scope':'两家公开来源文本相似性及出海网页面链接；未直接取得微信正文，微信原发时间未核实。',
      'official_body_saved':False,'official_date_verified':False}
    return report

@click.command('corroborate')
@click.pass_context
def corroborate(ctx):
    """Check one author edition against its linked independent publisher page."""
    try:
        batch=Path(ctx.obj['batch']);report=inspect(batch)
        if report['status']=='high_confidence_corroboration':
            dest=batch/'sources/xiaoma/public-index/cli-corroboration'/('cettire-'+ARTICLE+'.json')
            atomic_new(dest,(json.dumps(report,ensure_ascii=False,indent=2)+'\n').encode('utf8'))
            report['receipt']=str(dest)
        click.echo(json.dumps(report,ensure_ascii=False))
    except (SourceProblem,ValueError,KeyError,OSError) as e:raise click.ClickException(str(e)) from e

