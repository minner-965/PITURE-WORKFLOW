from pathlib import Path
from gather import BUILD,KIT
import shutil,sys
sys.path.insert(0,str(KIT/'scripts'))
from where import read_json,write_json,sha
src=BUILD/'移机验证/早期成片复原';dst=KIT/'history/早期成片复原';docs=Path('D:/万物荟项目迁移')
out=dst/'成片';out.mkdir(parents=True,exist_ok=True)
releases=read_json(KIT/'records/releases.json')
early=[]
for code in ['01','02']:
    check=read_json(src/f'{code}-复原核对.json');name=check['original_filename'];af=src/name;bf=out/name
    shutil.copy2(af,bf);assert sha(bf)==check['sha256'];shutil.copy2(src/f'{code}-复原核对.json',out/f'{code}-复原核对.json')
    view=src/'画面轨'/f'{code}-历史画面轨.mp4';shutil.copy2(view,out/view.name)
    narration=read_json(KIT/f'factory/work/wanwuhui_1125/production/{code}/delivery.json')['mix']['source_voice_sha256']
    early.append(dict(**check,retained_narration_sha256=narration,path=bf.relative_to(KIT).as_posix()))
    releases=[x for x in releases if x['code']!=code];releases.append(dict(code=code,path=bf.relative_to(KIT).as_posix(),sha256=check['sha256'],kind='按原工程、历史录音和字幕复原'))
write_json(KIT/'records/releases.json',releases);write_json(KIT/'records/01-02复原实测.json',early)
s=read_json(KIT/'records/旧路径与缺件.json')
s['known'][0]='01、02 当时发布的 MP4 整文件暂缺，旧验收单没有记该 MP4 的 SHA-256。两条现已按原剪辑重建。历史视频轨 SHA、原始人声 SHA、发布版混音、字幕和导出指标均有记录。成片、音轨与核对详见 history/早期成片复原 和 records/01-02复原实测.json。'
write_json(KIT/'records/旧路径与缺件.json',s)
s=read_json(KIT/'records/迁移实测.json');s['legacy_render']=[dict(code=e['code'],original_bytes=e['old_bytes'],reconstructed_bytes=e['new_bytes'],render_sha256=e['sha256'],validation=e['validation'],original_master_hash_recorded=False) for e in early];write_json(KIT/'records/迁移实测.json',s)
p=KIT/'制作手册.md';s=p.read_text('utf-8-sig')
if '## 8　' not in s:s+="""

## 8　早期第 01、02 条成片

两条原发布 MP4 的历史路径已失效。包内的 history/早期成片复原/成片 收有按原文件复原的可播放成片，并另存了当年的底层画面轨。定稿人声逐字节符合旧验收单的 SHA-256。发布版混音来自当时工程的同名 WAV，画面轨由原片段直接拼回，视频轨哈希对应当年的验收值，再叠上原有的单行大字幕重新编码。有需要时使用下列命令再次复做。输出到 run/早期成片复原。

~~~powershell
.\\wwh.cmd legacy 01 02
~~~

复原结果的帧数、片长、字幕、响度和相关性逐项记在 records/01-02复原实测.json，原发布文件缺少整片哈希，复原文件单独标注。在其他两条以上的定稿复核中，10–12 的整片 SHA-256 已与仍保留的原件核对。历史桌面附件“11月25日.mp3”也已找回，位置见 records/旧路径与缺件.json。
"""
p.write_text(s,'utf-8-sig')
p=KIT/'从这里开始.md';s=p.read_text('utf-8-sig')
if '早期的 01、02' not in s:s=s.replace('只写稿时直接在 Codex 里给任务即可。','早期的 01、02 已利用原画面片段、人声和发布版混音复原，可在 history/早期成片复原/成片 直接播放。若要重做，执行 wwh.cmd legacy 01 02。可逐项对照的指标见 records/01-02复原实测.json。\\n\\n只写稿时直接在 Codex 里给任务即可。'.replace('\\n','\n'))
p.write_text(s,'utf-8-sig')
print([(e['code'],e['old_bytes'],e['new_bytes'],e['validation']['frames']) for e in early],flush=True)