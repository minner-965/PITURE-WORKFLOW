---
name: no-computer-use-in-automation
description: 自动发布、账号检查等自动化流程不能靠 computer use 控制电脑，要用后台脚本
metadata:
  type: feedback
---

账号验证、收件、排期、上传、发布都用后台脚本（MixCut 的 Playwright 组件和 cli-anything-mixcut），不用 computer use 控制鼠标键盘（用户 2026-12-04）。

**Why:** 用户要的是无人值守；控制电脑会占用机器、抢窗口，用户说「怎么能用 computer use 当作自动化」。
**How to apply:** 给 Codex 的提示词写明不许用 computer use 操作 MixCut 或平台网页；只有扫码、短信和安全验证由用户本人处理。规则在 `F:\codex\AGENTS.md`「自动化不控制电脑」。
