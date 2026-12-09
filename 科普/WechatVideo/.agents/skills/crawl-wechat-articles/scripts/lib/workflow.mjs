import { readFile, writeFile, mkdir, open, unlink, rename } from 'node:fs/promises';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { randomUUID, randomInt, createHash } from 'node:crypto';
import { gunzipSync } from 'node:zlib';
import path from 'node:path';
import { sleep, APP_UA, WEB_UA, saveJSON, readJSON, mergePage, resolveReview, fetchPublic, saveArticle, safePath } from './weread.mjs';
const exec = promisify(execFile);
const noLog = () => {};
export async function withLock(out, fn) {
  await mkdir(out, { recursive: true });
  const file = path.join(out, '.archive.lock');
  let handle;
  try { handle = await open(file, 'wx', 0o600); }
  catch (error) { if (error.code === 'EEXIST') throw new Error('输出目录已有 lock 占用；确认旧进程结束后手动移除 .archive.lock'); throw error; }
  await handle.writeFile(String(process.pid)); await handle.close();
  try { return await fn(); } finally { await unlink(file); }
}
export async function saveSession(file, input) {
  const values = {};
  for (const key of ['vid', 'accessToken', 'refreshToken', 'skey', 'deviceId', 'installId']) if (input[key] !== undefined) values[key] = input[key];
  if (!values.vid || !values.accessToken || !values.deviceId) throw new Error('缺少登录凭据，未保存');
  values.savedAt = new Date().toISOString();
  const dir = path.dirname(path.resolve(file));
  await mkdir(dir, { recursive: true, mode: 0o700 });
  const temp = path.resolve(file) + '.tmp';
  await writeFile(temp, '', { mode: 0o600, flag: 'wx' });
  if (process.platform === 'win32') {
    const { stdout } = await exec('whoami.exe', ['/user', '/fo', 'csv', '/nh'], { windowsHide: true });
    const sid = stdout.match(/S-\d+(?:-\d+)+/)?.[0];
    if (!sid) throw new Error('无法确认当前 Windows 用户 SID，未写入会话');
    await exec('icacls.exe', [temp, '/inheritance:r', '/grant:r', '*' + sid + ':F'], { windowsHide: true });
  }
  await writeFile(temp, JSON.stringify(values, null, 2), { mode: 0o600 });
  await rename(temp, path.resolve(file));
}
export async function sessionStatus(file) {
  const s = await readJSON(file, null);
  return { configured: !!(s?.vid && s?.accessToken && s?.deviceId), savedAt: s?.savedAt || null, validityChecked: false };
}
async function json(url, options, fetchImpl, timeout = 25000) {
  const r = await fetchImpl(url, { ...options, redirect: 'error', signal: AbortSignal.timeout(timeout) });
  let d;
  try { d = await r.json(); } catch { throw new Error('登录接口没有返回 JSON'); }
  if (!r.ok) throw new Error('登录接口 HTTP ' + r.status);
  return d;
}
export async function login(sessionFile, { qrFile = path.join(path.dirname(sessionFile), 'login-qr.jpg'), timeout = 300000, log = noLog, fetchImpl = fetch, wait = sleep } = {}) {
  const headers = { 'User-Agent': APP_UA, 'Content-Type': 'application/json; charset=UTF-8' };
  const ticket = await json('https://i.weread.qq.com/wxticket?nonceStr=weread', { headers }, fetchImpl);
  if (!ticket.signature || !ticket.timeStamp) throw new Error('无法获取登录票据');
  const q = new URLSearchParams({ appid: 'wxab9b71ad2b90ff34', noncestr: 'weread', timestamp: String(ticket.timeStamp), scope: 'snsapi_userinfo', signature: ticket.signature });
  const qr = await json('https://open.weixin.qq.com/connect/sdk/qrconnect?' + q, { headers }, fetchImpl);
  if (!qr.uuid || !qr.qrcode?.qrcodebase64) throw new Error('无法生成微信读书二维码');
  await mkdir(path.dirname(qrFile), { recursive: true });
  await writeFile(qrFile, Buffer.from(qr.qrcode.qrcodebase64, 'base64'), { mode: 0o600 });
  log({ stage: 'qr_ready', qrFile, scope: 'snsapi_userinfo' });
  const deviceId = randomUUID().replaceAll('-', ''), installId = randomUUID();
  const start = Date.now();
  while (Date.now() - start < timeout) {
    let r;
    try { r = await json('https://long.open.weixin.qq.com/connect/l/qrconnect?f=json&uuid=' + encodeURIComponent(qr.uuid), { headers: { 'User-Agent': WEB_UA } }, fetchImpl, 30000); }
    catch (e) { if (['TimeoutError', 'AbortError'].includes(e.name)) continue; throw e; }
    const code = r.wx_errcode ?? r.errcode;
    if ([402, 403].includes(code)) throw new Error('二维码已过期或授权被拒绝');
    if (code === 405) {
      if (!r.wx_code) throw new Error('登录确认缺少授权码');
      const timestamp = Date.now(), random = randomInt(0, 1000);
      const payload = { code: r.wx_code, deviceId, trackId: '', timestamp, random, signature: createHash('sha256').update(String(timestamp) + deviceId + random).digest('hex'), wxToken: 1, appFirstInstall: 0, virtualChannelId: '', installId, isFromQrcode: 1, isAutoLogout: 0, deviceName: 'Android', deviceType: 1 };
      const s = await json('https://i.weread.qq.com/login', { method: 'POST', headers, body: JSON.stringify(payload) }, fetchImpl);
      if (!s.vid || !s.accessToken) throw new Error('微信读书登录交换失败，code=' + String(s.errcode ?? 'unknown'));
      await saveSession(sessionFile, { ...s, deviceId, installId });
      await unlink(qrFile).catch(() => {});
      log({ stage: 'authenticated', sessionSavedLocally: true });
      return;
    }
    log({ stage: code === 404 ? 'scanned_waiting_confirmation' : 'waiting_scan', code });
    await wait(1500);
  }
  throw new Error('扫码登录超时');
}
export async function syncHistory(client, state, out, { wait = sleep, log = noLog, maxPages = 1000 } = {}) {
  await mkdir(path.join(out, 'history-pages'), { recursive: true });
  while (!state.sourceExhausted && !state.stopReason && maxPages-- > 0) {
    const delay = Math.max(0, 75000 - (Date.now() - Date.parse(state.lastRequestedAt || '1970-01-01')));
    if (delay) await wait(delay);
    const offset = state.nextOffset;
    const response = await client.chapters(state.feed, state);
    const requestedAt = new Date().toISOString();
    const added = mergePage(state, response.data, state.feed, requestedAt);
    await saveJSON(path.join(out, 'history-pages', 'page-' + String(state.pages.length).padStart(4, '0') + '.json'), { offset, requestedAt, data: response });
    await saveJSON(path.join(out, '历史目录.json'), state);
    log({ stage: 'history_page', page: state.pages.length, returned: response.data.length, added, total: state.articles.length, sourceExhausted: state.sourceExhausted });
  }
  return state;
}
export async function collectBodies(client, state, records, out, { resume = false, wait = sleep, log = noLog, fetchHTML = fetchPublic, fetchImpl = fetch, maxBodies = Infinity } = {}) {
  if (state.bodyStopReason && !resume) { log({ stage: 'paused', reason: state.bodyStopReason, explicitResumeRequired: true }); return; }
  if (resume) state.bodyStopReason = '';
  for (const dir of ['html', 'text', 'markdown', 'raw', 'images']) await mkdir(path.join(out, dir), { recursive: true });
  let technicalFailures = 0, attempted = 0;
  for (const original of state.articles) {
    const previous = records[original.reviewId];
    const repair = !!(previous?.htmlFile && resume && previous.imageFailures?.length);
    if ((previous?.htmlFile && !repair) || ['paid_metadata_only', 'unavailable'].includes(previous?.status)) continue;
    if (previous && !resume) continue;
    if (attempted >= maxBodies) break;
    let entry = { ...original, account: state.feed.account, biz: state.feed.biz };
    try {
      entry = previous?.urlVerified ? { ...entry, ...previous, account: state.feed.account, biz: state.feed.biz } : { ...resolveReview(await client.review(original), entry, state.feed), account: state.feed.account, biz: state.feed.biz };
    } catch (e) {
      records[original.reviewId] = { ...entry, status: 'resolution_failed', reason: e.message };
      state.bodyStopReason = '正式原文链接解析失败；已停止，避免继续使用无效会话或错误身份';
      await saveJSON(path.join(out, '正文归档状态.json'), records); break;
    }
    const canonical = Object.values(records).find(a => a.reviewId !== entry.reviewId && a.articleKey === entry.articleKey && a.htmlFile);
    if (canonical) {
      records[entry.reviewId] = { ...entry, status: 'duplicate', duplicateOf: canonical.reviewId, reason: '同一 biz:mid:idx 已归档；保留索引别名，不重复下载正文' };
      await saveJSON(path.join(out, '正文归档状态.json'), records);
      continue;
    }
    const history = previous ? [...(previous.attemptHistory || []), { status: previous.status, reason: previous.reason, time: previous.attemptedAt }] : [];
    await wait(2500);
    attempted++;
    try {
      const source = repair ? gunzipSync(await readFile(safePath(out, previous.rawFile))).toString('utf8') : await fetchHTML(entry.url);
      records[entry.reviewId] = { ...await saveArticle(out, entry, source, { fetchImpl }), attemptHistory: history, attemptedAt: new Date().toISOString() };
      technicalFailures = 0;
    } catch (e) {
      records[entry.reviewId] = repair ? { ...previous, imageRepairFailure: e.message } : { ...entry, status: e.code === 'CAPTCHA' ? 'captcha' : 'failed', reason: e.message, bodyAttempted: true, attemptHistory: history, attemptedAt: new Date().toISOString() };
      technicalFailures++;
      if (e.code === 'CAPTCHA' || e.code === 429) state.bodyStopReason = '遇到微信验证或频率限制，已立即停止；正常访问恢复后由用户决定是否 --resume';
      else if (technicalFailures >= 3) state.bodyStopReason = '连续三次技术读取失败，已停止；请检查网络或源站状态';
    }
    await saveJSON(path.join(out, '正文归档状态.json'), records);
    await saveJSON(path.join(out, '历史目录.json'), state);
    log({ stage: 'body', attempted, total: state.articles.length, status: records[entry.reviewId].status });
    if (state.bodyStopReason) break;
  }
  await saveJSON(path.join(out, '历史目录.json'), state);
}
