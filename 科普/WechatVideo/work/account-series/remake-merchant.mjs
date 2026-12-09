import { readFile, writeFile, mkdir, copyFile } from 'node:fs/promises';
import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const base = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(base, 'merchant-process');
const original = path.join(base, 'merchant');
const ffmpeg = path.join(base, '../hyperframes-tools/ffmpeg/bin/ffmpeg.exe');
const images = process.argv.slice(2);
if (images.length !== 6 || new Set(images).size !== 6) throw new Error('Expected six distinct source images');
await mkdir(out, { recursive: true });
for (const file of ['gsap.min.js', 'hyperframes.json', 'mix.wav']) {
  await copyFile(path.join(original, file), path.join(out, file));
}
for (const [index, image] of images.entries()) {
  const result = spawnSync(ffmpeg, ['-v', 'error', '-y', '-i', image, '-frames:v', '1', '-q:v', '2',
    path.join(out, `shot-${index}.jpg`)], { stdio: 'inherit' });
  if (result.status !== 0) throw Error(`Picture conversion failed for shot ${index}`);
}
const source = await readFile(path.join(original, 'index.html'), 'utf8');
const css = await readFile(path.join(base, 'merchant-process.css'), 'utf8');
const main = source.match(/<main [^>]+>/)[0];
const audio = source.match(/<audio [^>]+><\/audio>/)[0];
const captions = [...source.matchAll(/<p id="cap[^>]+>[^<]*<\/p>/g)].map(([line]) => line.replace('class="clip cap"', 'class="clip caption"'));
const timings = [...source.matchAll(/<section id="s\d+" class="clip" data-start="([^"]+)" data-duration="([^"]+)"/g)];
const scenes = [
  ['opening full', '进口补剂商家', '一批货，查五处', '从产地证明到瓶身标签', []],
  ['half', '核对 1 / 5', '查产地证明', '先对上同一批货', ['产地证明', '进货记录']],
  ['inset', '核对 2 / 5', '查检测报告', '核对含量和安全指标', ['标签标示', '检测结果']],
  ['full', '核对 3 / 5', '查加工地点', '把实际加工地和标签对照', ['加工地点', '产地标识']],
  ['inset', '核对 4 / 5', '查宣传依据', '详情页和直播稿逐句检查', ['功效描述', '支持材料']],
  ['half', '核对 5 / 5', '查外包装', '核对两地要求，按批次归档', ['原产地要求', '销售地要求']],
];
const script = [];
const content = scenes.map(([layout, kicker, title, sub, pair], i) => {
  const [, start, duration] = timings[i];
  const steps = Array.from({length: 5}, (_, index) =>
    `<div class="${index + 1 < i ? 'done' : index + 1 === i ? 'now' : ''}"></div>`).join('');
  const evidence = pair.length ? `<div class="evidence"><b>${pair[0]}</b><i>↔</i><b>${pair[1]}</b></div>` : '';
  script.push(`tl.fromTo("#shot${i} img",{scale:${layout.includes('full') ? 1.09 : 1.02}},{scale:${layout.includes('full') ? 1.02 : 1.09},duration:${duration},ease:"none"},${start});`);
  if (pair.length) script.push(`tl.fromTo("#shot${i} .evidence b:last-child",{x:18,opacity:0},{x:0,opacity:1,duration:.36,ease:"power2.out"},${Number(start) + .38});`);
  return `<section id="shot${i}" class="clip ${layout}" data-start="${start}" data-duration="${duration}" data-track-index="0">
  <figure class="photo"><img src="shot-${i}.jpg" alt=""></figure>
  <p class="kicker">${kicker}</p>
  <h1 class="headline">${title}<span>${sub}</span></h1>
  ${evidence}
  <div class="steps" aria-hidden="true">${steps}</div>
  <footer class="source">检验检疫与跨境电商</footer>
</section>`;
}).join('\n');
await writeFile(path.join(out, 'index.html'), `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>进口补剂商家的五项自查</title>
<script src="gsap.min.js"></script><style>${css}</style></head><body>
${main}
${content}
${captions.join('\n')}
${audio}
</main><script>window.__timelines={};const tl=gsap.timeline({paused:true});${script.join('\n')}window.__timelines.main=tl;</script>
</body></html>`);
