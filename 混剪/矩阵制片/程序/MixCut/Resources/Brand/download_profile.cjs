/* Only this downloader-owned profile is opened. No access to publishing profiles. */
const path = require('node:path');
const fs = require('node:fs');
const root = path.resolve(__dirname, '../..');
const { chromium } = require(path.join(root, 'WechatVideo/_kit/runtime/node/node_modules/playwright'));
const [action, platform, folder, url, itemId] = process.argv.slice(2);
const domain = platform === '抖音' ? 'www.douyin.com' : 'www.xiaohongshu.com';
const executablePath = path.join(root, 'WechatVideo/_kit/apps/Chrome/chrome.exe');

async function publicVideo(page) {
  // Observe the response for the requested work during normal page navigation.
  const match = r => {
    const u = new URL(r.url());
    return u.hostname.endsWith('.douyin.com') && u.pathname.replace(/\/$/, '').endsWith('/aweme/detail')
      && u.searchParams.get('aweme_id') === itemId && r.ok();
  };
  try {
    const [response] = await Promise.all([
      page.waitForResponse(match, { timeout: 35000 }),
      page.goto(url, { waitUntil: 'domcontentloaded', timeout: 35000 }),
    ]);
    const note = (await response.json()).aweme_detail;
    if (!note || String(note.aweme_id) !== itemId) return {};
    return {
      aweme_id: note.aweme_id, desc: note.desc, author: { nickname: note.author?.nickname },
      statistics: note.statistics, create_time: note.create_time,
      images: Boolean(note.images?.length), video: { play_addr: { url_list: note.video?.play_addr?.url_list || [] } },
    };
  } catch { return {}; }
}

async function noteAccess(page) {
  await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 });
  let target = new URL(page.url());
  if (target.protocol !== 'https:' || !/(^|\.)(xiaohongshu|rednote)\.com$/.test(target.hostname)) return {};
  if (/^\/(?:login|signin)(\/|$)/i.test(target.pathname)) return { login_required: true };
  const id = target.pathname.match(/^\/(?:explore|discovery\/item|user\/profile\/[^/]+)\/([0-9a-f]{15,32})(?:\/|$)/i)?.[1];
  if (!id) return {};
  // Current Rednote pages hydrate their note in the browser. Pass only this work
  // to the pinned upstream's metadata and video readers.
  const ready = await page.waitForFunction(key => {
    const map = window.__INITIAL_STATE__?.note?.noteDetailMap;
    const note = (map?.value ?? map?._value ?? map)?.[key]?.note;
    if (String(note?.noteId) !== key) return false;
    return {
      noteId: note.noteId, type: note.type, title: note.title, desc: note.desc, time: note.time,
      user: { nickname: note.user?.nickname ?? note.user?.nickName }, interactInfo: note.interactInfo,
      imageList: (note.imageList || []).map(() => ({})), video: note.video,
    };
  }, id, { timeout: 6500 }).catch(() => null);
  target = new URL(page.url());
  if (target.protocol !== 'https:' || !/(^|\.)(xiaohongshu|rednote)\.com$/.test(target.hostname)) return {};
  if (/^\/(?:login|signin)(\/|$)/i.test(target.pathname)) return { login_required: true };
  const note = ready ? await ready.jsonValue() : null;
  if (note) return { url: target.href, note, cookies: [] };
  const cookies = await page.context().cookies(target.href);
  return { url: target.href, cookies: cookies.map(({ name, value }) => ({ name, value })) };
}

async function main() {
  if (action === 'read' && !fs.existsSync(folder)) {
    process.stdout.write('[]');
    return;
  }
  const options = { executablePath, headless: action !== 'login', args: ['--no-first-run'] };
  // Anonymous readers use a temporary context. A saved login belongs only to the downloader.
  const ephemeral = (action === 'public-video' || action === 'note-access') && !fs.existsSync(folder);
  const browser = ephemeral ? await chromium.launch(options) : null;
  const context = browser ? await browser.newContext({ locale: 'zh-CN' })
    : await chromium.launchPersistentContext(folder, { ...options, viewport: null });
  try {
    const page = context.pages()[0] || await context.newPage();
    if (action === 'public-video' || action === 'note-access') {
      const data = action === 'public-video' ? await publicVideo(page) : await noteAccess(page);
      process.stdout.write(JSON.stringify(data));
      return;
    }
    if (action === 'login') {
      const loginUrl = 'https://' + domain + (platform === '小红书' ? '/login' : '');
      await page.goto(loginUrl, { waitUntil: 'domcontentloaded', timeout: 60000 });
      const end = Date.now() + 5 * 60 * 1000;
      while (Date.now() < end) {
        const sites = ['https://' + domain];
        if (platform === '小红书') sites.push('https://www.rednote.com');
        const cookies = await context.cookies(sites);
        const key = platform === '抖音' ? 'sessionid' : 'web_session';
        // Rednote can set web_session for a visitor before the QR is confirmed.
        const signedIn = platform !== '小红书' || await page.evaluate(() => {
          const flag = window.__INITIAL_STATE__?.user?.loggedIn;
          return (flag?.value ?? flag?._value ?? flag) === true;
        }).catch(() => false);
        if (signedIn && cookies.some(c => c.name === key && c.value)) {
          process.stdout.write('已保存下载专用账号登录状态');
          return;
        }
        await new Promise(resolve => setTimeout(resolve, 1200));
      }
      throw new Error('登录超时，请重试');
    }
    const cookies = await context.cookies('https://' + domain);
    process.stdout.write(JSON.stringify(cookies.map(({ name, value }) => ({ name, value }))));
  } finally {
    await context.close().catch(() => {});
    if (browser) await browser.close().catch(() => {});
  }
}
main().catch(() => { process.stderr.write('下载专用浏览器未完成操作，请关闭同一账号窗口后重试'); process.exitCode = 1; });
