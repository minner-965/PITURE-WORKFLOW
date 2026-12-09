import sys,glob,traceback; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import cv2,numpy as np,swapseg as w,swap2; from clean2 import I,O; from gpu_slot import gpu_slot
L=lambda c,**k:{'class_type':c,'inputs':k}
PR='一位中国男士对着镜头讲话，半身近景，短发，眼睛自然睁开，穿着与参考图一致，黑色短袖上衣，面部细节清晰，皮肤纹理真实，真实摄影，光线自然'
try:
    with gpu_slot('comfyui_swap-脸部放大重画'):
        w.start()
        w.run('samref',{'1':L('LoadImage',image='yp0090_160.png'),'9':L('CheckpointLoaderSimple',ckpt_name='sam3.1_multiplex_fp16.safetensors'),'10':L('CLIPTextEncode',text='person',clip=['9',1]),'11':L('SAM3_VideoTrack',detection_threshold=.5,max_objects=1,detect_interval=1,images=['1',0],model=['9',0],conditioning=['10',0]),'12':L('SAM3_TrackToMask',object_indices='',track_data=['11',0]),'13':L('MaskToImage',mask=['12',0]),'14':L('SaveImage',images=['13',0],filename_prefix='AnimateSwap/refmask')})
        r=cv2.imread(str(I/'yp0090_160.png')); m=cv2.imread(sorted(glob.glob(str(O/'refmask_*.png')))[-1],0); m=cv2.erode(m,np.ones((3,3)))
        a=cv2.GaussianBlur(m,(0,0),1.2).astype(np.float32)[...,None]/255; cv2.imwrite(str(I/'yp160_clean.png'),(r*a+205*(1-a)).astype(np.uint8))
        for x in sys.argv[1:]:
            t,v,ref,relight=x.split(':'); g=swap2.graph(t); g['2']['inputs']['video']=f'hraw_{t}.mp4'; g['200']['inputs']['video']=f'h{v}_{t}.mp4'; g['201']['inputs']['video']=f'h{v}m_{t}.mp4'
            g['5']['inputs']['image']=ref; g['31']['inputs']['text']=PR; g['28']['inputs']['strength_model']=float(relight); g['40']['inputs']['filename_prefix']=f'AnimateSwap/脸2_{v}_{t}_{ref[:-4]}_{relight}'; w.run('head2_'+x,g)
        w.free()
    w.log('HEAD2 DONE')
except BaseException: w.log(traceback.format_exc()); w.log('HEAD2 DONE failed')
