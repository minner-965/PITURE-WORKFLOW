const path=require('path');
const engineRequire=require('module').createRequire('F:/codex/WechatVideo/work/account-series/remotion-studio/package.json');
const {bundle}=engineRequire('@remotion/bundler');
const {selectComposition,renderMedia}=engineRequire('@remotion/renderer');
(async()=>{const [entry,pub,out]=process.argv.slice(2);const serveUrl=await bundle({entryPoint:entry,publicDir:pub});const browserExecutable='F:/codex/WechatVideo/_kit/apps/Chrome/chrome.exe';const composition=await selectComposition({serveUrl,id:'Shot',browserExecutable});await renderMedia({serveUrl,composition,browserExecutable,codec:'h264',pixelFormat:'yuv420p',crf:15,outputLocation:out,concurrency:2,overwrite:true,muted:true});})().catch(e=>{console.error(e);process.exit(1)});

