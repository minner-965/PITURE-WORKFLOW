# 现场工厂混剪动态入口 v1

命令：`F:/codex/WHFactory/project/执行工厂混剪.cmd --python F:/codex/WHFactory/project/work/wanwuhui_1125/mixcut_adapter.py --request <UTF-8 JSON 文件>`。只渲染指定 output_file，不收件、不发布、不改历史片号。stdout 为 UTF-8 JSONL：progress、result（file、sha256、manifest）或 error，失败退出非零。

请求：`{"version":1,"title":"...","title_lines":["...","..."],"focus":"标题中重点词","output_file":"绝对路径.mp4","narration":"完整人声文件绝对路径","bgm":"配乐绝对路径","subtitles":[{"text":"...","first":0,"last":50}],"shots":[{"file":"原始视频绝对路径","sha256":"原始视频SHA256","start":0.0,"end":2.0,"first":0,"last":50,"original_sha256":"可选的父原片SHA","original_offset":0.0,"label":"可选来源标注","focus":[0.5,0.5]}]}`。

字幕、成片镜头 first/last 为25fps帧，左闭右开，从0连续覆盖同一总帧数；源 start/end 是真实源秒数，允许按现场引擎在0.69–1.0倍内连续慢放（不循环）；focus为0到1的裁切中心。支持真实素材上已存在的字幕和完整人声；每镜独立音频、裁切、冻结帧、字幕遮挡暂不支持并明确拒绝，调用方必须先经经核实的现有服务预处理，不静默丢弃。带父原片来源时必须给父SHA及时间偏移；按父源时间校验片内不重播。标题行拼接须与 title 相同。失败不替换输出。
