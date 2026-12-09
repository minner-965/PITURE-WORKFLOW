# ComfyUI 换人：复刻别人的视频，把人换成杨平

保留参考视频的背景、走位、动作和镜头，只把出镜的人重新生成成杨平，再用杨平的声音配新文案、对上口型，最后用 MixCut 的同一套引擎加标题、字幕和配乐。这条线和 MixCut 分开，用独立的 ComfyUI（端口 8189）。

## 文件夹

| 位置 | 是什么 |
|---|---|
| `AnimateSwap/README.md` | 第一版命令行流程（`pipeline/swap.py`）：预处理、分段生成、拼接、补黑块、配回音频 |
| `AnimateSwap/ComfyUI/` | `extra_model_paths.yaml`（模型放在 `D:/AnimateSwap/models`）和启动脚本 |
| `AnimateSwap工作流/使用说明.md` | **现在用的完整流程**：换人 → 配音 → 对口型 → 加标题字幕，以及多镜头、全身、坐着口播的做法和试过的方案 |
| `AnimateSwap工作流/*.json` | 拖进 ComfyUI 就能用的工作流：`杨平换人_Wan2.2Animate.json`、`杨平对口型_InfiniteTalk.json` |
| `AnimateSwap工作流/坐着口播脚本*/`、`多镜头样片脚本/` | 按镜头切分、遮罩、换人、对口型、肤色统一、插入画面、拼片的脚本 |
| `AnimateSwap工作流/approved_scripts.py` | 文案只取飞书审稿表里通过的稿子和本地已通过稿 |

## 工作原理

1. **换人**：Wan2.2-Animate 14B（INT8）的替换模式。SAM 按文字 "person" 跟踪人物做遮罩，DWPose 提取骨架。原片涂黑人物区域作背景，模型在遮罩里按参考照片重画人，每段 77 帧，后一段接着前一段的最后 5 帧。参考照片固定用 `yp0090_160.png`。原片的脸默认不喂给模型，否则脸会越来越像原来的人。
2. **去字幕和补黑块**：原片字幕在换人这一步一起去掉。模型没填满的纯黑方块，用原片同位置的背景补回去。
3. **配音**：`wwh.cmd speak 杨平 文案.txt 输出.wav`，音色以 `共用/万物荟WWHP/voices/音色登记.json` 里的杨平为准。
4. **对口型**：InfiniteTalk（Kijai ComfyUI-WanVideoWrapper 1.4.8），每个镜头单独做。做之前先重启 ComfyUI，否则内存不够会卡死。
5. **排版**：`make_factory_request.py` 生成请求，交给 MixCut 工厂引擎加标题、字幕、logo 和配乐；再用 `lower_music.py` 按 1 到 4 kHz 把配乐压到比人声低 12 dB。

## 定下来的规则

- 自然、不显 AI 优先于脸像；手表、手串不强制，不因此重做。
- 不加清晰度放大（SeedVR2 试过，人脸很假）。脸小就在生成时裁近。
- 坐着口播先批量做，全身和动作多的排在后面。
- 2026-12-07 起回到正式 ComfyUI（8189）的 Wan2.2-Animate 流程。MoCha、SAM3+SDPose 测试环境已删除，SCAIL-2 暂停。

## 没有上传的

模型（几十 GB）、ComfyUI 本体和自定义节点、参考照片、原片、配音和所有成片。模型名称、来源和许可证写在两份说明里。
