from pathlib import Path
import shutil,sys
from gather import BUILD,KIT,F
sys.path.insert(0,str(KIT/'scripts'))
from where import read_json,write_json,sha
root=F/'work/wanwuhui_1125';out=KIT/'history/早期成片复原/定稿音轨'
available={r['original'].casefold():Path(r['real']) for r in read_json(BUILD/'recycle-targets.json')}
entries=[]
for c in ['01','02']:
    old=read_json(KIT/'factory/work/wanwuhui_1125/production'/c/'delivery.json')
    for rel,new in [(f'{c}/narration.wav','原始人声.wav'),(f'production/{c}/mix.wav','发布版混音.wav'),(f'promo/{c}/mix.wav','宣传配乐版混音.wav'),(f'{c}/mix.wav','初版混音.wav')]:
        src=available[str(root/rel).casefold()]
        dest=out/c/new;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dest);d=sha(dest);assert d==sha(src)
        if new=='原始人声.wav':assert d==old['mix']['source_voice_sha256']
        entries.append(dict(episode=c,source_project_relative=rel,bundle_file=dest.relative_to(KIT).as_posix(),sha256=d))
write_json(KIT/'records/早期定稿音轨.json',entries)
p=KIT/'scripts/start.py';s=p.read_text('utf8')
if "sub.add_parser('legacy')" not in s:s=s.replace("    a=sub.add_parser('openings')","    a=sub.add_parser('legacy');a.add_argument('codes',nargs='*',choices=['01','02'],default=['01','02'])\n    a=sub.add_parser('openings')").replace("    if args.cmd=='init':probe()", "    if args.cmd=='legacy':\n        from legacy import recover\n        return recover(args.codes)\n    if args.cmd=='init':probe()")
p.write_text(s,'utf8')
print('已核对复原原料',len(entries))