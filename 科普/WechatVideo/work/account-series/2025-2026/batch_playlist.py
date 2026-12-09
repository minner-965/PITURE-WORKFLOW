"""Write the offline viewing page after every delivery in the batch is verified."""
from html import escape
import json
from pathlib import Path
from urllib.parse import quote

from voice_profile import accepted,read

scope=Path(__file__).resolve().parent
output=scope.parents[2]/'outputs/公众号系列/2025-2026'

def write_playlist():
    batch=read(scope/'制片批次.json')
    if batch.get('status')!='complete' or batch['published']!=batch['plannedSources']:
        raise ValueError('本批仍有成片待验收')
    episodes={read(p)['source']:p.parent for p in scope.glob('*/delivery.json')}
    entries=[]
    seen=set()
    for number,source in enumerate(batch['published'],batch['startingPublished']+1):
        ep=episodes[source]
        proof=read(ep/'verified.json')
        film=Path(read(ep/'delivery.json')['file'])
        if not accepted(source,proof) or not film.is_file() or film.stat().st_size!=proof['size']:
            raise ValueError(f'待核验成片 {number}')
        caps=film.with_suffix('.srt')
        if not caps.is_file() or not caps.stat().st_size:raise ValueError(f'待核验字幕 {number}')
        if proof['edition']['seriesNumber']!=number:raise ValueError(f'成片序号有误 {number}')
        edition=proof['edition']['name']
        if edition in seen:raise ValueError('本批出现重复风格')
        seen.add(edition)
        plan=read(ep/'plan.json')
        version=f'?v={film.stat().st_mtime_ns:x}'
        entries.append(dict(number=number,title=plan['title'],style=edition,article=plan.get('original') or source,
                            seconds=round(proof['duration'],1),account=plan['account'],voice=proof.get('voiceName',''),
                            tempo=proof.get('narrationTempo',1),
                            file=quote(film.relative_to(output).as_posix())+version,srt=quote(caps.relative_to(output).as_posix())+version))
    choices=''.join(f'<li><a href="{e["file"]}" data-index="{i}"><b>{e["number"]:03d}</b> '
                    f'{escape(e["title"])} <small>{escape(e["style"])} · {e["seconds"]:g} 秒</small></a></li>'
                    for i,e in enumerate(entries))
    title=f'第 {entries[0]["number"]:03d} 至 {entries[-1]["number"]:03d} 条'
    markup="""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>公众号视频 · TITLE</title>
<style>
* {box-sizing:border-box}
body {margin:0;background:#f4f2ed;color:#222e2b;font:16px/1.5 "Microsoft YaHei",sans-serif}
main {max-width:1100px;margin:auto;padding:20px;display:grid;gap:26px;grid-template-columns:minmax(270px,430px) 1fr}
video {display:block;background:#161c19;width:100%;max-height:82vh;aspect-ratio:9/16;border-radius:9px}
h1 {font-size:24px;margin:0 0 14px}
h2 {font-size:18px;margin:10px 0 0}
p, small {color:#51635e}
p {margin:4px 0 12px}
ul {padding:0;margin:0;list-style:none}
li + li {border-top:1px solid #d5dbd4}
a {color:#214d43}
li a {padding:9px 12px;display:grid;grid-template-columns:40px 1fr;text-decoration:none;border-radius:4px}
small {display:block;grid-column:2}
li a[aria-current=true] {background:#d9e8dd}
b {font-variant-numeric:tabular-nums}
@media(max-width:730px) {
  main {grid-template-columns:1fr;max-width:500px;padding:12px;gap:16px}
  video {max-height:66vh}
}
</style>
<main>
  <section>
    <video id="film" controls playsinline preload="metadata"></video>
    <h2 id="caption"></h2><p id="details"></p>
    <a id="subtitles">打开本条字幕</a>　<a id="article" target="_blank" rel="noreferrer">阅读原文</a>
  </section>
  <section><h1>TITLE</h1><ul>CHOICES</ul></section>
</main>
<script>
const films = ENTRIES;
const player = document.getElementById('film');
const links = [...document.querySelectorAll('li a')];
let current = 0;
function show(index, play) {
  current = index;
  const item = films[index];
  player.src = item.file;
  document.getElementById('caption').textContent = item.title;
  const narration = item.voice && '配音 ' + item.voice + '（' + item.tempo + ' 倍速）';
  document.getElementById('details').textContent = [item.account, item.style, narration].filter(Boolean).join(' · ');
  document.getElementById('subtitles').href = item.srt;
  document.getElementById('article').href = item.article;
  links.forEach((link, number) => link.setAttribute('aria-current', String(number === index)));
  if (play) player.play().catch(() => {});
}
links.forEach((link, index) => {
  link.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    show(index, true);
  });
});
player.addEventListener('ended', () => {
  if (current + 1 < films.length) show(current + 1, true);
});
show(0, false);
</script>
</html>"""
    page=output/(title.replace(' ','')+'-连续播放.html')
    markup=markup.replace('TITLE',title).replace('CHOICES',choices).replace('ENTRIES',json.dumps(entries,ensure_ascii=False).replace('<','\\u003c'))
    temp=page.with_suffix('.pending')
    temp.write_text(markup,'utf8')
    temp.replace(page)
    return page

if __name__=='__main__':
    print(write_playlist())
