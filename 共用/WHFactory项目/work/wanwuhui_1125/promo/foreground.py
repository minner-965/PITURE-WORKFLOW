"""Shared voice-activity envelope for factory mixing and quality checks."""
import numpy as np

def foreground_curve(voice):
    frame=480; e=np.sqrt(np.mean(voice.reshape(-1,frame)**2,axis=1))
    present=np.clip((20*np.log10(e+1e-8)+45)/18,0,1)
    anticipatory=np.maximum(present,np.r_[present[5:],np.zeros(5)])
    env=np.empty_like(present); state=0
    for i,v in enumerate(anticipatory):
        state+=(v-state)*(.36 if v>state else .023)
        env[i]=state
    return np.interp(np.arange(len(voice)),np.arange(len(e))*frame,env)
