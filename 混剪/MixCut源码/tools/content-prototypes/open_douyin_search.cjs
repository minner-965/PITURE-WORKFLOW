/* Open the downloader-owned Douyin profile on a search page so a person can pass Douyin's verification.
   Waits until the window is closed (max 15 min). Does not read or touch anything else. */
const path = require('node:path');
const root = 'F:\\codex';
const { chromium } = require(path.join(root, 'WechatVideo/_kit/runtime/node/node_modules/playwright'));
const folder = path.join(root, '矩阵制片/内容生产数据/download-profiles/抖音');
const keyword = process.argv[2] || '保健食品工厂';
(async () => {
  const context = await chromium.launchPersistentContext(folder, {
    executablePath: path.join(root, 'WechatVideo/_kit/apps/Chrome/chrome.exe'),
    headless: false, viewport: null, args: ['--no-first-run'],
  });
  const page = context.pages()[0] || await context.newPage();
  await page.goto('https://www.douyin.com/search/' + encodeURIComponent(keyword) + '?type=video',
    { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
  await Promise.race([
    new Promise(r => context.on('close', r)),
    new Promise(r => setTimeout(r, 15 * 60 * 1000)),
  ]);
  await context.close().catch(() => {});
  process.stdout.write('closed');
})();
