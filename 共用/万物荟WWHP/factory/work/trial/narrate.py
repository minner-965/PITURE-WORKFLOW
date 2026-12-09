from pathlib import Path
import json, os, sys, wave, subprocess
import numpy as np
import sherpa_onnx as sh

out = Path(__file__).resolve().parent
assets = Path(r'C:/Users/Administrator/Documents/Codex/2026-11-24/h/work/revision-tools/kokoro-int8-multi-lang-v1_1')
source = Path(r'C:/Users/Administrator/Documents/Codex/2026-11-24/https-pcp-kuaizi-co-creative-v5share/work/copy-1125/scripts.json')
ff = Path(os.environ['LOCALAPPDATA']) / 'Programs/MixCut/bin/ffmpeg.exe'
rows = {r['id']: ''.join(r['blocks']) for r in json.loads(source.read_text('utf-8-sig'))}
copy = {
 '01': ('01A',41,'这瓶货，上货架还是寄快递？|给门店铺货，样瓶往货架上一放，|退两步看看，|顾客能不能一眼认出是什么，|手伸过去好不好拿。|换成网店单瓶发货，|就拿同一只样瓶装进快递盒，|看看盒里还空多少，|寄一趟回来，瓶盖有没有松，|盒角有没有压扁。|跟工厂聊包装，|把你平时怎么发货也说上。|先拿一个真实订单试一遍，|瓶子要多大、盒子怎么配，|就有数了。'),
 '05': ('02B',43,'看这颗胶囊，跟着它走一趟。|做好的胶囊从出料口落进接料盘。|到了装瓶这一步，|空瓶排着队沿输送带走，|瓶口对准灌装口，胶囊才落进去。|品牌方要定每瓶装多少粒，|看到这里正好问一句，|机器按什么数量装？|换了规格，|头几瓶怎么确认数目对得上？|如果你准备做瓶装，|去看厂时就带上你想装的粒数。|请师傅指给你看，整条线上，|究竟在哪一步把这个数核准。'),
 '07': ('03A',47,'单价少一块，首单却多花三千。|举个例子，五百瓶，每瓶八块，|整单货款四千。|一千瓶，每瓶七块，整单七千。|两张报价单摆一起，|单价低的那张，总货款反而多了三千块。|再往下看，打样费算进去了没有？|瓶子、标签和运费分别谁出？|把首单实际要付的钱加到一起，|才知道预算够做多少。|要做第一批？|把想做的数量和瓶型发过来，|我们按同一个规格，|把总货款和另付的费用分开算。'),
 '11': ('04B',44,'瓶身照旧，今天只换一个宽盖。|拿在手里，能拧上去，|好像就可以下单了。|可上了线，瓶子要排到封盖的位置，|机器还得把这个盖子送到位、拧得稳。|所以问工厂一天能做多少，|最好把你选的瓶和盖一起带去。|让师傅跑几只，|看现有设备要不要调，|换规格要花多久。|再拿一瓶，自己拧开试试。|听到一个日产量的时候，多问半句。|这个数，|是拿我手上这套瓶盖试出来的吗？'),
}
model = sh.OfflineTtsKokoroModelConfig(model=str(assets/'model.int8.onnx'),voices=str(assets/'voices.bin'),tokens=str(assets/'tokens.txt'),lexicon=str(assets/'lexicon-zh.txt'),data_dir=str(assets/'espeak-ng-data'),dict_dir=str(assets/'dict'),lang='zh')
tts = sh.OfflineTts(sh.OfflineTtsConfig(model=sh.OfflineTtsModelConfig(kokoro=model,num_threads=2,provider='cpu'), max_num_sentences=1,silence_scale=.84))
def write(path, y, rate):
    with wave.open(str(path),'wb') as w:
        w.setparams((1,2,rate,0,'NONE','not compressed'))
        w.writeframes((np.clip(y,-1,1)*32767).astype('<i2').tobytes())

for idx,(key,target,marked) in copy.items():
    assert rows[key] == marked.replace('|','')
    folder=out/idx
    folder.mkdir(exist_ok=True,parents=True)
    chunks=[]; starts=[]; ends=[]; sr=24000
    offset=.16
    chunks.append(np.zeros(round(sr*offset),np.float32))
    for n,utterance in enumerate(marked.split('|')):
        a=tts.generate(utterance,sid=59,speed=1.05)
        assert a.sample_rate==sr
        x=np.asarray(a.samples,np.float32)
        active=np.flatnonzero(np.abs(x)>.003)
        assert len(active)>sr*.02
        x=x[max(0,active[0]-180):min(len(x),active[-1]+720)]
        starts.append(offset)
        chunks.append(x)
        offset+=len(x)/sr
        ends.append(offset)
        silence=.26 if utterance[-1] in '。？' else .115
        pause=np.zeros(round(silence*sr),np.float32)
        chunks.append(pause); offset+=len(pause)/sr
    raw=np.concatenate(chunks)
    write(folder/'voice-raw.wav',raw,sr)
    speed=(len(raw)/sr)/(target-.22)
    subprocess.run([str(ff),'-v','error','-y','-i',str(folder/'voice-raw.wav'),'-af',f'atempo={speed:.8f},loudnorm=I=-16:TP=-1.6:LRA=7,apad','-t',str(target),'-ar','48000','-ac','1',str(folder/'voice.wav')],check=True)
    cues=[{'start': round(s/speed,3),'end':round(e/speed,3),'text':txt} for s,e,txt in zip(starts, ends, marked.split('|'))]
    (folder/'captions.json').write_text(json.dumps(cues,ensure_ascii=False,indent=2),'utf8')
    print(idx,'seconds',target,'raw',round(len(raw)/sr,2),'tempo',round(speed,3),'cues',len(cues),flush=True)
