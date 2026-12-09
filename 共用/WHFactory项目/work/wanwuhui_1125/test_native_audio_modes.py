import tempfile, unittest, wave
from pathlib import Path
from native_audio_modes import build_track

FF=Path('F:/codex/WechatVideo/work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe')
PROBE=FF.with_name('ffprobe.exe')

class AudioModeTests(unittest.TestCase):
 def test_mixed_sources_and_exact_length(self):
  import subprocess
  with tempfile.TemporaryDirectory() as d:
   d=Path(d); src=d/'stereo.wav'
   subprocess.run([str(FF),'-v','error','-f','lavfi','-i','sine=frequency=500:sample_rate=44100:duration=1','-ac','2','-y',str(src)],check=True)
   shots=[{'first':0,'last':25,'audio':{'mode':'existing','file':str(src)}},
          {'first':25,'last':50,'audio':{'mode':'silent'}},
          {'first':50,'last':85,'audio':{'mode':'original','file':str(src),'start':0,'end':1}}]
   r=build_track(shots,d/'out.wav',FF,PROBE,d/'tmp')
   with wave.open(str(d/'out.wav'),'rb') as w:
    self.assertEqual((w.getframerate(),w.getnchannels(),w.getnframes()),(48000,1,163200))
    data=w.readframes(w.getnframes()); self.assertTrue(any(data[:96000]));self.assertFalse(any(data[96000:192000]));self.assertTrue(any(data[192000:]))
   self.assertEqual(r['samples'],163200)
 def test_no_truncation_and_no_silent_fallback(self):
  import subprocess
  with tempfile.TemporaryDirectory() as d:
   d=Path(d); src=d/'voice.wav'
   subprocess.run([str(FF),'-v','error','-f','lavfi','-i','sine=duration=2','-y',str(src)],check=True)
   for audio in ({'mode':'existing','file':str(src)}, {'mode':'original','file':str(d/'missing.wav')}, {'mode':'silent','file':str(src)}, {'mode':'unknown'}):
    with self.assertRaises(ValueError): build_track([{'first':0,'last':25,'audio':audio}],d/'out.wav',FF,PROBE,d/'tmp')
  
 def test_frame_gap_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ValueError): build_track([{'first':1,'last':25,'audio':{'mode':'silent'}}],Path(d)/'x.wav',FF,PROBE,d)

if __name__=='__main__': unittest.main()
