# ipswap.py NAME... : Wan2.2-Animate swap of the seated shots (plan in s1/plan.json), daily workflow graph, chained segments per shot
import sys,json,math,traceback; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent)); import swapseg as w,os; from gpu_slot import gpu_slot
PFX=os.environ.get('PFX','jl'); TAG={'ip1':'坐播1','ip2':'坐播2','cy':'创业坐播','jl':'胶原坐播'}[PFX]; MP={'ip1':'','ip2':'2','cy':'cy','jl':'jl'}[PFX]
base=json.loads((w.BK/'换人_接口提交.json').read_text('utf8')); P={p['name']:p for p in json.load(open(Path(__file__).parent/('s1/plan.json' if PFX=='ip1' else f's1/plan_{PFX}.json')))}
def segs(n):   # lengths 4k+1 with 5 shared frames, at most 81 each
    k=1
    while 81+76*(k-1)<n: k+=1
    t=n+5*(k-1); L=[(t//k-1)//4*4+1]*k; i=0
    while sum(L)<t: L[i]+=4; i+=1
    assert sum(L)-5*(k-1)==n,(n,L); return L
def graph(t,seed=42):
    g=json.loads(json.dumps(base)); p=P[t]; n=p['n16']; a,b=p['cap']
    for k in list(g):
        if int(k)>40 or k in ('17','18','19','22'): g.pop(k)
    g['2']['inputs'].update(video=f'{PFX}_{t}.mp4',frame_load_cap=n,force_rate=0)
    V=lambda f:{'class_type':'VHS_LoadVideo','inputs':{**g['2']['inputs'],'video':f}}
    for k in ('9','10','11','12','13','14','15','16','20','21'): g.pop(k)
    g['900'],g['901']=V(f'ipb{MP}_{t}.mp4'),V(f'ipm{MP}_{t}.mp4'); g['902']={'class_type':'ImageToMask','inputs':{'image':['901',0],'channel':'red'}}; g['903']={'class_type':'ThresholdMask','inputs':{'mask':['902',0],'value':.5}}
    g['16']={'class_type':'GrowMask','inputs':{'expand':8,'tapered_corners':False,'mask':['903',0]}}; g['36']['inputs']['background_video']=['900',0]
    g['31']['inputs']['text']='一位中国男士坐在木桌前对着镜头讲话，背景是暖色的墙面和虚化的绿植，桌上有笔记本电脑，短发，眼睛自然睁开，穿着与参考图一致，自然的手势，真实摄影，光线自然，画面干净没有文字'
    g['37']['inputs']['seed']=seed; L=segs(n); g['36']['inputs']['length']=L[0]; full=['39',0]; pa,pd='36','39'
    for i,l in enumerate(L[1:],1):
        c=lambda k:str(100*i+k); A=json.loads(json.dumps(g['36'])); A['inputs'].update(length=l,video_frame_offset=[pa,5],continue_motion=[pd,0]); g[c(0)]=A
        K=json.loads(json.dumps(g['37'])); K['inputs'].update(seed=seed+i,positive=[c(0),0],negative=[c(0),1],latent_image=[c(0),2]); g[c(1)]=K
        g[c(2)]={'class_type':'TrimVideoLatent','inputs':{'trim_amount':[c(0),3],'samples':[c(1),0]}}; g[c(3)]={'class_type':'VAEDecode','inputs':{'samples':[c(2),0],'vae':['33',0]}}
        g[c(4)]={'class_type':'ImageFromBatch','inputs':{'batch_index':[c(0),4],'length':4096,'image':[c(3),0]}}; g[c(5)]={'class_type':'ImageBatch','inputs':{'image1':full,'image2':[c(4),0]}}; full=[c(5),0]; pa,pd=c(0),c(3)
    g['40']['inputs'].update(images=full,filename_prefix=f'AnimateSwap/{TAG}_{t}',crf=10); return g
if __name__=='__main__':
    try:
        with gpu_slot('comfyui_swap-坐着口播换人'):
            w.start()
            for a in sys.argv[1:]: t,*s=a.split(':'); w.run('ip_'+a,graph(t,int(s[0]) if s else 42))
            w.free()
        w.log('IPSWAP DONE')
    except BaseException: w.log(traceback.format_exc()); w.log('IPSWAP DONE failed')
