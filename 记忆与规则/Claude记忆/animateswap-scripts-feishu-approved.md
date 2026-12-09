---
name: animateswap-scripts-feishu-approved
description: 换人片文案只用飞书上通过的稿（MixCut 已接的审稿表 + 本地已通过稿），不另写；批量也一样
metadata:
  type: feedback
---

On 2026-12-07 the user said ComfyUI swap videos must use our own produced scripts. Those are:
- the scripts approved in Feishu;
- the local approved files, which the user says are also approved on Feishu.

Batch production starts only from Feishu-approved scripts. Reuse MixCut's existing Feishu integration; don't build a new one.

**Why:** Scripts go through 总管's Feishu review; anything else is unreviewed.

**How to apply:** Pick with `F:\codex\AnimateSwap工作流\approved_scripts.py pick --max-seconds N`. It reads MixCut's Feishu rows live via `cli-anything-mixcut content request` (action v2-feishu-row), plus the local approved files. Export the chosen script with `export`, and after the film record it with `use`. Related: [[animateswap-mocha-chosen]], [[scripts-cross-border-wording]].
