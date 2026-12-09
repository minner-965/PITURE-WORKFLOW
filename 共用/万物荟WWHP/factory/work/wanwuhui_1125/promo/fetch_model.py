"""Cache the ONNX audio/text encoders for local analysis of the supplied music."""
import concurrent.futures
import os
import shutil
import time
import urllib.request
from pathlib import Path

DEST=Path(__file__).resolve().parent/'models'
BASE='https://huggingface.co/Xenova/clap-htsat-unfused/resolve/main/'
NAMES=['onnx/audio_model_quantized.onnx','onnx/text_model_quantized.onnx',
       'preprocessor_config.json','tokenizer.json','tokenizer_config.json','special_tokens_map.json','config.json']

def fetch(item):
    dest=DEST/item
    dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.is_file():return
    temp=dest.with_suffix(dest.suffix+'.partial')
    errors=[]
    for base in [BASE,BASE.replace('huggingface.co','hf-mirror.com')]:
        try:
            req=urllib.request.Request(base+item+'?download=true&revision_check='+str(int(time.time())),
                                       headers={'User-Agent':'Mozilla/5.0'})
            with urllib.request.urlopen(req,timeout=12) as res, temp.open('wb') as disk:
                shutil.copyfileobj(res,disk,1024*256)
            if temp.stat().st_size<150:raise RuntimeError(str(temp.stat().st_size))
            os.replace(temp,dest);print('Cached',item,dest.stat().st_size,flush=True);return
        except Exception as e:errors.append(str(e))
    print('Fetch issue',item,errors,flush=True)

if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(5) as pool:list(pool.map(fetch,NAMES))
