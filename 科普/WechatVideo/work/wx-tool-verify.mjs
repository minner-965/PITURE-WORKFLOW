import { readFile, writeFile } from 'node:fs/promises';
import { parseArticle } from 'file:///C:/Users/Administrator/.codex/skills/crawl-wechat-articles/scripts/lib/weread.mjs';
const html = await readFile('work/wx-full.html', 'utf8');
const a = parseArticle(html, {biz:'MzA3NTM5NjI0OA==', articleKey:'MzA3NTM5NjI0OA==:2663979749:1'});
if (a.status !== 'public_body' || a.text.length < 500) throw Error('Article did not pass validation');
await writeFile('work/wx-tool-verified-body.txt', a.text);
console.log(JSON.stringify({title:a.title,status:a.status,characters:a.text.length,published:a.publisherTime ? new Date(a.publisherTime*1000).toISOString().slice(0,10) : null}));

