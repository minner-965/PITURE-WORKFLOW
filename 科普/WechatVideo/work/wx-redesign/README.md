# 海外装瓶，就算海外原产？

本片用纸白、墨绿和陶红配色呈现跨境保健品的两条物流路线。HyperFrames 0.9.86 工程，1080 × 1920，30 帧/秒，总长约 52 秒。

## 编辑

打开工程文件夹即可在 HyperFrames 中预览。总时间线和版式样式在 `index.html`。五段分镜分别在 `compositions/cover.html`、`inbound.html`、`outbound.html`、`origin.html` 和 `records.html`。字幕在 `compositions/subtitles.html`，也附有通用 SRT 文件。

声音是两条独立立体声轨。普通话男声在 `assets/audio/narration.wav`。电钢琴、尼龙弦吉他、贝斯、颤音琴和轻打击乐的配乐在 `assets/audio/score.wav`。两轨从时间线零点开始，已经写入最终电平和句间留白。旁白原稿及字幕时间点收录在 `timing.json`。需要调整文案时可以先编辑分镜，然后替换旁白并调整相应字幕。

若已配置 HyperFrames 命令行，从本目录运行 `hyperframes preview .` 可打开预览。在 Windows PowerShell 中用以下命令导出。本工程在 HyperFrames 0.9.86 中关闭重复帧检测，避免渲染进程停在初始化阶段。

```powershell
$env:HF_STATIC_DEDUP = 'false'
hyperframes render . --quality delivery --workers 1 --no-browser-gpu -o film.mp4
```

## 文章来源和法规

- [跨境白皮书《跨境进口保健品半成品》](https://mp.weixin.qq.com/s?__biz=MzA3NTM5NjI0OA%3D%3D&mid=2663979749&idx=1&sn=9357465c14edead74b3eeb9eba9c1013)
- [《中华人民共和国进出口货物原产地条例》第二、三、六条](https://xzfg.moj.gov.cn/law/download?LawID=1000&type=pdf)
- [《中华人民共和国海关对保税物流中心（B型）的暂行管理办法》2024 年修正文本](https://policy.mofcom.gov.cn/claw/clawContent.shtml?id=101332)

## 素材

三张摄影风格的示意图由 ImageGen 生成，在 `assets/images/` 中分别保存为 `bottle.jpg`、`warehouse.jpg` 和 `filling.jpg`。同目录的 `prompts.json` 收录三张图的原始提示词。

旁白用本地运行的 Kokoro v1.1 中文模型合成，采用 zm_010 音色。 [模型说明](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh)

配乐为本片编写。旋律、和声、节奏、声部和编排均为本次制作。音符采样采用 Frank Wen 等制作的 FluidR3 GM 音色，经 MIDI.js Soundfonts 渲染。本片对采样进行了移调、编排和混音。 [音源与署名信息](https://github.com/gleitz/midi-js-soundfonts#soundfonts-available) · [CC BY 3.0 许可](https://creativecommons.org/licenses/by/3.0/)

显示字体为思源宋体与思源黑体的 Noto 中文版本。本片使用本地字体子集，换稿时可补充新字符。字体许可文本见 `assets/fonts/`。

