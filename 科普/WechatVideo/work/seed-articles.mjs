import {fetchPublic,identify,parseArticle} from 'file:///C:/Users/Administrator/.codex/skills/crawl-wechat-articles/scripts/lib/weread.mjs';
import {mkdir,writeFile} from 'node:fs/promises';
await mkdir('work/account-series',{recursive:true});
for(const id of ['aj9diw2iSvz9pHiATXkdnQ','grOoSp3GiwPqJVyh35yRyA']){
 const url='https://mp.weixin.qq.com/s/'+id,html=await fetchPublic(url),feed=identify(html,url),article=parseArticle(html,feed);
 await writeFile(`work/account-series/${id}.json`,JSON.stringify({feed,...article},null,2));
 console.log(feed.account,article.status,article.title,article.publisherTime,article.text?.slice(0,2600));
}
