import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm, writeFile, mkdir } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
let m = {};
try { m = await import('../scripts/lib/workflow.mjs'); } catch (e) { if (e.code !== 'ERR_MODULE_NOT_FOUND') throw e; }
const feed = { account: '测试', biz: 'MTIzNDU=', bookId: 'MP_WXS_12345' };
const entry = id => ({ reviewId: 'MP_WXS_12345_' + id, title: id, indexCreateTime: 1700000000, date: '2023-11-15', payType: 0 });
const review = e => ({ reviewId: e.reviewId, review: { mpInfo: { mp_name: '测试', title: e.title, time: 1700000000, doc_url: 'https://mp.weixin.qq.com/s?__biz=MTIzNDU=&mid=' + (e.title === 'a' ? '123' : '124') + '&idx=1' } } });
const html = '<html><meta property="og:title" content="a"><div id="js_content"><p>正文</p></div><script>var biz="MTIzNDU=";var mid="123";var idx="1";</script></html>';
test('history checkpoints short pages, never uses synckey as offset, preserves two empty pages', async () => {
  assert.equal(typeof m.syncHistory, 'function');
  const out = await mkdtemp(path.join(os.tmpdir(), 'wx-history-'));
  try {
    const pages = [[{ ...entry('a'), createTime: 1700000000, mpInfo: { title: 'a' } }], [], []];
    const state = { feed, articles: [], pages: [], nextOffset: 0, emptyChecks: 0 };
    await m.syncHistory({ chapters: async () => ({ data: pages.shift() }) }, state, out, { wait: async () => {}, log: () => {} });
    assert.equal(state.sourceExhausted, true); assert.equal(state.nextOffset, 1); assert.equal(state.pages.length, 3);
    assert.equal(JSON.parse(await readFile(path.join(out, '历史目录.json'), 'utf8')).articles.length, 1);
  } finally { await rm(out, { recursive: true, force: true }); }
});
test('captcha stops immediately, preserves saved body, explicit resume retries only missing records', async () => {
  assert.equal(typeof m.collectBodies, 'function');
  const out = await mkdtemp(path.join(os.tmpdir(), 'wx-body-'));
  try {
    const state = { feed, articles: [entry('a'), entry('b'), entry('c')], pages: [] };
    const records = {};
    let fetches = 0;
    const options = { wait: async () => {}, log: () => {}, fetchHTML: async () => { fetches++; return fetches === 1 ? html : '<html>环境异常 完成验证</html>'; } };
    await m.collectBodies({ review: async e => review(e) }, state, records, out, options);
    assert.equal(fetches, 2); assert.equal(records[entry('a').reviewId].status, 'public_body');
    assert.equal(records[entry('b').reviewId].status, 'captcha'); assert.equal(records[entry('c').reviewId], undefined); assert.ok(state.bodyStopReason);
    await m.collectBodies({ review: async e => review(e) }, state, records, out, options);
    assert.equal(fetches, 2);
    await m.collectBodies({ review: async e => review(e) }, state, records, out, { ...options, resume: true });
    assert.equal(fetches, 3); assert.ok(records[entry('b').reviewId].attemptHistory.length);
  } finally { await rm(out, { recursive: true, force: true }); }
});
test('atomic session saves only credential fields outside exported records; status omits secrets', async () => {
  assert.equal(typeof m.saveSession, 'function');
  const out = await mkdtemp(path.join(os.tmpdir(), 'wx-auth-'));
  try {
    const file = path.join(out, 'session.json');
    await m.saveSession(file, { vid: 1, accessToken: 'secret-value', refreshToken: 'refresh', skey: 'skey', deviceId: 'd', installId: 'i', privateMessages: ['never-save'] });
    const saved = JSON.parse(await readFile(file, 'utf8'));
    assert.equal(saved.accessToken, 'secret-value'); assert.equal(saved.privateMessages, undefined);
    const status = await m.sessionStatus(file);
    assert.equal(status.configured, true); assert.ok(!JSON.stringify(status).includes('secret-value'));
  } finally { await rm(out, { recursive: true, force: true }); }
});
test('an active output lock prevents two crawlers from overwriting checkpoints', async () => {
  assert.equal(typeof m.withLock, 'function');
  const out = await mkdtemp(path.join(os.tmpdir(), 'wx-lock-'));
  try {
    await m.withLock(out, async () => {
      await assert.rejects(() => m.withLock(out, async () => {}), /占用|lock/i);
    });
    assert.equal(await m.withLock(out, async () => 42), 42);
  } finally { await rm(out, { recursive: true, force: true }); }
});
test('resume retains authoritative paid metadata instead of downgrading to index defaults', async () => {
  const out = await mkdtemp(path.join(os.tmpdir(), 'wx-paid-resume-'));
  try {
    const state = { feed, articles: [entry('a')], pages: [] }, records = {};
    let lookups = 0;
    const client = { review: async e => { lookups++; const r = review(e); r.review.mpInfo.payType = 1; return r; } };
    await m.collectBodies(client, state, records, out, { wait: async () => {}, fetchHTML: async () => '<html>环境异常 完成验证</html>' });
    await m.collectBodies(client, state, records, out, { resume: true, wait: async () => {}, fetchHTML: async () => html });
    assert.equal(lookups, 1); assert.equal(records[entry('a').reviewId].status, 'paid_public_preview'); assert.equal(records[entry('a').reviewId].payType, 1);
  } finally { await rm(out, { recursive: true, force: true }); }
});
test('canonical aliases do not download duplicate body or inflate saved count', async () => {
  const out = await mkdtemp(path.join(os.tmpdir(), 'wx-canonical-'));
  try {
    const state = { feed, articles: [entry('a'), entry('b')], pages: [] }, records = {};
    let bodyCalls = 0;
    const client = { review: async e => { const r = review(e); r.review.mpInfo.doc_url = 'https://mp.weixin.qq.com/s?__biz=MTIzNDU=&mid=123&idx=1'; return r; } };
    await m.collectBodies(client, state, records, out, { wait: async () => {}, fetchHTML: async () => { bodyCalls++; return html; } });
    assert.equal(bodyCalls, 1); assert.equal(records[entry('b').reviewId].status, 'duplicate'); assert.equal(records[entry('b').reviewId].duplicateOf, entry('a').reviewId);
  } finally { await rm(out, { recursive: true, force: true }); }
});
test('resume repairs missing images from saved raw source without requesting article again', async () => {
  const out = await mkdtemp(path.join(os.tmpdir(), 'wx-repair-'));
  try {
    const state = { feed, articles: [entry('a')], pages: [] }, records = {};
    let bodyCalls = 0;
    const source = html.replace('正文', '正文<img src="https://mmbiz.qpic.cn/image">');
    const client = { review: async e => review(e) };
    const base = { wait: async () => {}, fetchHTML: async () => { bodyCalls++; return source; } };
    await m.collectBodies(client, state, records, out, { ...base, fetchImpl: async () => new Response('', { status: 503 }) });
    assert.equal(records[entry('a').reviewId].imageFailures.length, 1);
    await m.collectBodies(client, state, records, out, { ...base, resume: true, fetchImpl: async () => new Response(Buffer.from([137,80,78,71,13,10,26,10,1])) });
    assert.equal(bodyCalls, 1); assert.equal(records[entry('a').reviewId].imageFailures.length, 0); assert.equal(records[entry('a').reviewId].imageCount, 1);
  } finally { await rm(out, { recursive: true, force: true }); }
});
test('ordinary QR exchange requests minimal scope and never logs credentials', async () => {
  const out = await mkdtemp(path.join(os.tmpdir(), 'wx-qr-'));
  const logs = [], requests = [];
  try {
    const fetchImpl = async (url, opts) => {
      const u = new URL(url); requests.push({ url: u, body: opts.body });
      if (u.pathname === '/wxticket') return Response.json({ signature: 'signature', timeStamp: 1 });
      if (u.pathname === '/connect/sdk/qrconnect') { assert.equal(u.searchParams.get('scope'), 'snsapi_userinfo'); return Response.json({ uuid: 'qr-id', qrcode: { qrcodebase64: 'dGVzdA==' } }); }
      if (u.pathname === '/connect/l/qrconnect') return Response.json({ wx_errcode: 405, wx_code: 'one-time' });
      assert.equal(u.pathname, '/login'); assert.equal(JSON.parse(opts.body).code, 'one-time');
      return Response.json({ vid: 1, accessToken: 'LOGIN_SECRET', privateMessage: 'do-not-save' });
    };
    await m.login(path.join(out, 'session.json'), { fetchImpl, wait: async () => {}, log: a => logs.push(a) });
    assert.equal(requests.length, 4); assert.ok(!JSON.stringify(logs).includes('LOGIN_SECRET'));
    const s = JSON.parse(await readFile(path.join(out, 'session.json'), 'utf8'));
    assert.equal(s.privateMessage, undefined); assert.equal(s.accessToken, 'LOGIN_SECRET');
  } finally { await rm(out, { recursive: true, force: true }); }
});
