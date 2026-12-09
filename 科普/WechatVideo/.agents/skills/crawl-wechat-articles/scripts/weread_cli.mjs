#!/usr/bin/env node
import { readFile, mkdir, unlink } from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import { fileURLToPath } from 'node:url';
import { WeReadClient, identify, fetchPublic, readJSON, saveJSON, exportArchive, verifyArchive, publicURL } from './lib/weread.mjs';
import { login, sessionStatus, withLock, syncHistory, collectBodies } from './lib/workflow.mjs';

const help = `微信公众文章直连采集（不启动 RSS 服务）
  node weread_cli.mjs login [--session FILE] [--qr-out FILE] [--timeout 300]
  node weread_cli.mjs status [--session FILE]       本地配置状态，不证明会话仍有效
  node weread_cli.mjs logout [--session FILE]       仅移除本机凭据，不撤销服务器授权
  node weread_cli.mjs identify --url PUBLIC_URL [--html FILE]
  node weread_cli.mjs sync-history --url PUBLIC_URL --out DIR [--max-pages N]
  node weread_cli.mjs crawl --url PUBLIC_URL --out DIR [--resume] [--max-pages N] [--max-bodies N]
  node weread_cli.mjs export --out DIR [--keyword TEXT] [--scope body|title]
  node weread_cli.mjs verify --out DIR
所有登录命令使用普通微信读书扫码。正文与登录凭据分开存储。
历史分页至少间隔75秒；正文请求至少间隔2.5秒。遇验证停止，不自动重复重试。
断点续采沿用同一输出目录；失败后由用户决定是否 --resume。已保存正文不会重复请求。`;
const allowed = new Set(['session', 'qr-out', 'timeout', 'url', 'html', 'out', 'resume', 'max-pages', 'max-bodies', 'keyword', 'scope']);
const emit = value => console.log(JSON.stringify(value));
function args(argv) {
  const [command = 'help', ...rest] = argv, options = {};
  for (let i = 0; i < rest.length; i++) {
    if (!rest[i].startsWith('--')) throw new Error('未知参数：' + rest[i]);
    const key = rest[i].slice(2);
    if (!allowed.has(key)) throw new Error('未知参数：--' + key);
    if (key === 'resume') options[key] = true;
    else if (!rest[i + 1] || rest[i + 1].startsWith('--')) throw new Error('参数缺少值：--' + key);
    else options[key] = rest[++i];
  }
  return { command, options };
}
function positive(value, fallback) {
  if (value === undefined) return fallback;
  const n = Number(value);
  if (!Number.isSafeInteger(n) || n <= 0) throw new Error('数量/超时必须为正整数');
  return n;
}
function needed(o, key) { if (!o[key]) throw new Error('缺少 --' + key); return o[key]; }
async function run() {
  const { command, options: o } = args(process.argv.slice(2));
  if (['help', '--help', '-h'].includes(command)) { console.log(help); return; }
  if (!['login', 'logout', 'status', 'identify', 'sync-history', 'crawl', 'export', 'verify'].includes(command)) throw new Error('未知命令：' + command);
  const privateRoot = path.join(process.env.CODEX_HOME || path.join(os.homedir(), '.codex'), 'private', 'crawl-wechat-articles');
  const sessionFile = path.resolve(o.session || path.join(privateRoot, 'session.json'));
  if (command === 'status') { emit(await sessionStatus(sessionFile)); return; }
  if (command === 'logout') { await unlink(sessionFile).catch(e => { if (e.code !== 'ENOENT') throw e; }); emit({ removedLocalSession: true }); return; }
  if (command === 'login') {
    const skillRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
    if (sessionFile.startsWith(skillRoot + path.sep)) throw new Error('登录凭据不能保存在可发布 skill 目录内');
    await login(sessionFile, { qrFile: o['qr-out'] ? path.resolve(o['qr-out']) : undefined, timeout: positive(o.timeout, 300) * 1000, log: emit });
    return;
  }
  if (command === 'identify') {
    const url = publicURL(needed(o, 'url')).href;
    const html = o.html ? await readFile(path.resolve(o.html), 'utf8') : await fetchPublic(url);
    emit(identify(html, url)); return;
  }
  const out = path.resolve(needed(o, 'out'));
  if (sessionFile.startsWith(out + path.sep) || sessionFile === out) throw new Error('凭据与导出目录必须分离');
  await withLock(out, async () => {
    const metaFile = path.join(out, '历史目录.json');
    let state = await readJSON(metaFile, null);
    if (['export', 'verify'].includes(command)) {
      if (!state) throw new Error('输出目录没有可读取的历史目录');
      if (command === 'verify') { const result = await verifyArchive(out); emit(result); if (result.issueCount) process.exitCode = 1; }
      else { const records = await readJSON(path.join(out, '正文归档状态.json'), {}); const r = await exportArchive(out, state, records, o); emit({ stage: 'exported', discovered: r.discoveredArticleCount, saved: r.savedBodyCount, matched: r.matchedArticleCount, counts: r.counts }); }
      return;
    }
    if (!state) {
      const url = publicURL(needed(o, 'url')).href;
      const feed = identify(await fetchPublic(url), url);
      state = { schemaVersion: 2, feed, articles: [], pages: [], nextOffset: 0, emptyChecks: 0, sourceExhausted: false, historyComplete: false };
      await saveJSON(metaFile, state);
    } else if (!state.feed || (o.url && publicURL(o.url).href !== state.feed.seedURL)) throw new Error('此目录不属于当前种子链接或不是直连版格式；请使用新目录，避免覆盖旧归档');
    if (o.resume) state.stopReason = '';
    const client = new WeReadClient(await readJSON(sessionFile));
    try {
      await client.initialize();
      await syncHistory(client, state, out, { maxPages: positive(o['max-pages'], 1000), log: emit });
      if (command === 'crawl') {
        const records = await readJSON(path.join(out, '正文归档状态.json'), {});
        await collectBodies(client, state, records, out, { resume: !!o.resume, maxBodies: positive(o['max-bodies'], Infinity), log: emit });
      }
    } catch (e) {
      state.lastError = { time: new Date().toISOString(), message: e.message, code: e.code };
      await saveJSON(metaFile, state);
      throw e;
    } finally {
      const records = await readJSON(path.join(out, '正文归档状态.json'), {});
      const r = await exportArchive(out, state, records, o);
      emit({ stage: 'archive_summary', discovered: r.discoveredArticleCount, saved: r.savedBodyCount, counts: r.counts, sourceHistoryExhausted: r.sourceHistoryExhausted, historyComplete: false });
    }
  });
}
run().catch(e => { console.error(JSON.stringify({ error: e.message, code: e.code })); process.exitCode = 1; });
