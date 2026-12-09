# 阶段 12 预装：SyncTalk（WSL2）+ 杨平训练准备（2026-12-01）

> Claude Code 记录。用户要求在阶段 10 之前先把数字人训练环境装好，训练放到晚上、由用户叫开始。本阶段不改 MixCut 代码，所有文件在 `D:\SyncTalk` 和 WSL 里，不和 Codex 的 MixCut 窗口冲突。

## 已完成

| 项 | 结果 |
|---|---|
| WSL 功能 | `wsl --install --no-distribution --web-download`：「适用于 Linux 的 Windows 子系统」和「虚拟机平台」已安装，**需要重启 Windows 才生效** |
| `.wslconfig` | `C:\Users\Administrator\.wslconfig`：内存上限 20GB、交换 16GB（交换文件放 D 盘），按方案阶段 12 给 Windows/MixCut/ComfyUI 留余量 |
| SyncTalk 源码 | `D:\SyncTalk\src`，ZiqiaoPeng/SyncTalk @ `43079fb3f349675f6cb33031bb07262f7566cdd5`（2025-09-18），zip SHA-256 `132E9935…39CC89` |
| 随仓库附带的权重 | `nerf_triplane/checkpoints/audio_visual_encoder.pth`（AVE 音频编码器）、UNFaceFlow 两个 .pth、mediapipe `face_landmarker.task` |
| 另下的辅助文件 | 从 AD-NeRF（YudongGuo/AD-NeRF master）下载：`face_parsing/79999_iter.pth`，`face_tracking/3DMM/exp_info.npy、keys_info.npy、sub_mesh.obj、topology_info.npy` |
| WSL 安装脚本 | `D:\SyncTalk\setup_wsl.sh`（重启并装好 Ubuntu 22.04 后在 WSL 里跑） |

## 和方案不一致的地方

1. **许可**：方案写 SyncTalk 代码是 MIT，实际仓库 LICENSE 是 **CC BY-NC 4.0（禁止商用）**。和 InsightFace buffalo_l 一样，商用上线前要换方案或取得授权。BFM 人脸模型同样只许非商用。
2. **版本**：官方环境是 PyTorch 1.12.1 + CUDA 11.3，没有 RTX 40 系（sm_89）的内核。改用 PyTorch 2.1.2 + CUDA 11.8，pytorch3d v0.7.5 和 SyncTalk 的 4 个 CUDA 扩展在本机按 8.9 编译。音频特征用 AVE，不装 tensorflow（只有 DeepSpeech 需要）。

## 待办

| 项 | 谁 | 说明 |
|---|---|---|
| 重启 Windows | 用户 | WSL 功能生效需要重启。重启会中断正在跑的 Codex 任务和 ComfyUI；想保持显卡解锁就插 U 盘启动 |
| 安装 Ubuntu 22.04 | Claude | 重启后：`wsl --install -d Ubuntu-22.04 --location D:\WSL\Ubuntu-22.04`，然后跑 `setup_wsl.sh`（下载约 6–8GB，编译 pytorch3d 约 20–30 分钟） |
| BFM 人脸模型 | ✅ 已完成 | 网盘压缩包要付费拿密码，改用 SadTalker 官方 GitHub 发布里的 `BFM_Fitting.zip`（OpenTalker/SadTalker v0.0.2，404,051,745 字节，SHA-256 `785F77F3…87A9D8`），取出其中 `01_MorphableModel.mat`（SHA-256 `37B1F074…BD4D8E2`），核对结构与 BFM 2009 一致（shapeMU 160470×1、shapePC 160470×199、tl 106466×3），放进 `data_utils/face_tracking/3DMM/` 并已跑 `convert_BFM.py` 生成 `3DMM_info.npy`（190MB） |
| 预处理 + 训练 | 晚上，用户叫开始 | 见下节 |

## 杨平素材评估（`E:\数字人训练视频`）

| 文件 | 时长 | 画面 | 用途 |
|---|---|---|---|
| DJI_…0088_D.MP4 | 5 分 51 秒 | 室外，半身，固定机位，1728×3072 竖屏 59.94fps HEVC | **主训练素材**。中间有一段人站远了（头变小）、有几段手里拿产品，预处理时要剔除头部大小明显变化的片段 |
| DJI_…0089_D.MP4 | 6 分 23 秒 | 白墙前全身，脸只有约 170 像素高，结尾转身走开 | 不适合训练头部模型；可留作阶段 13 全身/走向素材 |
| DJI_…0084_D.MP4 | 2 分 8 秒 | 待看 | 备用 |
| 0083、0085 | 约 1 秒 | 误触 | 不用 |

## 2026-12-01 首次训练结果（杨平）

