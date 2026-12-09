"""Exercise the publish form in a local, offline browser with no accounts or upload endpoint."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

from patchright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'sidecar'))
import publish_events as events


async def run(folder):
    folder.mkdir(parents=True, exist_ok=True)
    results = []
    async with async_playwright() as driver:
        browser = await driver.chromium.launch(executable_path=driver.chromium.executable_path, headless=True)
        for platform, placeholder, css in [('douyin', '填写作品标题', 'zone-container'),
                                          ('xiaohongshu', '填写标题', 'editor'), ('channels', '填写短标题有机会获得更多流量', 'input-editor')]:
            for scenario in ('selected', 'missing', 'wrong_tag', 'switched_off'):
                page = await browser.new_page()
                title, description, tag = '核对原料再打样', '核对配方和原料名称。', '工厂实拍'
                ai = '' if scenario == 'missing' else '<label><input type="checkbox">含有AI生成内容</label>'
                observed = '其他话题' if scenario == 'wrong_tag' else tag
                await page.set_content(f'<input placeholder="{placeholder}" value="{title}">'
                                       f'<div contenteditable="true" class="{css}">{description} #{observed}</div>'
                                       f'{ai}<button id="send" onclick="this.dataset.count=String(Number(this.dataset.count||0)+1);this.textContent=\'已提交\'">发布</button>')
                events.expected_metadata = platform, title, description, [tag]
                events.declare_ai = scenario != 'switched_off'
                events.expected_work = None
                events.require_public = False
                events.submitted = events.attempted = False
                events.form_receipt = {}
                events.screenshot = folder / f'{platform}-{scenario}.png'
                async with events.record_page(page):
                    await events.submit_once(page.locator('#send'))
                    await events.submit_once(page.locator('#send'))
                assert events.attempted and await page.locator('#send').inner_text() == '已提交'
                assert await page.locator('#send').get_attribute('data-count') == '1'
                receipt = events.form_receipt
                assert receipt['ai_checked'] == (scenario in ('selected', 'wrong_tag'))
                assert receipt['hashtags'] == ([] if scenario == 'wrong_tag' else [tag])
                expected_pending = {'missing': ['需补 AI 声明'], 'wrong_tag': ['需补话题 #' + tag]}.get(scenario, [])
                assert receipt['pending_items'] == expected_pending
                assert Path(receipt['screenshot']).is_file()
                results.append({'platform':platform, 'scenario':scenario, 'submitted_local_form':True, **receipt})
                await page.close()
        await browser.close()
    (folder/'离线表单验证.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'{len(results)} isolated browser scenarios passed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('evidence', type=Path)
    asyncio.run(run(parser.parse_args().evidence))
