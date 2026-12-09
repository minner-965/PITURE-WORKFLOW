from difflib import SequenceMatcher
from pathlib import Path
import re,sys
work=Path(__file__).resolve().parent
raw=(work/'原片文案.txt').read_text(encoding='utf-8-sig')
data=(work/'transcription.log').read_text(encoding='utf-8-sig',errors='replace').split("processing 'work/copy-1125/02.wav'")[-1]
utterances=re.findall(r"^\[[0-9:.]+ --> [0-9:.]+\]  (.+)$", data, flags=re.M)
source=raw.split('\n02　',1)[-1].split('\n03　',1)[0]
source=''.join(re.findall(r'^\d\d:\d\d–\d\d:\d\d　(.+)$',source, flags=re.M))
norm=lambda x: ''.join(re.findall(r'[0-9a-zA-Z\u3400-\u9fff]+',x)).lower()
a,b=norm(source),norm(''.join(utterances))
if b:
    m=SequenceMatcher(None,a,b,autojunk=False)
    for op,i,j,k,l in m.get_opcodes():
        if op=='equal' or (k>=len(b) and j==len(a)): continue
        if l-k>=3 or j-i>=3 or (j-i==0 and l-k>=2):
            print(f'{a[max(0,i-8):i]}  [{a[i:j]}] → [{b[k:l]}]  {a[j:j+8]}')
print('segments:',len(utterances),'spoken chars:',len(b),'caption chars:',len(a))

