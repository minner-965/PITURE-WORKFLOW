# VSR 修补运行时

上游 https://github.com/YaoFANGUK/video-subtitle-remover，固定提交 `66241f64c1be5ea6673bb33d10862324258e97ad`，项目许可证 Apache-2.0，许可文本位于 `E:/AI-Models/vsr-pinned/LICENSE`。本地按该提交选择性安装 STTN 和 LaMa 的代码及模型，不使用 ProPainter。模型许可需按各模型上游另行核实，不能仅凭仓库许可证推断。

调用 `vsr_inpaint.run(frames, masks, outputs, mode='sttn')`，三个列表等长，输入图像和灰度 mask 尺寸一致，mask 中任何非零值代表需要修补，输出须为 PNG，最多 30 帧；`mode='lama'` 用逐帧静态模型。调用方负责检测并生成每帧 mask，接口不检测字幕或圈箭头。输出列表包含覆盖率、输出路径、GPU、模式及解码后 mask 外是否像素不变。调用内部持有共享 gpu_slot，调用方不能在另一个进程持锁期间等待它。

调用入口为上游 `backend/inpaint/sttn/network_sttn.py` 的 `InpaintGenerator` encoder/infer/decoder，处理逻辑对应 `STTNDetInpaint.inpaint`，但传入逐帧变化的 mask；LaMa 调用上游 `backend/inpaint/utils/lama_util.py` 和 TorchScript 模型。上游外层包装使用单一 mask，故此处直接适配其底层推理。STTN 根据逐帧 mask 的并集裁取局部区域，最小 432×240，超出时再缩放；局部细节仍可能受损。短窗口接缝尚待验证，不能视为成片质量保证。

模型位于 `E:/AI-Models/vsr-pinned/backend/models`：sttn-det/sttn.pth SHA256 `25b0c2c30042d82efd1893bd42ec726764262d94115393a1718f8d65d2a7817b`；big-lama/big-lama.pt 由同提交五个分片按序拼接，SHA256 `7ba7aa7ac37a4d41fdbbeba3a2af7ead18058552997e3a3cd1a3b2210c9e6b4c`。运行环境优先使用 `MIXCUT_VSR_PYTHON` 环境变量指定的 Python，未设置时复用 `D:/AnimateSwap/ComfyUI/python_embeded/python.exe`，PyTorch 2.14.1+cu130，OpenCV 5.1.0；该外部环境被改动时需要重新验证。

2026-12-07 合成 smoke：3 帧 216×120 RGB，逐帧移动矩形遮罩，STTN 和 LaMa 均在 NVIDIA RTX 4060 Ti 上完成，六帧解码后 mask 外像素完全相同。测试仅验证执行与遮罩边界，未对原片或修补美观度做验证。

## 权重许可与正式使用状态

本次仅在本机做修补和质检。VSR 项目采用 [Apache-2.0 许可证](https://github.com/YaoFANGUK/video-subtitle-remover/blob/66241f64c1be5ea6673bb33d10862324258e97ad/LICENSE)。STTN 权重取自锁定提交的 `backend/models/sttn-det/sttn.pth`，与 [STTN 原作者 README](https://github.com/researchmm/STTN) 提供的 [预训练权重](https://drive.google.com/file/d/1ZAMV8547wmZylKRt5qR_tC5VlosXD4Wv/view) SHA256 相同。[原仓库采用 MIT](https://github.com/researchmm/STTN/blob/master/LICENSE)，其许可文本未单独描述外置权重。LaMa 权重由锁定提交的五个分片拼接，[模型权重许可问题](https://github.com/advimman/lama/issues/366)仍缺少维护者明确答复。

## 真实样片测试

2026-12-07 对 `四补/label-positive.mp4` 的第 36–44 帧（30fps，约 1.20–1.47 秒）在 RTX 4060 Ti 使用手工 mask `x=[273,447), y=[975,1024)` 测试 STTN 与 LaMa；此段含「这个步骤」。两种模式各九帧输出均验证 mask 外像素不变。但人工检查可见字幕覆盖机器和红色气管区域，遮罩内部 STTN 模糊、LaMa 重绘出不可信细节，无法保证机器真实结构，未通过正式使用要求。STTN 改用局部原生 432×240 ROI 后依然有缺损。对照图 `E:/AI-Models/vsr-pinned/real-smoke/compare40.png`；旧全帧缩放基线 `baseline-compare40.png`；另外 `compare36.png`、`compare44.png` 展示时序端点。此次没有修改原片或正式素材库。


