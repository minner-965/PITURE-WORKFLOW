---
name: animateswap-no-upscaler
description: 换人片不加清晰度放大，用户嫌人脸假；脸小时先放大再生成
metadata:
  type: feedback
---

杨平换人片不加事后清晰度放大（SeedVR2 试过，2026-12-04 被否决）。

**Why:** 用户说"更改后好假的人脸"；同一天说脸小的两条样片"一点也不像杨平，好模糊"。
**How to apply:** 不再提议放大模型。脸在 480 宽画面里小于约 150 像素时，生成时就把头肩放大，用 yp0090_160 那张脸作参考，再贴回。见 [[animateswap-no-invented-accessories]]。
