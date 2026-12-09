# after swap G4: mask the new person in every accepted swap
import sys,traceback,shutil; from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent)); import swapseg as w,swap2; from gpu_slot import gpu_slot
O=Path('D:/AnimateSwap/ComfyUI/ComfyUI/output/AnimateSwap'); L=lambda c,**k:{'class_type':c,'inputs':k}
PICK={'F1':3,'F3':3,'G1':3,'G3':3,'G4':4}
if __name__=='__main__':
  try:
    with gpu_slot('comfyui_swap-分镜换人4'):
        w.start(); w.run('s2_G4',swap2.graph('G4'))
        for t,k in PICK.items():
            shutil.copy(O/f'分镜2_{t}_{k:05d}.mp4',w.I/f'o2_{t}.mp4')
            w.run('samout_'+t,{'2':L('VHS_LoadVideo',video=f'o2_{t}.mp4',force_rate=0,custom_width=0,custom_height=0,frame_load_cap=0,skip_first_frames=0,select_every_nth=1,format='None'),
            '9':L('CheckpointLoaderSimple',ckpt_name='sam3.1_multiplex_fp16.safetensors'),'10':L('CLIPTextEncode',text='person',clip=['9',1]),
            '11':L('SAM3_VideoTrack',detection_threshold=.5,max_objects=1,detect_interval=1,images=['2',0],model=['9',0],conditioning=['10',0]),'12':L('SAM3_TrackToMask',object_indices='',track_data=['11',0]),
            '13':L('MaskToImage',mask=['12',0]),'14':L('VHS_VideoCombine',images=['13',0],frame_rate=16.0,loop_count=0,filename_prefix='AnimateSwap/maskout_'+t,format='video/h264-mp4',pix_fmt='yuv420p',crf=8,save_metadata=False,trim_to_audio=False,pingpong=False,save_output=True)})
        w.free()
    w.log('SAMOUT DONE')
  except BaseException: w.log(traceback.format_exc()); w.log('SAMOUT DONE failed')
