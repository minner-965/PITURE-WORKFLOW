const puppeteer = require('../hyperframes-tools/runtime/node_modules/puppeteer-core');
async function main() {
  const browser = await puppeteer.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,args:['--disable-extensions','--disable-background-timer-throttling','--autoplay-policy=no-user-gesture-required']});
  try {
    const page=await browser.newPage();
    await page.setViewport({width:1080,height:1920});
    page.on('response',response=>{if(response.status()>=400)console.log('bad',response.status(),response.url())});
    page.on('requestfailed',req=>console.log('failed',req.url(),req.failure()?.errorText));
    page.on('pageerror',err=>console.log('error',String(err)));
    await page.goto(process.argv[2],{waitUntil:'domcontentloaded',timeout:10000});
    for (let attempt=0;attempt<3;attempt++) {
      const state=await page.evaluate(()=>({ready:document.readyState,fonts:document.fonts.status, faces:[...document.fonts].map(f=>[f.family,f.status]),timelines:Object.fromEntries(Object.entries(window.__timelines||{}).map(([id,t])=>[id,t?.duration?.()])),keys:Object.keys(window).filter(k=>k.match(/^__hf(Ready|Player|Render)|^__player/)),imgs:[...document.images].map(i=>[i.getAttribute('src'),i.complete,i.naturalWidth]),audio:[...document.querySelectorAll('audio')].map(a=>[a.readyState,a.networkState])}));
      console.log(JSON.stringify(state));
      await new Promise(resolve=>setTimeout(resolve,600));
    }
  } finally {await browser.close();}
}
main().catch(err=>{console.error(err);process.exitCode=1;});
