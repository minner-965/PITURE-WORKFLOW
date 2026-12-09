# 海外灌装就算海外原产？

HyperFrames 0.9.86 工程。画布为 1080 × 1920，30 fps，时长 36.7 秒。按系列样片 3.mp4 的深蓝和金色调制作。

## 编辑与预览

- `index.html` 包含画布、颜色、版式、分镜时间和声音轨道。
- `compositions/` 包含五段分镜的文字、图形和动画。
- `voice.json` 保存五段普通话旁白稿。`assets/voiceover.wav` 和 `assets/bgm.wav` 是独立的普通话旁白与原创背景音乐。换稿时可替换旁白，并调整相应分镜及字幕。
- `compositions/captions.html` 是画面内字幕。工程中的 `captions.srt` 可单独导入剪辑软件。
- Noto Sans SC 文件是为本片文字生成的字体子集。换成新选题时，如新增字符不在子集内，可换成完整版字体。

在配置好的 HyperFrames 环境里，用 `hyperframes preview .` 预览工程，或用 `hyperframes render . --quality delivery -o video.mp4` 导出。

## 选题来源

- [跨境白皮书《跨境进口保健品半成品》](https://mp.weixin.qq.com/s?__biz=MzA3NTM5NjI0OA%3D%3D&mid=2663979749&idx=1&sn=9357465c14edead74b3eeb9eba9c1013)
- [《中华人民共和国进出口货物原产地条例》](https://xzfg.moj.gov.cn/law/download?LawID=1000&type=pdf)
- [《中华人民共和国海关对保税物流中心（B型）的暂行管理办法》](https://dgboc.dg.gov.cn/gkmlpt/content/0/60/post_60427.html)


