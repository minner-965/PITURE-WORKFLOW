# 阶段 10 交给 Codex：开工指令

> 2026-11-29，Claude Code 整理。用户已确认阶段 10 交给 Codex 实施。
> 把下面「粘贴给 Codex」整段原样贴进 Codex 桌面版的**新窗口**（数字人线单独一个窗口，不在 MixCut 正在做阶段 5 的那个窗口里），工作目录选 `F:\codex\WHFactory\project\work\mixcut-windows-main`。
> 2026-11-30 补充：用户说数字人暂停，等阶段 10 之前的阶段做完。两个窗口改的是同一个仓库，而且仓库没有 git，同时改会互相覆盖。所以新窗口可以先读方案、核对代码、写差异记录，**等 MixCut 窗口把前面的阶段做完、用户确认后再改代码**。

---

## 粘贴给 Codex

```text
实施 MixCut Windows 第二期「阶段 10：统一任务中心 + GPU 调度」。

按工作区 AGENTS.md 分工：GPT-6.2 Astra（Ultra）主 Agent 审阅方案、派工、验收；GPT-6.1 Terra 子 Agent 实施和测试。

先读（按顺序）：
1. 仓库根目录 CLAUDE.md：商业化 ToC 标准、自我验证铁律、不破坏已有功能 SOP、构建防卡死流程（后台构建 + 每 60 秒查一次）
2. docs/阶段10_任务中心与GPU调度_实施方案.md：本阶段的唯一依据，第 7 节是实施顺序，第 8 节是验收清单
3. docs/总方案_第二期_数字人与可视化任务中心.md 第三部分（任务中心界面和数据的原始设计）
4. docs/进度.md 中「阶段 11」各节（ComfyUI 部署、实测显存/内存、硬件路径）

开工前提（不满足就停下报告，不要改代码）：
- docs/进度.md 里阶段 10 之前的各阶段都已完成并经用户确认。
- 另一个 Codex 窗口正在这个仓库做 MixCut 的其他阶段；本仓库没有 git，两个窗口同时改会互相覆盖。用户明确说「可以开始改代码」之前，只读代码、核对方案、把差异写进 docs/进度.md 的「阶段 10 开工前核对」一节。

硬性要求：
- 只做阶段 10。不要接入 ComfyUI 生成（那是阶段 14），不要动 D:\ComfyUI 和 D:\ComfyUI_models。
- 动手前按方案第 2 节重新核对一遍现有代码（PublishingWorker、PublishingDb、ExportView 批量导出、NavigationItem、AppPaths、HardwareEncoderProbe），和方案不符的地方先在 docs/进度.md 记下差异和处理办法再改。
- 导出页的现有能力不能倒退：进度、取消、只重试失败项、批量导出记忆目录、默认 H.264 硬件加速。
- 所有新 Process.Start 都挂 ChildProcessTracker；所有 async void 全包 try/catch；用户可见报错一律人话。
- 新增诊断日志 [TaskCenterDiag] [GpuSchedDiag] [GpuMonDiag]；GpuScheduler 的单元测试按方案 4.1 节的列表全部写上并通过。
- 引入任何开源组件都按 AGENTS.md 记录地址、许可证、锁定版本、调用入口（方案第 6 节已评估不引入 Hangfire / Quartz）。
- 每一步做完：构建 → 启动 MixCut → 读日志实证，再进下一步。

完成标准：
- 方案第 8 节验收 1–9 逐条自测通过，每条写清怎么测的、日志里看到了什么、数字是多少。
- 结果写进 docs/进度.md 新的「阶段 10」一节，并把 docs/总方案_第二期_v2_数字人.md 状态表里阶段 10 改成「已完成，待确认」。
- 做完停下等人确认，不要开始阶段 12。
- 不 commit、不 push、不发版。
```

---

## 附：交接时的状态（供审阅时参考）

- 阶段 11 已完成，未解锁状态的对比数据待补（需不插 U 盘开机后跑 `tools\gpu-bench\locked_baseline.ps1`），不阻塞阶段 10。
- 本机 ComfyUI 正在运行（带 SageAttention），MixCut 已关闭。阶段 10 自测时如需模拟 GPU 占用，可以开着 ComfyUI；不要停掉或改动它的安装。
- 待用户决定：长期是否用 U 盘解锁；是否补做 FP8 对比（约 17 GB 下载）。
