const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const puppeteer = require('../hyperframes-tools/runtime/node_modules/puppeteer-core');

const project = path.resolve(__dirname, '../wx-redesign');
const frameDir = path.join(__dirname, 'capture');
const mime = {'.html':'text/html; charset=utf-8','.js':'text/javascript','.jpg':'image/jpeg','.wav':'audio/wav','.woff2':'font/woff2'};
const server=http.createServer((req,res)=>{
  const url=new URL(req.url,'http://127.0.0.1');
  if (url.pathname.endsWith('.wav')) {res.writeHead(204).end();return;} // The independent mix is muxed after frame capture.
  const file=url.pathname==='/index.html'?path.join(__dirname,'runtime-debug.html'):path.resolve(project,'.'+decodeURIComponent(url.pathname));
  if ((file.startsWith(project+path.sep)||file===path.join(__dirname,'runtime-debug.html')) && fs.existsSync(file) && fs.statSync(file).isFile()) {
    res.writeHead(200,{'Content-Type':mime[path.extname(file)]||'application/octet-stream'});
    fs.createReadStream(file).pipe(res);
  } else res.writeHead(404).end();
});

async function capture(browser, start, end, url) {
  const page=await browser.newPage();
  await page.setViewport({width:1080,height:1920,deviceScaleFactor:1});
  await page.goto(url,{waitUntil:'load'});
  let ready=false;
  for(let attempt=0;attempt<120 && !ready;attempt++) {
    ready=await page.evaluate(()=>window.__playerReady && typeof window.__player?.renderSeek==='function');
    if(!ready) await new Promise(resolve=>setTimeout(resolve,100));
  }
  if(!ready) throw new Error(`HyperFrames player did not initialize for frame ${start}`);
  await page.evaluate(async()=>{await document.fonts.ready;await Promise.all([...document.images].map(i=>i.decode()));});
  const session=await page.createCDPSession();
  for(let frame=start;frame<end;frame++) {
    await page.evaluate(time=>{window.__hfFlushSync?.();window.__player.renderSeek(time);},frame/30);
    const {data}=await session.send('Page.captureScreenshot',{format:'jpeg',quality:95,fromSurface:true,captureBeyondViewport:false});
    fs.writeFileSync(path.join(frameDir,`frame-${String(frame).padStart(5,'0')}.jpg`),data,'base64');
    if((frame-start)%100===0) console.log(`frames ${start}-${frame} (${end-1} target)`);
  }
  await page.close();
}

async function main() {
  fs.mkdirSync(frameDir,{recursive:true});
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const browser=await puppeteer.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--disable-extensions','--disable-background-timer-throttling','--disable-backgrounding-occluded-windows','--disable-renderer-backgrounding','--hide-scrollbars','--force-color-profile=srgb']});
  try {
    const bounds=process.argv[2]==='test'?[[0,1],[520,521]]:process.argv[2]?[[Number(process.argv[2]),Number(process.argv[3])]]:[[0,520],[520,1040],[1040,1561]];
    await Promise.all(bounds.map(([start,end])=>capture(browser,start,end,`http://127.0.0.1:${server.address().port}/index.html`)));
  } finally {await browser.close();server.close();}
}
main().catch(err=>{console.error(err);server.close();process.exitCode=1;});
