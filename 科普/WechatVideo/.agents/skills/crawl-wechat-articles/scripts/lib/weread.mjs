import { load } from 'cheerio';
import { readFile, writeFile, rename, mkdir, stat, readdir } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { gzipSync, gunzipSync } from 'node:zlib';
import path from 'node:path';

export const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
export const WEB_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36';
export const APP_UA = 'WeRead/7.5.0 (Android; 33; arm64-v8a)';
export const date = seconds => new Date(Number(seconds) * 1000).toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
export const escape = x => String(x ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
export async function readJSON(file, fallback) {
  try { return JSON.parse(await readFile(file, 'utf8')); }
  catch (error) { if (error.code === 'ENOENT' && fallback !== undefined) return fallback; throw error; }
}
export async function saveJSON(file, data) {
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(file + '.tmp', JSON.stringify(data, null, 2) + '\n', { encoding: 'utf8', mode: 0o600 });
  await rename(file + '.tmp', file);
}
export function publicURL(raw) {
  const u = new URL(raw);
  if (u.hostname !== 'mp.weixin.qq.com' || !/^\/s(?:\/|$)/.test(u.pathname) || !['https:', 'http:'].includes(u.protocol) || u.port || u.username || u.password) throw new Error('仅支持公开 mp.weixin.qq.com/s 文章链接');
  u.protocol = 'https:';
  u.hash = '';
  for (const key of [...u.searchParams.keys()]) if (!['__biz', 'mid', 'idx', 'sn', 'chksm', 'scene', 'subscene'].includes(key)) u.searchParams.delete(key);
  return u;
}
function variable(html, name) {
  return html.match(new RegExp('var\\s+' + name + '\\s*=\\s*["\x27]([^"\x27\\n]+)["\x27]'))?.[1];
}
export function identify(html, rawURL) {
  const url = publicURL(rawURL).href;
  const $ = load(html);
  const biz = variable(html, 'biz') || $('a#js_name').attr('data-biz');
  const number = biz ? Buffer.from(biz, 'base64').toString('ascii') : '';
  const account = $('#js_name').text().trim() || $('.rich_media_meta_nickname').text().trim();
  if (!/^\d+$/.test(number) || !account) throw new Error('未从公开正文识别到公众号；可能需要微信验证');
  return { account, biz, bookId: 'MP_WXS_' + number, seedURL: url };
}
export function chapterPath(bookId, state) {
  const q = new URLSearchParams({ bookId, count: '50' });
  if (!state.pages.length) q.set('synckey', '0');
  else q.set('offset', String(state.nextOffset));
  return '/mp/chapters?' + q;
}
export function mergePage(state, items, feed, requestedAt = new Date().toISOString()) {
  if (!Array.isArray(items)) throw new Error('历史目录响应格式异常');
  const prefix = feed.bookId + '_';
  if (items.some(a => !a.reviewId?.startsWith(prefix) || !/^[\w~\-]{1,100}$/.test(a.reviewId.slice(prefix.length)))) throw new Error('历史条目账号 identity 不匹配');
  const ids = new Set(state.articles.map(a => a.reviewId));
  let added = 0;
  for (const a of items) {
    if (ids.has(a.reviewId)) continue;
    state.articles.push({ reviewId: a.reviewId, title: a.mpInfo?.title || '', indexCreateTime: a.createTime || 0, date: date(a.createTime || 0), payType: a.mpInfo?.payType || 0 });
    ids.add(a.reviewId); added++;
  }
  state.pages.push({ offset: state.nextOffset, returned: items.length, added, requestedAt });
  state.nextOffset += items.length;
  state.lastRequestedAt = requestedAt;
  state.emptyChecks = items.length ? 0 : (state.emptyChecks || 0) + 1;
  state.sourceExhausted = state.emptyChecks >= 2;
  state.historyComplete = false;
  if (items.length && !added) state.stopReason = '分页仅返回重复条目，未判定历史扫描结束';
  return added;
}
export function resolveReview(response, entry, feed) {
  const info = response.review?.mpInfo;
  if (!info?.doc_url || info.mp_name !== feed.account || (response.reviewId && response.reviewId !== entry.reviewId)) throw new Error('原文账号 identity 不匹配或原文链接缺失');
  const url = publicURL(info.doc_url);
  const mid = url.searchParams.get('mid');
  const idx = url.searchParams.get('idx') || '1';
  if (url.searchParams.get('__biz') !== feed.biz || !/^\d+$/.test(mid || '') || !/^\d+$/.test(idx)) throw new Error('原文链接身份不匹配：必须有正确 biz/mid/idx');
  return { ...entry, title: info.title || entry.title, url: url.href, articleKey: [feed.biz, mid, idx].join(':'),
    publisherTime: Number(info.time) || entry.indexCreateTime, date: date(info.time || entry.indexCreateTime),
    payType: info.payType ?? entry.payType, abstract: info.content || '', abstractNotFullBody: true, urlVerified: true };
}
export function parseArticle(html, entry) {
  const $ = load(html);
  const content = $('#js_content');
  if (!content.length) {
    if (html.includes('secitptpage/verify') || /环境异常|完成验证/.test($('body').text())) throw Object.assign(new Error('微信访问验证；未绕过'), { code: 'CAPTCHA' });
    return { status: entry.payType ? 'paid_metadata_only' : 'unavailable', reason: '此链接未返回公开正文，不等于证实已删除' };
  }
  const biz = variable(html, 'biz');
  const mid = variable(html, 'mid');
  const idx = variable(html, 'idx');
  if (!biz || (entry.biz && biz !== entry.biz) || !/^\d+$/.test(mid || '') || !/^\d+$/.test(idx || '')) throw new Error('正文身份 identity 无法核验');
  const articleKey = [biz, mid, idx].join(':');
  if (entry.articleKey && entry.articleKey !== articleKey) throw new Error('正文身份 identity 与原文链接不一致');
  content.find('script,style,iframe,object,embed,link,form,input,button,meta,base').remove();
  content.find('*').addBack().each((_, el) => {
    for (const name of Object.keys(el.attribs || {})) {
      if (/^on/i.test(name) || name === 'srcdoc' || (['href', 'src', 'xlink:href'].includes(name) && /^\s*(javascript|vbscript):/i.test(el.attribs[name]))) $(el).removeAttr(name);
    }
  });
  const clone = content.clone();
  clone.find('br').replaceWith('\n');
  clone.find('td,th').append('\t');
  clone.find('p,section,div,h1,h2,h3,h4,li,tr,blockquote').append('\n');
  const text = clone.text().replace(/[\u200b-\u200d\ufeff]/g, '').split('\n').map(s => s.replace(/[ \t]+/g, ' ').trim()).filter(Boolean).join('\n\n');
  const imageURLs = content.find('img').toArray().map(el => $(el).attr('data-src') || $(el).attr('src')).filter(x => x && !x.startsWith('data:'));
  return { status: entry.payType ? 'paid_public_preview' : 'public_body', title: $('meta[property="og:title"]').attr('content') || $('#activity-name').text().trim() || entry.title,
    text, contentHTML: content.toString(), imageURLs, articleKey, publisherTime: Number(html.match(/var\s+ct\s*=\s*["'](\d{10})["']\s*;/)?.[1]) || entry.publisherTime };
}

export class WeReadClient {
  constructor(session, { fetchImpl = fetch, wait = sleep } = {}) { this.session = session; this.fetch = fetchImpl; this.wait = wait; this.nextRequestAt = 0; }
  async request(endpoint, body) {
    if (!endpoint.startsWith('/') || endpoint.startsWith('//')) throw new Error('Invalid native API endpoint');
    const wait = Math.max(0, this.nextRequestAt - Date.now());
    if (wait) await this.wait(wait);
    this.nextRequestAt = Date.now() + 2500;
    const s = this.session;
    if (!s?.vid || !s.accessToken || !s.deviceId) throw new Error('请先普通微信读书扫码登录');
    const skey = s.skey || s.accessToken;
    const response = await this.fetch('https://i.weread.qq.com' + endpoint, { method: body === undefined ? 'GET' : 'POST', redirect: 'error', signal: AbortSignal.timeout(25000),
      headers: { 'User-Agent': WEB_UA, vid: String(s.vid), accessToken: s.accessToken, skey, deviceId: s.deviceId, Cookie: 'wr_vid=' + s.vid + '; wr_skey=' + skey, ...(body === undefined ? {} : { 'Content-Type': 'application/json; charset=UTF-8' }) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
    let data;
    try { data = await response.json(); } catch { throw new Error('微信读书未返回 JSON，已停止'); }
    if (!response.ok || Number(data.errcode || 0) !== 0) throw Object.assign(new Error('微信读书接口失败 HTTP ' + response.status + '，code=' + String(data.errcode ?? 'unknown')), { code: data.errcode, httpStatus: response.status });
    return data;
  }
  async initialize() { await this.request('/mobileSync', { inBackground: 0 }); }
  async chapters(feed, state) { return this.request(chapterPath(feed.bookId, state)); }
  async review(entry) { return this.request('/review/single?reviewId=' + encodeURIComponent(entry.reviewId) + '&commentsCount=0&likesCount=0'); }
}

const labels = { public_body: '公开正文已保存', paid_public_preview: '付费文章：仅公开预览', paid_metadata_only: '付费文章：仅元数据', unavailable: '原文未返回正文', failed: '读取失败', captcha: '微信访问验证', not_attempted: '未尝试正文', resolution_failed: '正式原文链接未解析', duplicate: '同一原文的索引别名' };
const normalize = x => String(x || '').replace(/[\s\u200b-\u200d\ufeff]/g, '');
export async function exportArchive(out, state, records, { keyword = '', scope = 'body' } = {}) {
  if (!['body', 'title'].includes(scope)) throw new Error('scope 必须为 body 或 title');
  const corpus = [];
  for (const entry of state.articles) {
    const a = records[entry.reviewId] || { ...entry, status: 'not_attempted' };
    const body = a.textFile ? (await readFile(path.join(out, a.textFile), 'utf8')).split('\n').slice(6).join('\n').trim() : null;
    corpus.push({ ...a, account: state.feed.account, body, abstractNotFullBody: true,
      matched: keyword ? normalize(scope === 'title' ? a.title : body).includes(normalize(keyword)) : true });
  }
  const counts = {};
  for (const a of corpus) counts[a.status] = (counts[a.status] || 0) + 1;
  const dates = corpus.map(a => a.date).filter(Boolean).sort();
  const canonical = corpus.map(a => a.articleKey).filter(Boolean);
  const report = { account: state.feed.account, biz: state.feed.biz, generatedAt: new Date().toISOString(), source: '微信读书直连历史索引及公开微信原文',
    sourceHistoryExhausted: !!state.sourceExhausted, historyComplete: false,
    completenessNote: '索引遍历结束不证明覆盖未收录或已删除的全部微信历史；付费文章仅保存公开可见部分。',
    discoveredArticleCount: corpus.length, attemptedBodyCount: corpus.filter(a => a.bodyAttempted).length, savedBodyCount: corpus.filter(a => a.body !== null).length,
    uniqueCanonicalArticleCount: new Set(canonical).size, unverifiedIdentityCount: corpus.length - canonical.length,
    earliestDate: dates[0] || '', latestDate: dates.at(-1) || '', counts, keyword, scope, matchedArticleCount: corpus.filter(a => a.matched).length,
    bodyStopReason: state.bodyStopReason || '', historyStopReason: state.stopReason || '', pageCount: state.pages.length, articles: corpus.map(({ body, ...a }) => a) };
  await saveJSON(path.join(out, '采集结果.json'), report);
  await writeFile(path.join(out, '正文语料.jsonl'), corpus.map(a => JSON.stringify(a)).join('\n') + '\n', 'utf8');
  const cell = x => '"' + String(x ?? '').replaceAll('"', '""') + '"';
  const rows = [['日期', '标题', '状态', '关键词命中', '原文链接', 'HTML', 'Markdown'], ...corpus.map(a => [a.date, a.title, labels[a.status] || a.status, a.matched, a.url, a.htmlFile, a.markdownFile])];
  await writeFile(path.join(out, '文章清单.csv'), '\ufeff' + rows.map(r => r.map(cell).join(',')).join('\r\n'), 'utf8');
  await writeFile(path.join(out, '缺口及付费范围清单.csv'), '\ufeff' + [['日期', '标题', '状态', '原因', '链接'], ...corpus.filter(a => a.status !== 'public_body').map(a => [a.date, a.title, labels[a.status] || a.status, a.reason || '', a.url])].map(r => r.map(cell).join(',')).join('\r\n'), 'utf8');
  await saveJSON(path.join(out, '检索结果.json'), { ...report, articles: report.articles.filter(a => a.matched) });
  await writeFile(path.join(out, '文章索引.md'), [`# ${state.feed.account}：历史文章归档`, '', `${corpus.length} 条索引，${report.earliestDate} 至 ${report.latestDate}。`, '', ...Object.entries(counts).map(([k, n]) => `- ${labels[k] || k}：${n}`), '', report.completenessNote, state.bodyStopReason || '', '', ...corpus.flatMap((a, i) => [`## ${i + 1}. ${a.title}`, '', `${a.date} · ${labels[a.status] || a.status}${a.url ? ` · [原文](${a.url})` : ''}${a.htmlFile ? ` · [本地 HTML](${a.htmlFile}) · [Markdown](${a.markdownFile})` : ''}`, a.reason || '', ''])].join('\n'), 'utf8');
  return report;
}

export async function fetchPublic(url, { fetchImpl = fetch } = {}) {
  const u = publicURL(url);
  const response = await fetchImpl(u, { headers: { 'User-Agent': WEB_UA, Accept: 'text/html,application/xhtml+xml' }, redirect: 'error', signal: AbortSignal.timeout(25000) });
  if (!response.ok) throw Object.assign(new Error('公开文章 HTTP ' + response.status), { code: response.status });
  return response.text();
}
async function saveImage(raw, out, fetchImpl) {
  const u = new URL(raw.startsWith('//') ? 'https:' + raw : raw);
  if (u.protocol !== 'https:' || u.port || !(u.hostname === 'res.wx.qq.com' || /(^|\.)(qpic|qlogo)\.cn$/i.test(u.hostname))) throw new Error('非支持的公开图片域名');
  const key = createHash('sha256').update(u.href).digest('hex').slice(0, 24);
  for (const ext of ['jpg', 'png', 'gif', 'webp']) {
    const name = 'images/' + key + '.' + ext;
    try { if ((await stat(path.join(out, name))).size) return name; } catch {}
  }
  const response = await fetchImpl(u, { headers: { 'User-Agent': WEB_UA }, redirect: 'error', signal: AbortSignal.timeout(25000) });
  if (!response.ok) throw Object.assign(new Error('图片 HTTP ' + response.status), { code: response.status });
  const b = Buffer.from(await response.arrayBuffer());
  if (b.length > 25 * 1024 * 1024) throw new Error('图片超过大小上限');
  const ext = imageExtension(b);
  if (!ext) throw new Error('图片格式无效');
  const name = 'images/' + key + '.' + ext;
  await writeFile(path.join(out, name), b);
  return name;
}
export function imageExtension(b) {
  if (b[0] === 255 && b[1] === 216) return 'jpg';
  if (b.subarray(0, 8).equals(Buffer.from([137,80,78,71,13,10,26,10]))) return 'png';
  if (b.subarray(0, 3).toString() === 'GIF') return 'gif';
  if (b.subarray(0, 4).toString() === 'RIFF' && b.subarray(8, 12).toString() === 'WEBP') return 'webp';
  return null;
}
export async function saveArticle(out, entry, html, { fetchImpl = fetch } = {}) {
  const parsed = parseArticle(html, entry);
  if (!parsed.contentHTML) return { ...entry, ...parsed, bodyAttempted: true };
  const $ = load(parsed.contentHTML);
  const imageFiles = [], imageFailures = [];
  for (const img of $('img').toArray()) {
    const el = $(img), raw = el.attr('data-src') || el.attr('src');
    if (!raw || raw.startsWith('data:')) continue;
    try { const local = await saveImage(raw, out, fetchImpl); imageFiles.push(local); el.attr('src', '../' + local).removeAttr('data-src').removeAttr('srcset'); }
    catch (error) { if (error.code === 429) throw error; imageFailures.push({ url: raw, reason: error.message }); el.attr('src', raw).removeAttr('data-src').removeAttr('srcset'); }
  }
  const base = entry.date + '_' + createHash('sha256').update(entry.reviewId).digest('hex').slice(0, 20);
  const access = labels[parsed.status];
  const { text, contentHTML, imageURLs, ...data } = parsed;
  const result = { ...entry, ...data, bodyAttempted: true, textLength: text.length, imageCount: imageFiles.length, imageFailures,
    htmlFile: 'html/' + base + '.html', textFile: 'text/' + base + '.txt', markdownFile: 'markdown/' + base + '.md', rawFile: 'raw/' + base + '.html.gz' };
  await writeFile(path.join(out, result.rawFile), gzipSync(html));
  await writeFile(path.join(out, result.textFile), `${data.title}\n${entry.account}\n${entry.date}\n${entry.url}\n${access}\n\n${text}\n`, 'utf8');
  await writeFile(path.join(out, result.markdownFile), `# ${data.title}\n\n${entry.account} | ${entry.date} | [原文](${entry.url})\n\n${access}\n\n${text}\n\n${imageFiles.map((f, i) => `![原文图片${i + 1}](../${f})`).join('\n\n')}\n`, 'utf8');
  await writeFile(path.join(out, result.htmlFile), `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>${escape(data.title)}</title><style>body{max-width:850px;margin:30px auto;padding:0 20px;font-family:system-ui;line-height:1.9}img{max-width:100%;height:auto}.rich_media_content{visibility:visible!important}</style><h1>${escape(data.title)}</h1><p>${escape(entry.account)} · ${entry.date} · <a href="${escape(entry.url)}">原文</a></p><p>${access}</p>${$('#js_content').toString()}</html>`, 'utf8');
  return result;
}
export async function verifyArchive(out) {
  const state = await readJSON(path.join(out, '历史目录.json'));
  const records = await readJSON(path.join(out, '正文归档状态.json'), {});
  const issues = [];
  const ids = new Set(state.articles.map(a => a.reviewId));
  if (ids.size !== state.articles.length) issues.push('目录 reviewId 重复');
  for (let i = 1; i < state.pages.length; i++) if (state.pages[i].offset !== state.pages[i-1].offset + state.pages[i-1].returned) issues.push('分页游标不连续');
  let saved = 0, imageReferences = 0;
  for (const a of Object.values(records)) {
    if (!ids.has(a.reviewId)) issues.push('正文记录不在目录中');
    if (!a.htmlFile) continue;
    saved++;
    try {
      for (const field of ['htmlFile', 'textFile', 'markdownFile', 'rawFile']) {
        const target = safePath(out, a[field]);
        if (!(await stat(target)).size) issues.push('空文件：' + a[field]);
      }
      const html = await readFile(safePath(out, a.htmlFile), 'utf8');
      const $ = load(html);
      const raw = gunzipSync(await readFile(safePath(out, a.rawFile))).toString('utf8');
      if (!$('#js_content').length || $('script').length || !load(raw)('#js_content').length) issues.push('正文结构异常：' + a.reviewId);
      const text = await readFile(safePath(out, a.textFile), 'utf8');
      if (!text.includes(a.url) || !text.includes(a.title)) issues.push('文本缺少来源：' + a.reviewId);
      if (parseArticle(raw, { ...a, biz: state.feed.biz }).articleKey !== a.articleKey) issues.push('正文身份不一致：' + a.reviewId);
      for (const el of $('img[src]').toArray()) {
        const src = $(el).attr('src');
        if (!src.startsWith('../images/')) continue;
        imageReferences++;
        if (!imageExtension(await readFile(safePath(out, src.slice(3))))) issues.push('图片格式错误：' + src);
      }
    } catch (error) { issues.push(a.reviewId + ': ' + error.message); }
  }
  const result = { verifiedAt: new Date().toISOString(), discovered: state.articles.length, saved, imageReferences, imageFailures: Object.values(records).reduce((s, a) => s + (a.imageFailures?.length || 0), 0), issueCount: issues.length, issues };
  await saveJSON(path.join(out, '完整性核验.json'), result);
  return result;
}
export function safePath(root, relative) {
  if (typeof relative !== 'string') throw new Error('缺少归档路径');
  const p = path.resolve(root, relative);
  if (!p.startsWith(path.resolve(root) + path.sep)) throw new Error('归档路径越界');
  return p;
}