| 项 | 结果 |
|---|---|
| 环境 | WSL2 Ubuntu 22.04（`D:\WSL\Ubuntu-22.04`），PyTorch 2.1.2+cu118，pytorch3d 0.7.5，4 个 CUDA 扩展按 sm_89 编译 |
| 装环境时修的问题 | ① setuptools ≥ 70 去掉了 pkg_resources → 钉 <70；② 扩展写死 C++14，torch 2.x 要 C++17 → 改成 c++17；③ 3DMM_info.npy 要用环境里的 numpy 1.24 生成；④ mediapipe 新版没有 solutions 且会拉 numpy 2 → 钉 numpy 1.24.4、opencv 4.10.0.84、jax 0.4.23、mediapipe 0.10.14。都已写进 `D:\SyncTalk\setup_wsl.sh` |
| 训练素材 | 0088 去掉 4 段不稳定片段后 4 分 51 秒，裁 1024 方形（x338,y780）→ 512×512、25fps（`D:\SyncTalk\prep\yangping.mp4`） |
| 耗时 | 预处理约 35 分钟；头部 10 轮 06:26–07:07（约 41 分钟）；口型精调 6 轮 07:07–07:44（约 37 分钟）；GPU 满载约 105W |
| 留出帧评估（贴回原画面 `--portrait`） | PSNR 38.2、LPIPS 0.0055、LMD 1.90；官方 May 样例为 37.6 / 0.0117 / 2.83 —— 三项都比官方样例好 |
| 测试视频 | `D:\SyncTalk\results\`：`real_0084_audio.mp4`（20 秒，杨平真人原声，不在训练素材里）、`tts_yangping_audio.mp4`（4.9 秒，克隆杨平配音）、`heldout_ep16.mp4`（留出帧重建） |
| 模型 | WSL `~/SyncTalk/model/trial_yangping/checkpoints/ngp_ep0016.pth` |
| 还没做 | 输出是 512×512 的头部方框；要贴回原 4K 竖屏全身画面（阶段 12 的 `synctalk-infer` 贴回 + 人物层输出）；口型同步需要人眼看视频确认 |

以下是训练前的计划（已执行）：

晚上的预处理计划：从 0088 截取头部稳定的连续片段（目标 4–5 分钟）→ 以脸为中心裁成正方形 → 缩到 512×512、转 25fps、单声道 16kHz 音频另存 → `data_utils/process.py data/yangping/yangping.mp4 --asr ave` → 训练（`main.py … --asr_model ave`，两段，约数小时）→ 用一段配音 wav 测试推理，`--portrait` 贴回原画面。

## 2026-12-01 第二版：四套素材全部训练（无人值守，17:54 全部完成）

结果都在 `D:\SyncTalk\results\`，说明见 `结果说明.txt`。

| 素材 | 方式 | 结果 | 留出帧 PSNR（头部 / 躯干） |
|---|---|---|---|
| 0084 走路走向镜头 | LatentSync（ComfyUI B1 `b1_lipsync`），3–15 秒换成 0089 的另一段台词 | `0084_走路运镜_LatentSync\成片_0084走路_换成新台词口型.mp4`，12 秒 1080×1920，耗时 394 秒 | — |
| 0090 室内坐姿（脸部） | SyncTalk 头部 + 口型精调 + 躯干 | `yp0090\成片_*` | 39.8 / 22.2 |
| 0088 户外半身 v2 | 同上 | `yp0088\成片_*` | 40.2 / 25.7 |
| 0089 白墙全身 | 同上 | `yp0089\成片_*` | 40.6 / 22.3 |

和第一版相比的改动（第一版贴回后"脸会裂开"）：

- `D:\SyncTalk\prep_tracked.py`：按帧跟踪人脸裁剪，不再用固定框。只取同一机位、脸大小稳定的连续片段（至少 8 秒），裁剪中心按 1 秒平滑，并把每帧的裁剪位置写到 `<ID>_track.json`。
- `D:\SyncTalk\pasteback.py`：按 track.json 把 512 渲染贴回原 4K 竖屏，用羽化椭圆融合并合入音频。
- `D:\SyncTalk\train_model.sh`：一条命令走完预处理、头部 6 万轮、口型精调 10 万轮、躯干 15 万轮，再渲染测试和贴回。每步有完成标记，中断后可以接着跑。
- 上游 SyncTalk 的三处补丁（遇到无脸帧会崩）：`patch_landmarks.py`（无脸帧用相邻帧的关键点补）、`patch_lmd.py`（LMD 指标跳过无脸帧）、`patch_blendshape.py`（mediapipe 没给 blendshape 时沿用上一帧）。

结论：

- 用头部版本（`成片_*_head.mp4`），贴回自然，没有接缝。
- 躯干模型会把随裁剪框移动的背景也学进去，贴回区域里有背景拖影，所以 PSNR 只有 22–26，暂不使用。
- `指标_*.txt` 是空的（脚本 grep 没抓到），以上 PSNR 是从 `render_heldout_*.log` 里取的。

还没做：

- 口型同步要人眼看片确认。
- WSL 虚拟盘在 D:（D: 只剩约 3–4 GB），要迁到 E:。
- SyncTalk、BFM、buffalo_l 都是非商用许可，商用前要更换或买授权。

## 2026-12-02 已全部删除（用户决定）

- WSL Ubuntu-22.04（环境、训练数据、yp0088/yp0089/yp0090 模型）已注销删除，`D:\SyncTalk`（脚本和成片）由用户手动删除，`.wslconfig` 和 E: 上的 swap 已删除。
- 原始训练素材 `E:\数字人训练视频` 保留。
- 杨平换人改走独立的 Wan2.2-Animate 替换流程，见 `D:\AnimateSwap\README.md`。
