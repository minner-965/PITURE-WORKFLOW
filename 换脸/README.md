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

## 自定义节点包和 DWPose 模型（2026-12-09 从原机核对）

ComfyUI 便携版目录是 `D:\AnimateSwap\ComfyUI\ComfyUI`（外层与 `python_embeded` 并排），节点装在其下的 `custom_nodes`。原机装了 6 个节点包，都是 `git clone` 下来的，复原时克隆后切到下面的提交：

| 目录 | 来源 | 提交 |
|---|---|---|
| ComfyUI-GGUF | https://github.com/city96/ComfyUI-GGUF | 6ea2651 |
| ComfyUI-KJNodes | https://github.com/kijai/ComfyUI-KJNodes | 3775437 |
| ComfyUI-segment-anything-2 | https://github.com/kijai/ComfyUI-segment-anything-2 | 0c35fff |
| ComfyUI-VideoHelperSuite | https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite | 775ae69 |
| ComfyUI-WanVideoWrapper | https://github.com/kijai/ComfyUI-WanVideoWrapper | a7439db |
| comfyui_controlnet_aux | https://github.com/Fannovel16/comfyui_controlnet_aux | c2655d2 |

```
cd D:\AnimateSwap\ComfyUI\ComfyUI\custom_nodes
git clone <来源> ; git -C <目录> checkout <提交>
```

每个节点包装好后，用 ComfyUI 自带的 Python 装它的依赖：`..\..\python_embeded\python.exe -m pip install -r <目录>\requirements.txt`。

DWPose 模型由 `comfyui_controlnet_aux` 首次运行时自动从 Hugging Face 下载，存在该节点包的 `ckpts` 目录里，不在 `models` 下。原机有这两份：

| 文件（相对 `comfyui_controlnet_aux\ckpts`） | 来源仓库 | 用途 |
|---|---|---|
| hr16/DWPose-TorchScript-BatchSize5/dw-ll_ucoco_384_bs5.torchscript.pt | hr16/DWPose-TorchScript-BatchSize5 | 人体/脸部关键点（骨架） |
| yzd-v/DWPose/yolox_l.onnx | yzd-v/DWPose | 人体检测 |

人物跟踪用的 SAM3（`checkpoints/sam3.1_multiplex_fp16.safetensors`）是 ComfyUI 自带节点，不在 `custom_nodes` 里。`ComfyUI-segment-anything-2` 是 SAM2 的节点包，当前流程的 SAM3 步骤不依赖它。

提交号来自 2026-12-09 的原机状态，这些节点更新很快，升级前先备份，节点改版后工作流可能要重新接线。

## 没有上传的

模型（几十 GB）、ComfyUI 本体和自定义节点的代码（来源和版本见上一节）、参考照片、原片、配音和所有成片。模型名称、来源和许可证写在两份说明里。
