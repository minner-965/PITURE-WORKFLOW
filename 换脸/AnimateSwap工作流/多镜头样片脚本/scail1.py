# scail.py TAG:WIDTH:HEIGHT[:SRC] ...  SCAIL-2 replacement, wiring copied from Comfy's official template (int8), full-body + half-body reference
import sys,traceback; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import swapseg as w,swap2,seg,cv2,numpy as np; from clean2 import I,load; from gpu_slot import gpu_slot
L=lambda c,**k:{'class_type':c,'inputs':k}
NEG=swap2.base['32']['inputs']['text']
def ref(src,W,H):
    a=cv2.imread(str(I/src)); s=max(W/a.shape[1],H/a.shape[0]); a=cv2.resize(a,None,fx=s,fy=s,interpolation=cv2.INTER_AREA); y=(a.shape[0]-H)//2; x=(a.shape[1]-W)//2; n=f'sref_{Path(src).stem}_{W}.png'; cv2.imwrite(str(I/n),a[y:y+H,x:x+W]); return n
def graph(t,W,H,src='c2',refs=('yp_full_364.png','yp_half_364.png'),seed=42,tag=''):
    f=f'{src}_{t}.mp4'; n=len(load(I/f)); rs=[ref(r,W,H) for r in refs]
    pr='一位中国男士，黑色短发，圆脸，穿黑色短袖翻领上衣'+('、蓝色牛仔裤、黑色鞋子' if src in ('c2','d3','d4') else '')+'，'+swap2.PR[t].replace('一位中国男士','')+'，面部细节清晰，真实摄影，光线自然'
    g={'2':L('VHS_LoadVideo',video=f,force_rate=0,custom_width=0,custom_height=0,frame_load_cap=n,skip_first_frames=0,select_every_nth=1,format='None'),
    '3':L('ImageScale',image=['2',0],upscale_method='lanczos',width=W,height=H,crop='center'),
    '50':L('LoadImage',image=rs[0]),'51':L('LoadImage',image=rs[-1]),'52':L('ImageBatch',image1=['50',0],image2=['51',0]),
    '9':L('CheckpointLoaderSimple',ckpt_name='sam3.1_multiplex_fp16.safetensors'),'10':L('CLIPTextEncode',text='person',clip=['9',1]),
    '11':L('SAM3_VideoTrack',detection_threshold=.5,max_objects=1,detect_interval=1,images=['3',0],model=['9',0],conditioning=['10',0]),
    '12':L('SAM3_VideoTrack',detection_threshold=.5,max_objects=1,detect_interval=1,images=['52',0] if len(rs)>1 else ['50',0],model=['9',0],conditioning=['10',0]),
    '13':L('SCAIL2ColoredMask',driving_track_data=['11',0],ref_track_data=['12',0],object_indices='',sort_by='left_to_right',replacement_mode=True),
    '20':L('UNETLoader',unet_name='wan2.1_14B_SCAIL_2_int8_convrot.safetensors',weight_dtype='default'),
    '21':L('LoraLoaderModelOnly',model=['20',0],lora_name='lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors',strength_model=.8),'22':L('ModelSamplingSD3',model=['21',0],shift=5.0),
    '30':L('CLIPLoader',clip_name='umt5_xxl_fp8_e4m3fn_scaled.safetensors',type='wan',device='default'),'31':L('CLIPTextEncode',text=pr,clip=['30',0]),'32':L('CLIPTextEncode',text=NEG,clip=['30',0]),'33':L('VAELoader',vae_name='wan_2.1_vae.safetensors'),
    '34':L('CLIPVisionLoader',clip_name='clip_vision_h.safetensors'),'35':L('CLIPVisionEncode',crop='none',clip_vision=['34',0],image=['51',0]),
    '36':L('WanSCAILToVideo',positive=['31',0],negative=['32',0],vae=['33',0],width=W,height=H,length=n,batch_size=1,pose_video=['3',0],pose_video_mask=['13',0],replacement_mode=True,pose_strength=1.0,pose_start=0.0,pose_end=1.0,reference_image=['52',0] if len(rs)>1 else ['50',0],reference_image_mask=['13',1],clip_vision_output=['35',0],video_frame_offset=0,previous_frame_count=5),
    '37':L('KSampler',model=['22',0],positive=['36',0],negative=['36',1],latent_image=['36',2],seed=seed,steps=6,cfg=1.0,sampler_name='euler',scheduler='simple',denoise=1.0),
    '39':L('VAEDecode',samples=['37',0],vae=['33',0]),
    '40':L('VHS_VideoCombine',images=['39',0],frame_rate=16.0,loop_count=0,filename_prefix=f'AnimateSwap/SCAIL_{t}_{src}_{W}{tag}',format='video/h264-mp4',pix_fmt='yuv420p',crf=12,save_metadata=True,trim_to_audio=False,pingpong=False,save_output=True)}
    return g
if __name__=='__main__':
    try:
        with gpu_slot('comfyui_swap-SCAIL2测试'):
            w.start()
            for a in sys.argv[1:]:
                t,W,H,src,rf,tag=a.split(':'); w.run('scail_'+a,graph(t,int(W),int(H),src,(rf,),42,'_'+tag))
            w.free()
        w.log('SCAIL2R DONE')
    except BaseException: w.log(traceback.format_exc()); w.log('SCAIL2R DONE failed')
