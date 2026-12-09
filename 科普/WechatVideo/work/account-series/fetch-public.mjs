import { mkdir, readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fetchPublic, identify, parseArticle, readJSON, saveJSON } from 'file:///C:/Users/Administrator/.codex/skills/crawl-wechat-articles/scripts/lib/weread.mjs';

const folder = path.dirname(fileURLToPath(import.meta.url));
const output = path.join(folder, '公开正文归档');
const manifestFile = process.argv[2] || path.join(folder, '已核实原文链接.json');
const items = JSON.parse((await readFile(manifestFile, 'utf8')).replace(/^\uFEFF/, ''));
await mkdir(output, { recursive: true });
const stateFile = path.join(output, '进度.json');
const state = await readJSON(stateFile, {});
const summary = { queued: items.length, saved: 0, cached: 0, unavailable: 0 };
let consecutiveFailures = 0;
for (const item of items) {
  const known = state[item.url];
  if (known?.status === 'public_body' && await readJSON(path.join(output, known.file), null)) {
    summary.cached++;
    continue;
  }
  try {
    const html = await fetchPublic(item.url, { fetchImpl: async (url, options) => {
      const result = await fetch(url, { ...options, redirect: 'manual' });
      const location = result.headers.get('location');
      if (location && /captcha|verify/i.test(new URL(location, url).pathname)) {
        throw Object.assign(new Error('微信访问验证'), { code: 'CAPTCHA' });
      }
      return result;
    } });
    const feed = identify(html, item.url);
    if (feed.account !== item.account) throw new Error('公众号与目录不一致');
    const article = parseArticle(html, { ...feed, payType: item.payType });
    if (article.status !== 'public_body' || !article.text?.trim()) throw new Error('未返回可读公开正文');
    const file = article.articleKey.replaceAll(':', '_').replaceAll('=', '') + '.json';
    const { title, publisherTime, text, imageURLs, articleKey } = article;
    await saveJSON(path.join(output, file), { account: feed.account, url: item.url, title, publisherTime, articleKey, text, imageURLs });
    state[item.url] = { status: article.status, file };
    await saveJSON(stateFile, state);
    summary.saved++;
    consecutiveFailures = 0;
  } catch (error) {
    state[item.url] = { status: error.code === 'CAPTCHA' ? 'captcha' : 'unavailable', reason: error.message };
    await saveJSON(stateFile, state);
    summary.unavailable++;
    if (['CAPTCHA', 403, 429].includes(error.code) || /验证|频繁|captcha/i.test(error.message) || ++consecutiveFailures >= 3) break;
  }
  await sleep(1500);
}
console.log(JSON.stringify(summary));
