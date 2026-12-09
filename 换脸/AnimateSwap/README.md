# AnimateSwap：复刻别人的视频，把人换成杨平

Wan2.2-Animate 14B（INT8）的替换模式：原片的背景、镜头运动、走位和动作都保留，只把人物区域重新生成成参考照片里的人。和 MixCut 分开，独立的 ComfyUI（端口 8189）。

## 用法

1. 启动 ComfyUI：双击 `D:\AnimateSwap\ComfyUI\run_animateswap.bat`（或后台运行），等 http://127.0.0.1:8189 能打开。
2. 跑换人：

```
F:\codex\WechatVideo\_kit\runtime\python\python.exe -I -X utf8 D:\AnimateSwap\pipeline\swap.py ^
  --video 参考视频.mp4 --person D:\AnimateSwap\persons\yp0090_160.png ^
  --prompt "一位中国男士坐在办公桌前对着镜头讲话，穿黑色短袖POLO衫，短发，自然的手势，真实摄影" ^
  --out D:\AnimateSwap\tests\输出.mp4
```

可选参数：`--max-seconds 8`（只做前 8 秒，试效果用）、`--width 480 --height 848`、`--fps 16`、`--steps 6`、`--seed`、`--target person`（SAM3 用来找人的英文词）、`--keep-work`（保留中间文件）、`--face-mode none|blur|full`、`--start-seconds`（从第 N 秒开始，试效果用）。

## 流程

1. 预处理（整段一次）：DWPose 提骨架 → 从关键点裁脸（512×512）→ SAM3 按文字 "person" 跟踪人物 → 扩边 + 方块化成遮罩 → 原片抹黑人物区域作背景。中间文件存无损 FFV1。
2. 分段生成：每段 77 帧，后一段带前一段最后 5 帧接着生成，动作连贯。
3. 拼接：去掉重叠帧，裁到原长度。
4. 补黑块：模型偶尔会把遮罩边缘的黑色填充原样留下，`fill_black.py` 把整块纯黑的 8×8 方块换回原片同位置的背景（羽化 2 像素）。
5. 配回原片音频。

默认不把原片人物的脸部裁图喂给模型（`--face-mode none`）：喂了会把原片人物的长相和夸张表情带过来，后半段越来越不像参考人物。要保留原片表情可以用 `--face-mode full`。

## 速度和限制（2026-12-02 测试，RTX 4060 Ti 16GB）

- 480×848、16fps：预处理 8 秒片段 50 秒；每段（新增 72 帧 ≈ 4.5 秒视频）约 165 秒。40 秒视频约 25 分钟。
- 原片烧进去的字幕如果压在人身上，会被重新生成成乱码，最好用没有字幕的参考视频，或者成片再盖新字幕。
- 人物的嘴型跟原片说话的人一致。配新台词时口型不会对上，需要另外做口型同步。
- 参考照片尽量和原片同景别（半身对半身、全身对全身），穿着按照片生成。
- 成片是 AI 生成的人物，发布时按平台要求标注 AI 生成。

## 模型（D:\AnimateSwap\models）

自定义节点包和 DWPose 模型的来源、版本见 `换脸/README.md` 的“自定义节点包和 DWPose 模型”一节。

| 文件 | 用途 | 许可 |
|---|---|---|
| diffusion_models/wan2.2_animate_14B_int8_convrot.safetensors | Wan2.2-Animate 主模型 | Apache-2.0 |
| loras/lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors | 6 步加速 | Apache-2.0 |
| loras/WanAnimate_relight_lora_fp16_resized_from_128_to_dynamic_22.safetensors | 替换后补光，贴合原背景 | Apache-2.0 |
| text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors | 文本编码 | Apache-2.0 |
| vae/wan_2.1_vae.safetensors | VAE | Apache-2.0 |
| clip_vision/clip_vision_h.safetensors | 参考图编码 | MIT |
| checkpoints/sam3.1_multiplex_fp16.safetensors | 人物跟踪遮罩（Comfy-Org/sam3.1） | SAM License |
