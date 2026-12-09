from pathlib import Path
import shutil
from gather import BUILD,KIT,H
from where import write_json
included=[]
for path in ['work/account-series/chronicle/001/dry/line_3.wav','work/account-series/chronicle/001/hook/intro.wav','work/account-series/chronicle/001/narration.wav','work/account-series/chronicle/001/music.wav','work/account-series/chronicle/001/film/assets/mix.wav','work/account-series/chronicle/001/timing.json','work/hyperframes-tools/ffmpeg/bin/ffmpeg.exe','work/hyperframes-tools/ffmpeg/bin/ffprobe.exe']:
    src=H.parent/path; dest=KIT/'history/h'/path
    if src.is_file():
        dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dest);included.append(path)
orig=list((H.parent/'outputs/公众号系列/检验检疫与跨境电商').glob('001-*.mp4'))
for f in orig:
    rel=f.relative_to(H.parent); dest=KIT/'history/h'/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(f,dest);included.append(rel.as_posix())
write_json(KIT/'records/历史声音实验引用.json',dict(files=included,missing_original_legacy_video=not bool(orig),scope='仅为早期 Chatterbox 试听复核提供所用第二句干声、参考音轨和工具。该公众号系列第001条原成片已按该系列历史清理；工厂片执行入口使用 VoiceStudio Q8。'))
p=KIT/'工具与来源.md';s=p.read_text('utf-8-sig')
if '## 历史模型' not in s:
    s+="""

## 历史模型的本地位置

复核全精度模型时，optional/python310/python.exe 是与旧机虚拟环境匹配的 3.10 解释器。optional/cosyvoice-full/CosyVoice/.venv/Lib/site-packages 内有当时环境，pretrained_models/Fun-CosyVoice3-0.5B 中是权重。把 CosyVoice、第三方 Matcha-TTS 和该 site-packages 加入进程搜索路径后，可在仓库目录读取其 example.py、requirements.txt 及源版本号。正式混剪音色使用根目录 wwh.cmd speak。全精度试听资源按历史保存，本轮做过端到端合成验收的是 Q8 两位角色。

Chatterbox 工具位于 history/chatterbox/work。已保留 features、speaker、prompt、自然口播 tokens、原始输出、对听音轨和量测报告。该实验实际参考过的第二句干声在 history/h/work/account-series/chronicle/001/dry/line_3.wav。记录见 records/历史声音实验引用.json。若只需找回当时认可的距离感与收句，先听 history/chatterbox/自然口播-开头两句试听.mp3，再听工作区的 approved-intro.wav 和 dry/line_3.wav。
"""
    p.write_text(s,'utf-8-sig')
print('已归档',len(included),'项历史声音引用')