# SAM person mask over the whole seated source (every 3rd frame, 360x640) for the global clean background plate
import sys; sys.path.insert(0,'.'); import ipswap as s,swapseg as w; from gpu_slot import gpu_slot
L=lambda c,**k:{'class_type':c,'inputs':k}; b=s.base
g={'2':L('VHS_LoadVideo',**{**b['2']['inputs'],'video':'srcall10.mp4','frame_load_cap':0,'force_rate':0,'custom_width':0,'custom_height':0,'format':'None'}),'9':b['9'],'10':b['10'],'11':b['11'],'12':b['12'],
 '70':L('MaskToImage',mask=['12',0]),'71':L('VHS_VideoCombine',images=['70',0],frame_rate=10.0,loop_count=0,filename_prefix='AnimateSwap/坐播原片人',format='video/h264-mp4',pix_fmt='yuv420p',crf=8,save_metadata=False,trim_to_audio=False,pingpong=False,save_output=True)}
with gpu_slot('comfyui_swap-坐着口播原片遮罩'):
    w.start(); w.run('srcmask',g)
