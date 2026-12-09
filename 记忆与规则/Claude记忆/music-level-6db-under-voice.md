---
name: music-level-6db-under-voice
description: 万物荟混剪和科普的配乐音量，说话时比人声低约 6 dB
metadata:
  type: feedback
---

配乐说话时比人声低约 6 dB，混剪和公众号科普一样。用户试听时先选了 3 dB，听正式成片后说「大声了一点，小一点声」，于是改为 6 dB（2026-12-03，用户看过 6 dB 的正式成片并通过）。

**Why:** 旧规则低 21.5 dB 完全听不到；3 dB 又偏大。
**How to apply:** 不要按常规的 15–20 dB 调轻；审片时量成片实际音量，不只看报告写「已加配乐」。相关：[[captions-no-punctuation]]

2026-12-03：ComfyUI 换人片「跨境保健品新规」按 6 dB 出片，用户说「bgm 怎么这么大声，说什么都听不到」。那首曲子偏亮，1–4 kHz 只比人声低 1.7 dB。换人片改用 `AnimateSwap工作流\lower_music.py`，让 1–4 kHz 低 12 dB（整体约低 18 dB），用户听后说可以。混剪和科普的 6 dB 规则没有改，用户没说要改。
