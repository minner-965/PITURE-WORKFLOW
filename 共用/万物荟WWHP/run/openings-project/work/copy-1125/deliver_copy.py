from pathlib import Path
import json, re
work = Path(__file__).resolve().parent
dest = work.parents[1] / "outputs" / "工厂混剪文案"
dest.mkdir(parents=True, exist_ok=True)
rows = json.loads((work/"scripts.json").read_text(encoding="utf-8-sig"))
timings = {x["id"]: x["duration"] for x in json.loads((work/"timing.json").read_text(encoding="utf-8-sig"))}
groups = ["一　渠道与供货（原片01）", "二　产品打样与生产（原片02）", "三　首单预算与库存（原片03）", "四　验厂与研发（原片04）"]
titles = ["货架和快递盒","紧急补货的电话","从进仓日期倒推","把样品带出门","跟着一颗胶囊走","两瓶货怎么辨批次","首单多花的三千块","三百盒能卖多久","印一卷前先贴一张","一墙证书先看哪张","换一个瓶盖试试","再好吃一点，究竟改哪儿"]
items = ["食品代工厂混剪口播 · 12条","编号按四条原片的顺序分组。时长为同一中文合成语音常速试读值，按秒取整。"]
assert len(rows) == len(timings) == len(titles) == 12
assert len({row['blocks'][0] for row in rows}) == 12
for i, row in enumerate(rows):
    ident = row["id"]
    duration = timings[ident]
    assert 30 <= duration <= 50
    if i % 3 == 0:
        items.extend(["","", groups[i//3]])
    items.extend(["", f"{i+1:02}　{titles[i]}　约{round(duration)}秒", *row["blocks"]])
out = dest / "12条工厂混剪口播.txt"
out.write_text("\n".join(items)+"\n",encoding="utf-8-sig")
check = out.read_text(encoding="utf-8-sig")
assert len(re.findall(r"^\d\d　",check,flags=re.M)) == 12
assert all(b in check for x in rows for b in x["blocks"])
assert not any(y in check for y in ["玖益","诺特兰德","中安康","1,999","93%","16万平","2000+","1200多款","点击下方链接"])
print(out, len(check), min(timings.values()), max(timings.values()))

