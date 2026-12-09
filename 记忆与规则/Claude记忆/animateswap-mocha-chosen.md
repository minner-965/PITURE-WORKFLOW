---
name: animateswap-mocha-chosen
description: 坐着口播换人：2026-12-07 用户删掉测试环境 E:\ComfyTest，改回正式 ComfyUI 8189（Wan2.2-Animate 流程）；MoCha 已不用
metadata:
  type: project
---

On 2026-12-06 the user picked MoCha in the isolated test setup (E:\ComfyTest, port 8190).
On 2026-12-07, after seeing the full MoCha film, they had me stop it and deleted E:\ComfyTest themself (MoCha model included).
They also said to use the production ComfyUI from now on.

The MoCha film had two problems:
- the face changes at chunk seams, because MoCha has no continuation;
- the caption inpaint left a blur band.

Production (`D:\AnimateSwap`, port 8189) does Wan2.2-Animate swap → InfiniteTalk → iptone/ipbg. The scripts are in `F:\codex\AnimateSwap工作流\坐着口播脚本*`, and steps are in 使用说明.md.

**Why:** Long shots stay consistent with Animate's continuation, and the user wants one production path.

**How to apply:** Make swap videos on 8189 with the production scripts. Don't rebuild a test environment or bring back MoCha unless the user asks.
