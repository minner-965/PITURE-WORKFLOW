from runtime_paths import path as runtime_path
import sys,unittest
from pathlib import Path
_prior_path=list(sys.path)
_prior_render=sys.modules.get("render")
sys.path.insert(0,str(runtime_path('workspace') / 'WHFactory/project/work/migration_factory/runtime'))
sys.path.insert(0,str(runtime_path('workspace') / 'WHFactory/project/work/wanwuhui_1125'))
import numpy as np
from factory_effects import limit_effect_event
sys.path[:]=_prior_path
if _prior_render is None: sys.modules.pop("render",None)
else: sys.modules["render"]=_prior_render

class EffectWindowTests(unittest.TestCase):
 def test_unaligned_event_limits_exact_global_windows_and_preserves_waveform(self):
  voice=np.full(19200,.04);voice[4800:9600]=.008
  at=1920;t=np.arange(9600)/48000
  clip=np.column_stack((.2*np.sin(2*np.pi*700*t),.2*np.sin(2*np.pi*700*t)))
  adjusted,gain=limit_effect_event(clip,voice,at)
  self.assertLess(gain,1);self.assertTrue(np.allclose(adjusted,clip*gain))
  track=np.zeros((len(voice),2));track[at:at+len(clip)]=adjusted
  gaps=[]
  for i in range(0,len(voice)-4799,4800):
   vr=np.sqrt(np.mean(voice[i:i+4800]**2));er=np.sqrt(np.mean(track[i:i+4800]**2))
   if vr>.005 and er>1e-5:gaps.append(20*np.log10(vr/er))
  self.assertGreaterEqual(min(gaps),11.999)
 def test_silence_does_not_force_zero_gain(self):
  voice=np.zeros(9600);clip=np.ones((4800,2))*.01
  adjusted,gain=limit_effect_event(clip,voice,0)
  self.assertEqual(gain,1);self.assertTrue(np.array_equal(adjusted,clip))
if __name__=='__main__':unittest.main()
