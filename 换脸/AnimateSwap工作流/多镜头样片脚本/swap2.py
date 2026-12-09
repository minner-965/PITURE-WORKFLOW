import sys,json,traceback; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent)); import swapseg as w,seg; from gpu_slot import gpu_slot
base=json.loads((w.BK/'换人_接口提交.json').read_text('utf8'))
FULL='，全身，黑色短袖上衣，蓝色牛仔裤，黑色鞋子，'; KNEE='，黑色短袖上衣，蓝色牛仔裤，'
REF={'F1':1,'F2':0,'F3':1,'G1':1,'G9':1,'G2':0,'G3':0,'G4':0}
PR={'G9':'一位中国男士在厂房门口的水泥地上边走边对着镜头讲话','F1':'一位中国男士站在仓库门口对着镜头讲话','F2':'一位中国男士站在仓库门口对着镜头讲话，双手空着','F3':'一位中国男士在厂区道路上边走边对着镜头讲话','G1':'一位中国男士在厂房门口的水泥地上边走边对着镜头讲话','G2':'一位中国男士在大楼玻璃门前边走边对着镜头讲话','G3':'一位中国男士在明亮的大厅里边走边对着镜头讲话','G4':'一位中国男士站在白色展示架前对着镜头讲话'}
def graph(t,seed=42):
    g=json.loads(json.dumps(base))
    for k in ('47','54','61','68','17','18','19','22','20','21','7','8','9','10','11','12','13','24','25'): g.pop(k,None)
    for k in list(g):
        if int(k)>40: g.pop(k)
    sc=(seg.F if t[0]=='F' else seg.G)[0 if t=='G9' else int(t[1])-1]; n=seg.frames(*sc[2:4])
    V=lambda f:{'class_type':'VHS_LoadVideo','inputs':{**g['2']['inputs'],'video':f,'frame_load_cap':n}}
    g['2']=V(f'raw_{t}.mp4'); g['200']=V(f'c2_{t}.mp4'); g['201']=V(f'm2_{t}.mp4'); g['202']={'class_type':'ImageToMask','inputs':{'image':['201',0],'channel':'red'}}
    g['203']={'class_type':'ThresholdMask','inputs':{'mask':['202',0],'value':.5}}
    g['14']['inputs']['masks']=['203',0]; g['15']['inputs']['image']=['200',0]
    g['5']['inputs']['image']='yp_full_364.png' if REF[t] else 'yp_knee_364.png'
    g['36']['inputs']['length']=n; g['37']['inputs']['seed']=seed
    g['31']['inputs']['text']=PR[t]+(FULL if REF[t] else KNEE)+seg.TAIL.replace('，画面干净没有文字','')
    g['40']['inputs']['filename_prefix']=f'AnimateSwap/分镜2_{t}'; return g
if __name__=='__main__':
    try:
        a=[x.split(':') for x in sys.argv[1:]] or [[t] for t in PR]
        with gpu_slot('comfyui_swap-分镜换人2'):
            w.start()
            for t in a: w.run('s2_'+':'.join(t),graph(t[0],int(t[1]) if len(t)>1 else 42))
            w.free()
        w.log('SWAP2 DONE')
    except BaseException: w.log(traceback.format_exc()); w.log('SWAP2 DONE failed')
