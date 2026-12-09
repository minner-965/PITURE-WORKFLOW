"""Compare the opening, middle and closing compositions with recent completed episodes."""
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont
from material import read, series_rules


def compare(ep, edition):
    policy = series_rules['成片']['视觉模板']
    number = edition['seriesNumber']
    if number < policy['生效总集数']:
        return None
    recent_count = read(ep.parent/'风格轮换.json')['最近避重条数']
    older = []
    layouts = {}
    for receipt in ep.parent.glob('*/verified.json'):
        proof = read(receipt)
        previous = proof.get('edition') or {}
        if 0 < previous.get('seriesNumber', 0) < number:
            older.append((previous['seriesNumber'], previous['name'], receipt.parent))
            stored = proof.get('visualTemplate', {})
            if stored.get('version') == policy['版本'] and stored.get('regions'):
                layouts[receipt.parent] = stored['regions']
    recent = sorted(older, key=lambda item: item[0], reverse=True)[:recent_count]
    films = [(number, edition['name'], ep), *recent]
    to_measure = [ep, *[folder for _, _, folder in recent
                        if folder not in layouts and (folder/'film/index.html').is_file()]]
    result = subprocess.run(
        ['node', str(ep.parent/'template_regions.cjs'), *[str(folder/'film/index.html') for folder in to_measure]],
        check=True, capture_output=True, timeout=90
    )
    layouts.update(zip(to_measure, json.loads(result.stdout), strict=True))
    if not all(layouts[ep]):
        raise ValueError('请检查开场、中段和收尾是否有可辨认的画面主体。')
    for order, name, folder in recent:
        if name == edition['name'] or layouts.get(folder) == layouts[ep]:
            raise ValueError(f'与总第 {order:03} 条的模板或开中尾构图重复，请按文章重新选型。')

    # The encoder already sampled the opening and the midpoint of every later scene.
    sheet = Image.new('RGB', (228 * len(films), 3 * 402 + 43), '#15202b')
    draw = ImageDraw.Draw(sheet)
    font_path = Path('C:/Windows/Fonts/msyh.ttc')
    font = ImageFont.truetype(str(font_path), 21) if font_path.is_file() else None
    for column, (order, name, folder) in enumerate(films):
        label = f'{order:03}  {name}' if font else f'{order:03}'
        draw.text((228 * column + 8, 5), label, font=font, fill='#fff6df')
        frames = folder/'verified-frames.jpg'
        if not frames.is_file():
            continue
        with Image.open(frames) as strip:
            columns = strip.width // 223
            for row, which in enumerate((0, columns - 3, columns - 1)):
                box = (223 * which, 0, 223 * (which + 1), 397)
                sheet.paste(strip.crop(box), (228 * column, 43 + row * 402))
    sheet.save(ep/'模板对照.jpg', quality=93)
    return dict(version=policy['版本'], template=edition['name'], regions=layouts[ep],
                compared=[dict(number=n, template=name) for n, name, _ in recent],
                contactSheet='模板对照.jpg')
