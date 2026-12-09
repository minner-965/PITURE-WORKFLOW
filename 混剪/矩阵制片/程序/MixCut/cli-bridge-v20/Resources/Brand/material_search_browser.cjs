/* Search only through the platform's visible page and downloader-owned profile. */
const path = require('node:path');
const fs = require('node:fs');
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const execFileAsync = promisify(execFile);
const root = process.env.MIXCUT_MATRIX_WORKSPACE || path.resolve(__dirname, '../..');
const { chromium } = require(path.join(root, 'WechatVideo/_kit/runtime/node/node_modules/playwright'));
const [action, platform, folder, keyword] = process.argv.slice(2);
const sites = {
  '抖音': { host: 'www.douyin.com', search: k => 'https://www.douyin.com/search/' + encodeURIComponent(k) + '?type=video' },
  '小红书': { host: 'www.xiaohongshu.com', search: k => 'https://www.xiaohongshu.com/search_result?keyword=' + encodeURIComponent(k) + '&source=web_explore_feed' },
};
const site = sites[platform];
if (!site || !['search','verify'].includes(action)) { process.stderr.write('不支持的平台或操作'); process.exit(2); }
if (action === 'search' && platform !== '小红书') { process.stderr.write('抖音搜索使用下载器接口'); process.exit(2); }
async function main() {
  const executablePath = path.join(root, 'WechatVideo/_kit/apps/Chrome/chrome.exe');
  const options = { executablePath, headless: action !== 'verify', args: ['--no-first-run'], locale: 'zh-CN' };
  fs.mkdirSync(folder, { recursive: true });
  const context = await chromium.launchPersistentContext(folder, options);
  try {
    const page = context.pages()[0] || await context.newPage();
    await page.goto(site.search(keyword), { waitUntil:'domcontentloaded', timeout:45000 });
    if (action === 'verify') {
      try {
        const session = await context.newCDPSession(page);
        const { windowId } = await session.send('Browser.getWindowForTarget');
        await session.send('Browser.setWindowBounds', { windowId, bounds: { windowState:'maximized' } });
      } catch {} // Bring the page forward even if the window manager denies maximization.
      await page.bringToFront();
      if (process.platform === 'win32') {
        const marker = 'MixCutVerification' + process.pid;
        const originalTitle = await page.title();
        await page.evaluate(mark => { document.title = mark; }, marker);
        const script = `Add-Type -TypeDefinition 'using System;using System.Runtime.InteropServices;public static class MixCutFront { [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr h,int n); [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h); [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow(); [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h,IntPtr p); [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId(); [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint a,uint b,bool attach); [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr h); [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h,IntPtr after,int x,int y,int w,int hgt,uint flags); }'; $p=Get-Process chrome -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowTitle -like '*${marker}*'} | Select-Object -First 1; if($p){$h=$p.MainWindowHandle; $fg=[MixCutFront]::GetForegroundWindow();$tid=[MixCutFront]::GetWindowThreadProcessId($fg,[IntPtr]::Zero);$own=[MixCutFront]::GetCurrentThreadId();[void][MixCutFront]::AttachThreadInput($own,$tid,$true);[void][MixCutFront]::ShowWindowAsync($h,9);[void][MixCutFront]::BringWindowToTop($h);[void][MixCutFront]::SetWindowPos($h,[IntPtr](-1),0,0,0,0,3);[void][MixCutFront]::SetWindowPos($h,[IntPtr](-2),0,0,0,0,3);[void][MixCutFront]::SetForegroundWindow($h);[void][MixCutFront]::AttachThreadInput($own,$tid,$false)}`;
        try { await execFileAsync('powershell.exe',['-NoProfile','-EncodedCommand',Buffer.from(script,'utf16le').toString('base64')],{timeout:10000,windowsHide:true}); } catch {}
        await page.evaluate(title => { document.title = title; }, originalTitle).catch(() => {});
      }
      // User controls the official page; never interact with a challenge.
      await new Promise(resolve => { context.on('close', resolve); page.on('close', resolve); setTimeout(resolve, 10 * 60 * 1000); });
      return;
    }
    const ready = 'a[href*="/explore/"],a[href*="/discovery/item/"],a[href*="/search_result/"]';
    await page.locator(ready).first().waitFor({state:'visible',timeout:9000}).catch(() => {});
    const result = await page.evaluate(() => {
      const body = document.body?.innerText || '';
      const title = document.title || '';
      const challenge = /verify_check|captcha|\/verify/i.test(location.href) || /滑块验证|拖动滑块|安全验证|完成验证|访问验证|人机验证|验证码/.test(title + '\n' + body.slice(0,4000)) || Array.from(document.querySelectorAll('[class*="captcha" i], [id*="captcha" i]')).some(el => { const style = getComputedStyle(el), box = el.getBoundingClientRect(); return style.display !== 'none' && style.visibility !== 'hidden' && box.width > 0 && box.height > 0; });
      const login = /\/login(?:[/?#]|$)/i.test(location.pathname)
        || /登录后(?:查看|搜索)|请先登录|登录后可查看更多|登录即可查看|手机号登录/.test(body.slice(0,1500));
      const results = []; const seen = new Set();
      for (const a of document.querySelectorAll('a[href]')) {
        let u; try { u = new URL(a.href, location.href); } catch { continue; }
        const allowed = /(^|\.)(xiaohongshu|rednote)\.com$/;
        if (u.protocol !== 'https:' || !allowed.test(u.hostname)) continue;
        const m = u.pathname.match(/^\/(?:explore|search_result|discovery\/item)\/([0-9a-f]{15,32})(?:\/|$)/i);
        if (!m || seen.has(m[1])) continue;
        const card = a.closest('article,section,li') || a;
        const desc = (card.innerText || a.getAttribute('title') || a.querySelector('img')?.alt || '').trim().replace(/\s+/g,' ').slice(0,400);
        seen.add(m[1]); results.push({id:m[1],url:u.href,desc});
      }
      return { challenge, login, items:results, url:location.href, title };
    });
    process.stdout.write(JSON.stringify(result));
  } finally { await context.close().catch(() => {}); }
}
main().catch(err => { process.stderr.write(String(err?.message || err).slice(0,400)); process.exitCode=1; });
