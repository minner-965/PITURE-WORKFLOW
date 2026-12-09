from pathlib import Path
import re
work=Path(__file__).resolve().parent
target=work.parents[1]/"outputs"/"工厂混剪文案"/"4条原视频文案.txt"
t=(work/"原片文案.txt").read_text(encoding="utf-8-sig").strip()+"\n"
assert len(re.findall(r"^[0-9a-f]{32}\.mp4",t,re.M)) == 4
sections=re.split(r"\n(?=0[1-4]　)",t)[1:]
assert len(sections)==4
for section,end,ng in zip(sections,["01:03","03:26","00:26","00:40"],[4,8,3,4]):
    p=re.findall(r"^(\d\d:\d\d)–(\d\d:\d\d)",section,flags=re.M)
    assert len(p)==ng and p[0][0]=="00:00" and p[-1][1]==end
    assert all(x[1]==y[0] for x,y in zip(p,p[1:]))
target.write_text(t,encoding="utf-8-sig")
assert target.read_text(encoding="utf-8-sig")==t
print(len(t),[len(s) for s in sections])

