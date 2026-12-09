import json,torch,numpy as np,hashlib,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent));from ggufutil import GG
root=Path(r'F:\codex\矩阵制片\内容生产数据\工厂音色训练\20261202-杨平新录\素材核查\原生音色备选'); records=json.loads((root/'frontends.json').read_text('utf8'));base=GG(root/'base.gguf'); B=base.embed(); assert base.stored==base.calc_crc(); V=[]; indices=[]
for i,r in enumerate(records):
 if abs(r['source_start']-84.188)<0.001:continue
 g=GG(r['prompt']);assert g.stored==g.calc_crc();V.append(g.embed());indices.append(i)
neg=[]
for p in sorted(root.glob('negative-zhen-*.gguf')):
 g=GG(p);assert g.stored==g.calc_crc();neg.append(g.embed())
X=torch.tensor(np.array(V),dtype=torch.float32); N=torch.tensor(np.array(neg),dtype=torch.float32); b=torch.tensor(B,dtype=torch.float32);xn=torch.nn.functional.normalize(X,dim=1);nn=torch.nn.functional.normalize(N,dim=1);bn=torch.nn.functional.normalize(b,dim=0)
def fit(x,epochs=400):
 p=torch.nn.Parameter(bn.clone());opt=torch.optim.Adam([p],lr=.01)
 for _ in range(epochs):
  opt.zero_grad();z=torch.nn.functional.normalize(p,dim=0);positive=((x@z-1)**2).mean();negative=torch.nn.functional.softplus(5*(nn@z)).mean()/5;anchor=((z-bn)**2).sum();loss=positive+0.08*negative+0.12*anchor;loss.backward();opt.step()
 return torch.nn.functional.normalize(p.detach(),dim=0)
def scores(z,x):return {'positive_mean':float((x@z).mean()),'negative_mean':float((nn@z).mean()),'positive_min':float((x@z).min())}
cv=[]
for f in range(3):
 train=torch.tensor([i%3!=f for i in range(len(indices))]);val=~train;z=fit(xn[train]);cv.append({'fold':f,'baseline':scores(bn,xn[val]),'trained':scores(z,xn[val])})
z=fit(xn);vector=z.numpy()*np.linalg.norm(B);base.put_embedding(vector,root/'contrast-adapted.gguf');g=GG(root/'contrast-adapted.gguf');assert g.stored==g.calc_crc();hold={}
for p in root.glob('val-*.gguf'):
 w=GG(p).embed();w=w/np.linalg.norm(w);hold[p.name]={'baseline':float(np.dot(B/np.linalg.norm(B),w)),'trained':float(np.dot(vector/np.linalg.norm(vector),w))}
result={'method':'supervised optimized 192-d vector; cosine positive + smooth nonzero negative penalty + anchored regularization; no flow model weights updated','positive_count':len(indices),'negative_count':len(neg),'train_excludes_source_clip_84_188':True,'cross_validation':cv,'unseen_holdout':hold,'baseline_train':scores(bn,xn),'adapted_train':scores(z,xn),'cosine_change':float(np.dot(B/np.linalg.norm(B),vector/np.linalg.norm(vector))),'base_sha256':hashlib.sha256((root/'base.gguf').read_bytes()).hexdigest(),'adapted_sha256':hashlib.sha256((root/'contrast-adapted.gguf').read_bytes()).hexdigest(),'crc32':hex(g.stored),'non_embedding_tensors_unchanged':all(base.data(k)==g.data(k) for k in ('feat','tokens','text'))}
(root/'contrast-fit-report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(result,ensure_ascii=False),flush=True)

