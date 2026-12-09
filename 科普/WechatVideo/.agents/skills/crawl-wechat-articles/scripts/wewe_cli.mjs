#!/usr/bin/env node

import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import {
  access,
  mkdir,
  open,
  readFile,
  stat,
  writeFile,
} from 'node:fs/promises';
import { constants as fsConstants, readFileSync } from 'node:fs';
import path from 'node:path';

function parseArgs(argv) {
  const command = argv[0] ?? 'help';
  const options = {};
  for (let index = 1; index < argv.length; index += 1) {
    const token = argv[index];
    if (!token.startsWith('--')) continue;
    const [rawKey, inlineValue] = token.slice(2).split('=', 2);
    if (inlineValue !== undefined) {
      options[rawKey] = inlineValue;
    } else if (argv[index + 1] && !argv[index + 1].startsWith('--')) {
      options[rawKey] = argv[++index];
    } else {
      options[rawKey] = true;
    }
  }
  return { command, options };
}

function asNumber(value, fallback) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function asBoolean(value, fallback = false) {
  if (value === undefined) return fallback;
  if (value === true) return true;
  return !['0', 'false', 'no', 'off'].includes(String(value).toLowerCase());
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function emitJson(value) {
  await new Promise((resolve, reject) => {
    process.stdout.write(`${JSON.stringify(value)}\n`, (error) =>
      error ? reject(error) : resolve(),
    );
  });
}

async function exists(filePath) {
  try {
    await access(filePath, fsConstants.F_OK);
    return true;
  } catch {
    return false;
  }
}

function requireOption(options, key) {
  const value = options[key];
  if (value === undefined || value === true || String(value).trim() === '') {
    throw new Error(`缺少参数 --${key}`);
  }
  return String(value).trim();
}

function resolveRepo(options, required = true) {
  const candidates = [
    options.repo,
    process.env.WEWE_RSS_HOME,
    process.cwd(),
  ].filter(Boolean);
  for (const candidate of candidates) {
    const repo = path.resolve(String(candidate));
    try {
      const packageJson = path.join(repo, 'package.json');
      const raw = readFileSync(packageJson, 'utf8');
      if (JSON.parse(raw).name === 'wewe-rss') return repo;
    } catch {
      // Try the next candidate.
    }
  }
  if (required) {
    throw new Error('没有找到 WeWe RSS 项目。请传入 --repo，或设置 WEWE_RSS_HOME。');
  }
  return null;
}

function serverContext(options) {
  const port = asNumber(options.port ?? process.env.WEWE_RSS_PORT, 4000);
  const host = String(options.host ?? process.env.WEWE_RSS_HOST ?? '127.0.0.1');
  const baseUrl = String(
    options.server ?? process.env.WEWE_RSS_SERVER ?? `http://${host}:${port}`,
  ).replace(/\/$/, '');
  const auth = String(options.auth ?? process.env.WEWE_RSS_AUTH ?? 'local');
  return { port, host, baseUrl, auth };
}

async function fetchJson(url, init = {}, timeoutMs = 60_000) {
  const response = await fetch(url, {
    ...init,
    signal: AbortSignal.timeout(timeoutMs),
  });
  const text = await response.text();
  let data;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    throw new Error(`${response.status} ${response.statusText}: ${text.slice(0, 300)}`);
  }
  if (!response.ok) {
    throw new Error(`${response.status} ${response.statusText}: ${JSON.stringify(data)}`);
  }
  return data;
}

async function trpcCall(context, procedure, type, input) {
  const envelope = { json: input === undefined ? null : input };
  const headers = { authorization: context.auth };
  let url = `${context.baseUrl}/trpc/${procedure}`;
  const init = { headers };
  if (type === 'query') {
    url += `?input=${encodeURIComponent(JSON.stringify(envelope))}`;
  } else {
    init.method = 'POST';
    init.headers['content-type'] = 'application/json';
    init.body = JSON.stringify(envelope);
  }
  const body = await fetchJson(url, init, 130_000);
  if (body?.error) {
    const message = body.error.json?.message ?? body.error.message ?? JSON.stringify(body.error);
    throw new Error(`${procedure}: ${message}`);
  }
  return body?.result?.data?.json ?? body?.result?.data ?? body;
}

