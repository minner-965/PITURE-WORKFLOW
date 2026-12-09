import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, writeFile, mkdir, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
let m = {};
try { m = await import('../scripts/lib/weread.mjs'); } catch (error) { if (error.code !== 'ERR_MODULE_NOT_FOUND') throw error; }
const biz = 'MTIzNDU=';
const feed = { account: '测试公众号', biz, bookId: 'MP_WXS_12345' };
const item = id => ({ reviewId: 'MP_WXS_12345_' + id, createTime: 1700000000, mpInfo: { title: id, payType: 0 } });
const html = (body = '<p>青<span>苗</span>讲师团</p>', extra = '') => `<html><meta property="og:title" content="测试标题"><span id="js_name">测试公众号</span><div id="js_content">${body}</div><script>var biz = "${biz}"; var mid = "123"; var idx = "1"; var ct = "1700000000";</script>${extra}</html>`;

test('short history pages continue; offsets count received rows; two empty checks exhaust', () => {
  assert.equal(typeof m.mergePage, 'function');
  const s = { articles: [], pages: [], nextOffset: 0, emptyChecks: 0 };
  m.mergePage(s, [item('a'), item('b')], feed, '2026-01-01T00:00:00Z');
  assert.equal(s.sourceExhausted, false);
  m.mergePage(s, [item('b'), item('c')], feed, '2026-01-01T00:02:00Z');
  assert.equal(s.articles.length, 3);
  assert.equal(s.nextOffset, 4);
  m.mergePage(s, [], feed, '2026-01-01T00:04:00Z');
  assert.equal(s.sourceExhausted, false);
  m.mergePage(s, [], feed, '2026-01-01T00:06:00Z');
  assert.equal(s.sourceExhausted, true);
});
test('first page uses synckey, following pages use only offset', () => {
  assert.equal(typeof m.chapterPath, 'function');
  const first = new URL(m.chapterPath(feed.bookId, { pages: [], nextOffset: 0 }), 'https://i.weread.qq.com');
  assert.equal(first.searchParams.get('synckey'), '0'); assert.equal(first.searchParams.has('offset'), false);
  const next = new URL(m.chapterPath(feed.bookId, { pages: [{}], nextOffset: 49 }), 'https://i.weread.qq.com');
  assert.equal(next.searchParams.get('offset'), '49'); assert.equal(next.searchParams.has('synckey'), false);
});
test('history refuses foreign-account entries without partial mutation', () => {
  assert.equal(typeof m.mergePage, 'function');
  const s = { articles: [], pages: [], nextOffset: 0, emptyChecks: 0 };
  assert.throws(() => m.mergePage(s, [item('a'), { reviewId: 'MP_WXS_999_x' }], feed), /账号|identity/i);
  assert.equal(s.articles.length, 0);
});
test('review resolves authoritative original URL; never guesses from tilde ID', () => {
  assert.equal(typeof m.resolveReview, 'function');
  const r = m.resolveReview({ reviewId: item('x~y').reviewId, review: { mpInfo: { mp_name: feed.account, title: '标题', time: 1700000000, content: '仅摘要', doc_url: `http://mp.weixin.qq.com/s?__biz=${biz}&mid=9007199254740993&idx=2&key=SECRET&pass_ticket=SECRET` } } }, item('x~y'), feed);
  assert.equal(r.articleKey, biz + ':9007199254740993:2');
  assert.ok(r.url.startsWith('https://mp.weixin.qq.com/s?')); assert.ok(!r.url.includes('SECRET'));
  assert.equal(r.abstractNotFullBody, true); assert.equal(r.abstract, '仅摘要');
});
test('review refuses wrong biz, account, non-WeChat URL and missing canonical mid', () => {
  assert.equal(typeof m.resolveReview, 'function');
  for (const changes of [{ mp_name: '他人' }, { doc_url: 'https://evil.example/s' }, { doc_url: 'https://mp.weixin.qq.com/s?__biz=foreign&mid=1&idx=1' }, { doc_url: 'https://mp.weixin.qq.com/s/guessed' }]) {
    assert.throws(() => m.resolveReview({ review: { mpInfo: { mp_name: feed.account, doc_url: `https://mp.weixin.qq.com/s?__biz=${biz}&mid=1&idx=1`, ...changes } } }, item('x'), feed));
  }
});
test('public body normalization and HTML sanitization preserve local image candidates', () => {
  assert.equal(typeof m.parseArticle, 'function');
  const a = m.parseArticle(html('<p onclick="bad()">青<span>苗</span>讲师团</p><img data-src="https://mmbiz.qpic.cn/x"><script>bad()</script><iframe src="evil"></iframe>'), { ...feed, payType: 0 });
  assert.equal(a.status, 'public_body'); assert.equal(a.text, '青苗讲师团');
  assert.ok(!a.contentHTML.includes('onclick')); assert.ok(!a.contentHTML.includes('<script')); assert.ok(!a.contentHTML.includes('<iframe'));
  assert.deepEqual(a.imageURLs, ['https://mmbiz.qpic.cn/x']); assert.equal(a.articleKey, biz + ':123:1');
});
test('paid public content is never reported as full body', () => {
  assert.equal(typeof m.parseArticle, 'function');
  assert.equal(m.parseArticle(html(), { ...feed, payType: 1 }).status, 'paid_public_preview');
  assert.equal(m.parseArticle('<html>购买后阅读</html>', { ...feed, payType: 1 }).status, 'paid_metadata_only');
});
test('captcha is not deletion; wrong-account body is refused', () => {
  assert.equal(typeof m.parseArticle, 'function');
  assert.throws(() => m.parseArticle('<html>环境异常，请完成验证</html>', feed), { code: 'CAPTCHA' });
  assert.throws(() => m.parseArticle(html().replace(biz, 'foreign'), feed), /身份|identity/i);
  assert.equal(m.parseArticle('<html>未返回正文</html>', feed).status, 'unavailable');
});
test('identify accepts public WeChat URLs only and derives bookId from base64 biz', () => {
  assert.equal(typeof m.identify, 'function');
  const a = m.identify(html(), 'https://mp.weixin.qq.com/s/seed');
  assert.equal(a.bookId, 'MP_WXS_12345'); assert.equal(a.account, feed.account);
  assert.throws(() => m.identify(html(), 'https://evil.example/s'));
});
test('client performs only minimal init and preserves API error code without leaking tokens', async () => {
  assert.equal(typeof m.WeReadClient, 'function');
  const requests = [];
  const client = new m.WeReadClient({ vid: 1, accessToken: 'TOP_SECRET', deviceId: 'd' }, { wait: async () => {}, fetchImpl: async (url, opts) => {
    requests.push({ url: String(url), body: opts.body });
    return new Response(JSON.stringify({ errcode: -2012, errmsg: 'expired TOP_SECRET' }), { status: 401 });
  } });
  await assert.rejects(() => client.initialize(), e => e.code === -2012 && !e.message.includes('TOP_SECRET'));
  assert.equal(requests[0].url, 'https://i.weread.qq.com/mobileSync');
  assert.deepEqual(JSON.parse(requests[0].body), { inBackground: 0 });
});
test('export and verify preserve gaps and paid boundaries; keyword matches visible body only', async () => {
  assert.equal(typeof m.exportArchive, 'function');
  const out = await mkdtemp(path.join(os.tmpdir(), 'wechat-skill-'));
  try {
    await mkdir(path.join(out, 'text'));
    await writeFile(path.join(out, 'text/a.txt'), '标题\n账号\n日期\nURL\n公开正文\n\n青苗讲师团\n');
    const state = { feed, sourceExhausted: true, articles: [{ reviewId: 'a' }, { reviewId: 'b' }, { reviewId: 'c' }], pages: [] };
    const records = { a: { reviewId: 'a', status: 'public_body', title: '标题', date: '2023-11-15', url: 'https://mp.weixin.qq.com/s/a', textFile: 'text/a.txt', articleKey: 'a' }, b: { reviewId: 'b', status: 'paid_metadata_only', title: '付费', abstract: '青苗讲师团', abstractNotFullBody: true, articleKey: 'b' } };
    const r = await m.exportArchive(out, state, records, { keyword: '青苗讲师团', scope: 'body' });
    assert.equal(r.historyComplete, false); assert.equal(r.discoveredArticleCount, 3); assert.equal(r.matchedArticleCount, 1); assert.equal(r.counts.not_attempted, 1);
    const corpus = (await readFile(path.join(out, '正文语料.jsonl'), 'utf8')).trim().split('\n').map(JSON.parse);
    assert.equal(corpus.length, 3); assert.equal(corpus[1].body, null); assert.equal(corpus[1].abstractNotFullBody, true);
  } finally { await rm(out, { recursive: true, force: true }); }
});
test('image HTTP429 aborts a body attempt instead of continuing remaining images', async () => {
  const out = await mkdtemp(path.join(os.tmpdir(), 'wx-image-limit-'));
  let calls = 0;
  try {
    for (const dir of ['html', 'text', 'markdown', 'raw', 'images']) await mkdir(path.join(out, dir));
    await assert.rejects(() => m.saveArticle(out, { ...feed, ...item('a'), date: '2023-11-15', url: 'https://mp.weixin.qq.com/s/a' }, html('<img src="https://mmbiz.qpic.cn/a"><img src="https://mmbiz.qpic.cn/b">'), { fetchImpl: async () => { calls++; return new Response('', { status: 429 }); } }), { code: 429 });
    assert.equal(calls, 1);
  } finally { await rm(out, { recursive: true, force: true }); }
});
test('HTML content root event handlers and refresh directives are removed', () => {
  const source = html().replace('id="js_content"', 'id="js_content" onclick="bad()"').replace('</div>', '<meta http-equiv="refresh" content="0;url=https://evil.example"></div>');
  const a = m.parseArticle(source, feed);
  assert.ok(!a.contentHTML.includes('onclick')); assert.ok(!a.contentHTML.includes('http-equiv'));
});
test('table cell boundaries remain separated in searchable body text', () => {
  assert.equal(m.parseArticle(html('<table><tr><td>A</td><td>B</td></tr></table>'), feed).text, 'A B');
});
