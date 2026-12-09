import {createServer} from 'vite';
import {chromium} from 'playwright-core';
import {mkdtemp, mkdir, rm, access, link, stat, rename} from 'node:fs/promises';
import {dirname, resolve, join} from 'node:path';
import {fileURLToPath} from 'node:url';
const root = dirname(fileURLToPath(import.meta.url));
const kit = resolve('F:/codex/WechatVideo/_kit');
const args = process.argv.slice(2);
const replace = args.includes('--replace');
const filtered = args.filter(x => x !== '--replace');
if (filtered.length !== 2 || filtered[0] !== '--output' || !filtered[1].toLowerCase().endsWith('.mp4') || args.length !== filtered.length + Number(replace)) throw Error('Usage: node render.mjs --output <file.mp4> [--replace]');
const output = resolve(process.cwd(), filtered[1]);
await mkdir(dirname(output), {recursive:true});
if (!replace) { try { await access(output); throw Error(`Output already exists: ${output}`); } catch (e) { if (e.code !== 'ENOENT') throw e; } }
const temp = await mkdtemp(join(dirname(output), '.motion-canvas-'));
process.env.MC_OUTPUT = temp;
process.env.MC_CACHE_DIR = join(temp, 'vite-cache');
let server, browser;
try {
  server = await createServer({root, configFile: join(root, 'vite.config.js'), server: {host:'127.0.0.1', port:0, strictPort:false}});
  await server.listen();
  const port = server.httpServer.address().port;
  browser = await chromium.launch({headless:true, executablePath:join(kit,'apps/Chrome/chrome.exe'), args:['--disable-gpu']});
  const page = await browser.newPage();
  page.on('pageerror', e => console.error('Browser error:', e));
  await page.goto(`http://127.0.0.1:${port}/render.html`);
  await page.waitForFunction(() => typeof window.runRender === 'function', null, {timeout:30000});
  await page.evaluate(() => window.runRender());
  const result = join(temp, 'project.mp4');
  if (!(await stat(result)).size) throw Error('Export is empty');
  if (replace) await rename(result, output); else await link(result, output);
  console.log(`Saved ${output}`);
} finally {
  if (browser) await browser.close();
  if (server) await server.close();
  await rm(temp, {recursive:true, force:true});
}