function repoPaths(repo) {
  return {
    serverDir: path.join(repo, 'apps', 'server'),
    entry: path.join(repo, 'apps', 'server', 'dist', 'main.js'),
    database: path.join(repo, 'apps', 'server', 'data', 'wewe-rss.db'),
    logs: path.join(repo, 'logs'),
    pidFile: path.join(repo, 'pids', 'wewe-rss.pid'),
  };
}

async function readPid(pidFile) {
  try {
    const value = Number((await readFile(pidFile, 'utf8')).trim());
    return Number.isInteger(value) && value > 0 ? value : null;
  } catch {
    return null;
  }
}

function isProcessRunning(pid) {
  if (!pid) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

async function health(context) {
  try {
    const response = await fetch(`${context.baseUrl}/feeds/`, {
      signal: AbortSignal.timeout(3000),
    });
    return response.ok;
  } catch {
    return false;
  }
}

async function startServer(options) {
  const repo = resolveRepo(options);
  const paths = repoPaths(repo);
  const context = serverContext(options);
  if (!(await exists(paths.entry))) {
    throw new Error(`后端尚未构建：${paths.entry}。先运行 prepare_wewe.ps1。`);
  }
  const currentPid = await readPid(paths.pidFile);
  if (isProcessRunning(currentPid) && (await health(context))) {
    await emitJson({ running: true, pid: currentPid, server: context.baseUrl });
    return { ...context, repo, pid: currentPid };
  }

  await mkdir(paths.logs, { recursive: true });
  await mkdir(path.dirname(paths.pidFile), { recursive: true });
  await mkdir(path.dirname(paths.database), { recursive: true });
  const stdout = await open(path.join(paths.logs, 'server.out.log'), 'a');
  const stderr = await open(path.join(paths.logs, 'server.err.log'), 'a');
  const child = spawn(process.execPath, ['dist/main.js'], {
    cwd: paths.serverDir,
    detached: true,
    windowsHide: true,
    stdio: ['ignore', stdout.fd, stderr.fd],
    env: {
      ...process.env,
      NODE_ENV: 'production',
      HOST: context.host,
      PORT: String(context.port),
      DATABASE_URL: 'file:../data/wewe-rss.db',
      DATABASE_TYPE: 'sqlite',
      AUTH_CODE: context.auth,
      SERVER_ORIGIN_URL: context.baseUrl,
      FEED_MODE: String(options['feed-mode'] ?? 'fulltext'),
      ENABLE_CLEAN_HTML: String(options['clean-html'] ?? 'true'),
      UPDATE_DELAY_TIME: String(options['update-delay'] ?? 75),
      CRON_EXPRESSION: String(options.cron ?? '35 5,17 * * *'),
      PLATFORM_URL: String(options.platform ?? 'https://weread.111965.xyz'),
    },
  });
  child.unref();
  await stdout.close();
  await stderr.close();
  await writeFile(paths.pidFile, `${child.pid}\n`, 'ascii');

  for (let attempt = 1; attempt <= 30; attempt += 1) {
    if (await health(context)) {
      await emitJson({ running: true, pid: child.pid, server: context.baseUrl });
      return { ...context, repo, pid: child.pid };
    }
    await sleep(500);
  }
  throw new Error(`服务启动失败。检查 ${paths.logs}`);
}

async function stopServer(options) {
  const repo = resolveRepo(options);
  const paths = repoPaths(repo);
  const pid = await readPid(paths.pidFile);
  if (!pid || !isProcessRunning(pid)) {
    await emitJson({ running: false, stopped: false });
    return;
  }
  process.kill(pid, 'SIGTERM');
  for (let attempt = 0; attempt < 30 && isProcessRunning(pid); attempt += 1) {
    await sleep(100);
  }
  await writeFile(paths.pidFile, '', 'ascii').catch(() => {});
  await emitJson({ running: false, stopped: true, pid });
}

async function listAccounts(context) {
  return trpcCall(context, 'account.list', 'query', {});
}

async function writeQrSvg(repo, scanUrl, outputPath) {
  const scopedRequire = createRequire(path.join(repo, 'apps', 'web', 'package.json'));
  const React = scopedRequire('react');
  const { QRCodeSVG } = scopedRequire('qrcode.react');
  const { renderToStaticMarkup } = scopedRequire('react-dom/server');
  const svg = renderToStaticMarkup(
    React.createElement(QRCodeSVG, { value: scanUrl, size: 320, level: 'M' }),
  );
  await mkdir(path.dirname(outputPath), { recursive: true });
  await writeFile(outputPath, `${svg}\n`, 'utf8');
}

async function login(options) {
  const repo = resolveRepo(options);
  const context = serverContext(options);
  const created = await trpcCall(context, 'platform.createLoginUrl', 'mutation');
  const qrOut = path.resolve(
    String(options['qr-out'] ?? path.join(repo, 'data', 'weread-login.svg')),
  );
  await writeQrSvg(repo, created.scanUrl, qrOut);
  console.log(JSON.stringify({ action: 'scan', qr: qrOut, scanUrl: created.scanUrl }));
  const timeoutSeconds = asNumber(options.timeout, 120);
  const deadline = Date.now() + timeoutSeconds * 1000;
  while (Date.now() < deadline) {
    const result = await trpcCall(context, 'platform.getLoginResult', 'query', {
      id: created.uuid,
    });
    if (result?.vid && result?.token) {
      const account = await trpcCall(context, 'account.add', 'mutation', {
        id: String(result.vid),
        name: result.username,
        token: result.token,
        status: 1,
      });
      console.log(JSON.stringify({ action: 'logged-in', id: account.id, name: account.name }));
      return;
    }
    if (result?.message) throw new Error(`登录失败：${result.message}`);
    await sleep(2000);
  }
  throw new Error(`登录超时（${timeoutSeconds} 秒）`);
}

async function publicFeeds(context) {
  return fetchJson(`${context.baseUrl}/feeds/`);
}

async function resolveFeed(context, selector) {
  const feeds = await publicFeeds(context);
  const exact = feeds.find((item) => item.id === selector || item.name === selector);
  if (exact) return exact;
  const partial = feeds.filter(
    (item) => item.id?.includes(selector) || item.name?.includes(selector),
  );
  if (partial.length === 1) return partial[0];
  throw new Error(
    `无法唯一匹配公众号“${selector}”。当前公众号：${feeds
      .map((item) => `${item.name}(${item.id})`)
      .join('、')}`,
  );
}

async function addFeed(options) {
  const context = serverContext(options);
  const articleUrl = requireOption(options, 'url');
  if (!articleUrl.startsWith('https://mp.weixin.qq.com/s/')) {
    throw new Error('--url 必须是公开微信文章链接 https://mp.weixin.qq.com/s/...');
  }
  const results = await trpcCall(context, 'platform.getMpInfo', 'mutation', {
    wxsLink: articleUrl,
  });
  const item = results?.[0];
  if (!item) throw new Error('未能从文章链接识别公众号');
  await trpcCall(context, 'feed.add', 'mutation', {
    id: item.id,
    mpName: item.name,
    mpCover: item.cover,
    mpIntro: item.intro,
    updateTime: item.updateTime,
    status: 1,
  });
  await trpcCall(context, 'feed.refreshArticles', 'mutation', { mpId: item.id });
  const feed = { id: item.id, name: item.name };
  console.log(JSON.stringify({ action: 'feed-added', ...feed }));
  return feed;
}

async function articleCount(context, feedId) {
  const result = await trpcCall(context, 'article.list', 'query', {
    limit: 1000,
    mpId: feedId,
  });
  return result.items?.length ?? 0;
}

async function syncHistoryByFeed(context, feed, options) {
  await trpcCall(context, 'feed.getHistoryArticles', 'mutation', { mpId: feed.id });
  const wait = asBoolean(options.wait, true);
  if (!wait) {
    console.log(JSON.stringify({ action: 'history-started', feed }));
    return;
  }
  const timeoutMinutes = asNumber(options['timeout-minutes'], 60);
  const deadline = Date.now() + timeoutMinutes * 60_000;
  let observedRunning = false;
  while (Date.now() < deadline) {
    const progress = await trpcCall(context, 'feed.getInProgressHistoryMp', 'query');
    const count = await articleCount(context, feed.id);
    if (progress?.id === feed.id) {
      observedRunning = true;
      console.log(JSON.stringify({ action: 'history-progress', page: progress.page, count }));
    } else if (observedRunning || !progress?.id) {
      const details = await trpcCall(context, 'feed.byId', 'query', feed.id);
      console.log(
        JSON.stringify({
          action: 'history-complete',
          count,
          hasHistory: details.hasHistory,
        }),
      );
      return;
    }
    await sleep(10_000);
  }
  throw new Error(`历史同步超过 ${timeoutMinutes} 分钟`);
}

function safeName(value, maxLength = 100) {
  return (
    String(value)
      .replace(/[<>:"/\\|?*\u0000-\u001F]/g, '_')
      .replace(/[. ]+$/g, '')
      .trim() || '未命名'
  ).slice(0, maxLength);
}

function csvCell(value) {
  return `"${String(value ?? '').replaceAll('"', '""')}"`;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function htmlToText(html) {
  return String(html)
    .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, '')
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/p\s*>|<\/section\s*>|<\/div\s*>/gi, '\n')
    .replace(/<[^>]+>/g, '')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&#(?:x([0-9a-f]+)|(\d+));/gi, (_, hex, dec) =>
      String.fromCodePoint(Number.parseInt(hex ?? dec, hex ? 16 : 10)),
    )
    .replace(/[\u200B-\u200D\uFEFF]/g, '')
    .replace(/[ \t]+/g, ' ')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function normalize(value) {
  return String(value).replace(/\s+/g, '').toLocaleLowerCase('zh-CN');
}

function countOccurrences(text, keyword) {
  let count = 0;
  let cursor = 0;
  while ((cursor = text.indexOf(keyword, cursor)) !== -1) {
    count += 1;
    cursor += keyword.length;
  }
  return count;
}

function snippet(text, keyword, radius = 70) {
  const compact = normalize(text);
  const index = compact.indexOf(keyword);
  if (index < 0) return '';
  const start = Math.max(0, index - radius);
  const end = Math.min(compact.length, index + keyword.length + radius);
  return `${start > 0 ? '…' : ''}${compact.slice(start, end)}${end < compact.length ? '…' : ''}`;
}

async function metadataArticles(context, feedId, pageSize = 200) {
  const articles = [];
  for (let page = 1; ; page += 1) {
    const jsonFeed = await fetchJson(
      `${context.baseUrl}/feeds/${encodeURIComponent(feedId)}.json?limit=${pageSize}&page=${page}&mode=metadata`,
    );
    const items = Array.isArray(jsonFeed.items) ? jsonFeed.items : [];
    articles.push(
      ...items.map((item, itemIndex) => ({
        ...item,
        position: (page - 1) * pageSize + itemIndex + 1,
      })),
    );
    if (items.length < pageSize) break;
  }
  return articles;
}

async function bodyFromFeed(context, feedId, item) {
  const jsonFeed = await fetchJson(
    `${context.baseUrl}/feeds/${encodeURIComponent(feedId)}.json?limit=1&page=${item.position}&mode=fulltext`,
  );
  const full = jsonFeed.items?.[0];
  const content = String(full?.content_html ?? '');
  if (
    !full ||
    full.title !== item.title ||
    content.length < 500 ||
    !content.includes('rich_media_content') ||
    content.includes('获取全文失败') ||
    content.includes('captcha.gtimg.com/TCaptcha.js')
  ) {
    throw new Error('未返回有效正文');
  }
  return `<!doctype html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n<title>${escapeHtml(item.title)}</title>\n</head>\n<body>\n${content}\n</body>\n</html>\n`;
}

async function exportMatches(context, feed, options) {
  const keywordRaw = requireOption(options, 'keyword');
  const keyword = normalize(keywordRaw);
  const scope = String(options.scope ?? 'body').toLowerCase();
  if (!['title', 'body'].includes(scope)) throw new Error('--scope 只能是 title 或 body');
  const articles = await metadataArticles(
    context,
    feed.id,
    asNumber(options['page-size'], 200),
  );
  const runDate = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
  const outputRoot = path.resolve(String(options.out ?? path.join(process.cwd(), '导出结果')));
  const outputDir = path.join(
    outputRoot,
    `${safeName(feed.name)}_${scope === 'body' ? '正文提及' : '标题包含'}${safeName(
      keywordRaw,
    )}_${runDate}`,
  );
  const htmlDir = path.join(outputDir, 'html');
  const cacheDir = path.join(outputDir, '.body-cache');
  await mkdir(htmlDir, { recursive: true });
  await mkdir(cacheDir, { recursive: true });

  const records = [];
  const failures = [];
  let attemptedBodyCount = 0;
  const delayMs = asNumber(options['delay-ms'], 250);
  for (let index = 0; index < articles.length; index += 1) {
    const item = articles[index];
    const titleMatches = normalize(item.title).includes(keyword);
    if (scope === 'title' && !titleMatches) {
      if ((index + 1) % 10 === 0 || index + 1 === articles.length) {
        console.log(
          JSON.stringify({
            action: 'scan-progress',
            scanned: index + 1,
            total: articles.length,
            matched: records.length,
            failed: failures.length,
          }),
        );
      }
      continue;
    }
    attemptedBodyCount += 1;
    const id = String(item.id ?? item.url ?? item.position).split('/').pop();
    const cachePath = path.join(cacheDir, `${item.position}_${safeName(id, 40)}.html`);
    let html;
    try {
      if (await exists(cachePath)) {
        html = await readFile(cachePath, 'utf8');
      } else {
        html = await bodyFromFeed(context, feed.id, item);
        await writeFile(cachePath, html, 'utf8');
      }
      const text = htmlToText(html);
      const occurrences = countOccurrences(normalize(text), keyword);
      const matched = scope === 'title' ? true : occurrences > 0;
      if (matched) {
        const publishedValue = item.date_published ?? item.date_modified;
        const published = publishedValue ? new Date(publishedValue) : null;
        const publishedDate =
          published && !Number.isNaN(published.valueOf())
            ? published.toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' })
            : '日期未知';
        const htmlFile = path.join(
          'html',
          `${publishedDate}_${safeName(item.title, 85)}_${safeName(id, 24)}.html`,
        );
        await writeFile(path.join(outputDir, htmlFile), html, 'utf8');
        records.push({
          publishedDate,
          title: item.title,
          bodyOccurrences: occurrences,
          snippet: occurrences ? snippet(text, keyword) : '',
          url: item.url,
          htmlFile,
        });
        console.log(JSON.stringify({ action: 'match', index: records.length, title: item.title }));
      }
    } catch (error) {
      failures.push({
        position: item.position,
        title: item.title,
        url: item.url,
        error: error instanceof Error ? error.message : String(error),
      });
    }
    if ((index + 1) % 10 === 0 || index + 1 === articles.length) {
      console.log(
        JSON.stringify({
          action: 'scan-progress',
          scanned: index + 1,
          total: articles.length,
          matched: records.length,
          failed: failures.length,
        }),
      );
    }
    if (index + 1 < articles.length) await sleep(delayMs);
  }

  const result = {
    generatedAt: new Date().toISOString(),
    account: feed.name,
    feedId: feed.id,
    keyword: keywordRaw,
    scope,
    scannedArticleCount: articles.length,
    attemptedBodyCount,
    successfulBodyCount: attemptedBodyCount - failures.length,
    failedBodyCount: failures.length,
    matchedArticleCount: records.length,
    articles: records,
    failures,
  };
  await writeFile(
    path.join(outputDir, '检索结果.json'),
    `${JSON.stringify(result, null, 2)}\n`,
    'utf8',
  );
  const csv = [
    ['发布日期', '标题', '正文出现次数', '命中片段', '文章链接', '本地HTML'],
    ...records.map((item) => [
      item.publishedDate,
      item.title,
      item.bodyOccurrences,
      item.snippet,
      item.url,
      item.htmlFile,
    ]),
  ]
    .map((row) => row.map(csvCell).join(','))
    .join('\r\n');
  await writeFile(path.join(outputDir, '检索结果.csv'), `\uFEFF${csv}\r\n`, 'utf8');
  const markdown = [
    `# ${feed.name}：${scope === 'body' ? '正文提及' : '标题包含'}“${keywordRaw}”`,
    '',
    `- 历史文章：${articles.length}`,
    `- 正文读取尝试：${attemptedBodyCount}`,
    `- 正文读取成功：${attemptedBodyCount - failures.length}`,
    `- 正文读取失败：${failures.length}`,
    `- 命中文章：${records.length}`,
    '',
    ...records.flatMap((item, index) => [
      `## ${index + 1}. ${item.title}`,
      '',
      `- 发布日期：${item.publishedDate}`,
      `- 正文出现次数：${item.bodyOccurrences}`,
      `- 原文：${item.url}`,
      `- 本地全文：${item.htmlFile}`,
      item.snippet ? `- 命中片段：${item.snippet}` : '',
      '',
    ]),
  ].join('\n');
  await writeFile(path.join(outputDir, '检索索引.md'), `${markdown}\n`, 'utf8');
  console.log(
    JSON.stringify({
      action: 'export-complete',
      outputDir,
      scannedArticleCount: result.scannedArticleCount,
      attemptedBodyCount: result.attemptedBodyCount,
      successfulBodyCount: result.successfulBodyCount,
      failedBodyCount: result.failedBodyCount,
      matchedArticleCount: result.matchedArticleCount,
    }),
  );
  return result;
}

function printHelp() {
  console.log(`
Headless WeWe RSS CLI

Common options:
  --repo PATH          WeWe RSS repository (or WEWE_RSS_HOME)
  --server URL         Server URL (default http://127.0.0.1:4000)
  --auth CODE          tRPC auth code (default local)

Commands:
  start                Start the backend without the dashboard
  stop                 Stop the backend
  status               Print backend status
  accounts             List reading accounts (tokens are never returned)
  login                Create QR SVG, wait for scan, and save the account
  feeds                List subscribed public accounts
  add --url URL        Add a public account from an article URL
  sync-history --feed ID_OR_NAME [--wait true]
  export --feed ID_OR_NAME --keyword TEXT [--scope body|title] [--out DIR]
  crawl --url URL --keyword TEXT [--scope body|title] [--out DIR]

Body export uses .body-cache. If failedBodyCount is non-zero, restart the
server and rerun the same export command; only failed bodies are fetched again.
`);
}

async function main() {
  const { command, options } = parseArgs(process.argv.slice(2));
  const context = serverContext(options);
  switch (command) {
    case 'start':
      await startServer(options);
      break;
    case 'stop':
      await stopServer(options);
      break;
    case 'status': {
      const repo = resolveRepo(options, false);
      const pid = repo ? await readPid(repoPaths(repo).pidFile) : null;
      console.log(
        JSON.stringify({
          running: await health(context),
          pid: isProcessRunning(pid) ? pid : null,
          server: context.baseUrl,
        }),
      );
      break;
    }
    case 'accounts':
      console.log(JSON.stringify(await listAccounts(context), null, 2));
      break;
    case 'login':
      await login(options);
      break;
    case 'feeds':
      console.log(JSON.stringify(await publicFeeds(context), null, 2));
      break;
    case 'add':
      await addFeed(options);
      break;
    case 'sync-history': {
      const feed = await resolveFeed(context, requireOption(options, 'feed'));
      await syncHistoryByFeed(context, feed, options);
      break;
    }
    case 'export': {
      const feed = await resolveFeed(context, requireOption(options, 'feed'));
      await exportMatches(context, feed, options);
      break;
    }
    case 'crawl': {
      const feed = await addFeed(options);
      await syncHistoryByFeed(context, feed, { ...options, wait: true });
      await exportMatches(context, feed, options);
      break;
    }
    case 'help':
    default:
      printHelp();
  }
}

main().catch((error) => {
  console.error(JSON.stringify({ error: error instanceof Error ? error.message : String(error) }));
  process.exitCode = 1;
});
