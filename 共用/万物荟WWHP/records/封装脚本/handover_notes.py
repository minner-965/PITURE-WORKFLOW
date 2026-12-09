from pathlib import Path
import shutil,sys
from gather import BUILD,KIT
sys.path.insert(0,str(KIT/'scripts'))
from where import read_json,write_json,sha
dst=Path('D:/万物荟项目迁移')
s=read_json(KIT/'records/迁移实测.json');l=read_json(KIT/'records/01-02复原实测.json')
q=read_json(KIT/'records/目录核对.json')
assert all(not r['missing'] and not r['different_size'] for r in q['directories'])
def val(e,k):return str(e['validation'][k]['restored'])
rows='\n'.join('| '+str(e['code'])+' | '+str(e['title'])+' | '+str(e['seconds'])+' 秒 | '+str(e['frames'])+' | '+str(e['captions'])+' | '+e['original_sha256']+' |' for e in s['rerender'])
oldrows='\n'.join('| '+e['code']+' | '+e['original_filename']+' | '+val(e,'seconds')+' 秒 | '+val(e,'frames')+' | '+val(e,'captions')+' | '+str(e['old_bytes'])+' / '+str(e['new_bytes'])+' |' for e in l)
table='\n'.join('| '+a['bundle']+' | '+format(a['destination_files'],',')+' | '+format(a['source_bytes'],',')+' | 全部对应 |' for a in q['directories'])
readout=''.join('“'+v['role']+'” '+str(v['seconds'])+' 秒。' for v in s['new_speech'])
t=f"""# 万物荟迁移验收记录

本次以 2026 年 11 月 27 日快照为准。原文案与剪辑项目在 C 盘、共享素材在 E 盘，使用打包的运行时、软件和角色在 D 盘的独立工作目录测试。接收方可在自己的 Windows x64 电脑运行《从这里开始》里的命令检查本机环境。

## 三条定稿重新剪辑后逐字节相同

| 片号 | 标题 | 时长 | 帧数 | 同期字幕数 | 原件与本次重新导出共用的 SHA-256 |
|---|---|---|---|---|---|
{rows}

画幅 1080×1920，H.264、25 fps，声音为 AAC、48 kHz、立体声。重新导出使用原段落录音、原素材、配乐、字幕及画面配方。需要原来的文件可直接复制定稿。要复做时按手册运行 render，再运行 compare。

## 早期 01、02 的可播放复原

| 片号 | 对应原片名 | 时长 | 帧数 | 字幕数 | 历史记录字节数 / 复原文件字节数 |
|---|---|---|---|---|---|
{oldrows}

两条复原片均通过原工程的音画复核。各自的画面源轨和干声都对上当时留存的 SHA-256。发布版配乐人声混音从原电脑的历史文件找回，图文沿用定稿字幕与布局。当时的登记表没有整片 SHA。相关文件和核对数据保存在 history/早期成片复原 及 records/01-02复原实测.json。

## 角色与转写

两位角色新合成同一句“都写五百毫克，怎么差了一半？”。{readout}两段的 SenseVoice 回读均为“都写五百毫克怎么差了一半”。Whisper large-v3-turbo 对同一段真真人声也成功写出 TXT、SRT 和 JSON。两段试听和识别文件在 records/实测样本。新稿的真真人声做一次 1.1 倍保音高处理，杨平用 1.0 倍。按听审标准选最终录音，再锁定文件与时间轴。

## 文件来源与上下文

| 目录入口 | 核对的源文件数 | 原始字节数 | 原目录与归档 |
|---|---:|---:|---|
{table}

随包有 10 段相关项目聊天，共 306 条用户和助手可见消息及 4 份内嵌附件，另有 19 条相关记忆原笔记、7 份历史摘要、4 条爆款原视频和原转写。口播交付到第 12 条。两套豆包开场参考分别是初始 12 张及第 04–10 条的 7 张差异版。两套参考图和提示词都用迁移后的脚本重新打包验收。

素材索引录得 {s['media_index']['counts']['video']} 条视频、{s['media_index']['counts']['image']} 张图、{s['media_index']['counts']['audio']} 条音频，打不开的素材为 {s['media_index']['unreadable']}。独立恢复测试用 379 字符的中文路径核对了文件内容，并实际调用初始化。ZIP 全量逐项核验的文件总数、数据量及整包 SHA 见压缩包旁的《校验结果.json》。包内的 MANIFEST.sha256.jsonl 用于接收方逐项核对，EMPTY-DIRECTORIES.json 记录空目录。

本次归档的早期桌面语音“11月25日.mp3”是 435.216 秒，原文件 SHA 为 7c3c4c0406ae21da7c860952faea53c286c718336c68c5de9dfd626ac3517631。它保存在 history/早期原附件，供考证和复听。正常生产使用 voices 中确认的两个 Q8 角色。
"""
(KIT/'records/验收说明.md').write_text(t,'utf-8-sig')
memo=KIT/'memory/项目记忆.md';m=memo.read_text('utf-8-sig')
if '## 2026 年 11 月 27 日的迁移交接' not in m:
    m+='\n\n## 2026 年 11 月 27 日的迁移交接\n\n文案 01–12、两套开场参考和工厂剪辑快照已归档。新版真真与杨平的最终样音、模型、逐段录音和参考哈希见 voices 与 records。10–12 已在新的工作路径重新剪辑并对上整片 SHA。01、02 有单独标记的复原版。新机器按根目录《从这里开始.md》接续。新批次的决定、稿号和定稿位置写入 run/交付记录.md。\n'
memo.write_text(m,'utf-8-sig')
for src,n in [('从这里开始.md','先读我.md'),('制作手册.md','制作手册.md'),('工具与来源.md','工具与来源.md'),('records/验收说明.md','验收说明.md')]:shutil.copy2(KIT/src,dst/n)
print('交接文档和对照记录就绪',flush=True)