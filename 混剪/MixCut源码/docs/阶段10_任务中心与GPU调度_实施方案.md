# 阶段 10 实施方案：统一任务中心 + GPU 调度

> 2026-11-28，Claude Code 编写，供 Codex 实施（GPT-6.2 Astra 审阅派工，GPT-6.1 Terra 实施和测试）。
> 依据：《总方案_第二期_数字人与可视化任务中心》第三部分和阶段 10（任务中心的设计以它为准），以及《总方案_第二期_v2_数字人》中阶段 10 新增的三条（单机调度 heavy 任务、切换时释放显存和内存、显示显卡解锁状态）。
> 执行规则不变：只做本阶段 → 对照第 8 节自测 → 写进 `docs/进度.md` → 等人确认后再做阶段 12。
> 遵守仓库 `CLAUDE.md`（商业化 ToC 标准、自我验证、不破坏已有功能）和工作区 `AGENTS.md`（开源优先，记录引入组件）。

---

## 0. 开工前：阶段 11 交接

阶段 11 的结果和数据都在 `docs/进度.md`「阶段 11 · ComfyUI 部署记录」。本阶段会直接用到下面这些：

| 阶段 11 产出 | 本阶段怎么用 |
|---|---|
| ComfyUI 在 `D:\ComfyUI`，入口 `run_mixcut.bat`，只监听 127.0.0.1:8188 | 第 4.4 节：切换 heavy 任务前调用 `POST /free` |
| 实测：C1 显存峰值 15.9 GB，B1 15.2–15.6 GB；4 小时测试期间剩余物理内存最低 0.02 GB，靠 D 盘 64 GB 页面文件撑住 | 同一时间只能跑一个 heavy 任务；第 4.6 节资源提示 |
| LatentSync 不响应 `/interrupt`，只能重启 ComfyUI 来停 | 阶段 14 接入 ComfyUI 时要处理；本阶段在 `IGpuWorker` 接口上留出「强制停止」 |
| ComfyUI 后台启动必须带 `PYTHONIOENCODING=utf-8`、`PYTHONUNBUFFERED=1` | 本阶段不拉起 ComfyUI；阶段 14 拉起时照做 |
| 显卡解锁每次冷启动都要人插 U 盘，FP16 解锁约 72–77 TFLOPS，未解锁约 45 | 第 4.5 节：GPU 状态条显示解锁状态 |
| 开着 MixCut 跑 C2、C1、B1：MixCut 始终响应，工作集 ≤ 202 MB；剩余物理内存最低接近 0，剩余可提交内存最低 45.7 GB | MixCut 自身不是内存压力来源；第 4.5 节按「剩余可提交内存」提示 |
| 本机硬件路径：导出 `h264_nvenc`，解码 `cuda`，whisper `cpu` | NVENC 导出按 heavy 处理；whisper 在 CPU 上时不申请 GPU |
| SageAttention 让 InfiniteTalk 快约 22%（263 → 204 s） | 阶段 14 拉起 ComfyUI 时必须带 `--use-sage-attention` |

阶段 11 还有几项要人来决定或操作，不影响本阶段开工，见第 9 节。

---

## 1. 范围

**本阶段要做**
1. 任务数据：`ProductionTask` 表及迁移，任务状态机，每个任务一个日志文件。
2. `GpuScheduler`：纯逻辑排队规则，写单元测试。外面包一层执行器 `TaskCenterWorker`，负责真正启动、取消、恢复任务。
3. GPU 占用登记 `GpuLease`：MixCut 里现有的 GPU 重活（whisper 语音识别、NVENC 编码导出）都要先向调度器申请，不再各自用静态信号量。
4. 把「导出 → 批量导出方案」改为提交到任务中心执行：每批一个父任务，每个方案一个子任务，带阶段进度。导出页面保留原有的进度、取消和「只重试失败的」体验。
5. 新增「任务中心」页面：GPU 状态条、四张生产线卡片、任务列表、详情面板（阶段时间线、实时日志、输出预览）、任务操作。
6. 重启 MixCut 后，「运行中」的任务标为「已中断」，可以手动重试。

**本阶段不做**（接口留好，后续阶段接入）
- ComfyUI 任务提交、WebSocket 进度和工作流节点图：阶段 14。
- SyncTalk、IndexTTS2：阶段 12–13。
- 科普解读视频的 `progress.json` 接入：阶段 15。
- 发布任务的执行逻辑：仍在发布中心，任务中心只显示汇总。

---

## 2. 现状（2026-11-28 读代码确认，Codex 开工前再核对一遍）

| 位置 | 现状 | 本阶段的影响 |
|---|---|---|
| `Views/ExportView.xaml.cs`（1292 行） | 批量导出的编排写在页面 code-behind：`RunSchemeBatchWithPrecheckAsync` 先做人声分离预检，再由 `RunSchemeBatchAsync` 用 `SemaphoreSlim` 串行导出，进度、取消、失败重试都在这里 | 编排逻辑移到服务层；页面只负责提交任务和显示进度 |
| `Services/Export/ExportService.cs` | `ExportInput.FromScheme(scheme, useVocalsAudio)` 可以从方案重新构建导出输入 | 任务只存方案 ID 和导出配置，重启后可以重建 |
| `Services/Export/MatrixFilmExport.cs` | 导出完成后写入成片文件夹（发布收件箱会扫描这里） | 子任务最后一个阶段沿用它 |
| `Services/ASR/ASRService.cs` | `static SemaphoreSlim WhisperSemaphore = new(1, 1)`。whisper 后端由 `HardwareEncoderProbe.WhisperBackend` 决定，**本机实测为 cpu**（日志 `[HwProbe] encode=h264_nvenc decode=cuda whisper=cpu`） | 后端是 cuda 或 vulkan 时向调度器申请 heavy 占用；是 cpu 时不申请，只保留原来的串行信号量 |
| 数据目录 | `AppPaths.Root` 可以配置，本机是 `F:\codex\WHFactory\runtime\mixcut-store`（日志 `MixCut 启动，数据目录: …`），不一定是 `%APPDATA%\MixCut` | 本文提到的任务目录、锁文件、解锁结果文件一律放在 `AppPaths.Root` 下 |
| `Services/Dubbing/VocalSeparationService.cs` | demucs 有自己的 `DemucsGate` | 先确认 demucs.cpp 是否用 GPU：用 GPU 就按 heavy 申请，只用 CPU 就保留原样 |
| `Infrastructure/HardwareEncoderProbe.cs` | 启动时探测编码器（NVENC / QSV / AMF / CPU） | 编码器是 NVENC 时，导出要占用显存，按 heavy 申请；其他编码器按 light 处理 |
| 发布中心 `Services/Publishing/*` | 独立的 `PublishingDb`（同一个 `mixcut.db` 文件，迁移历史表 `__MixCutPublishingMigrations`），`PublishingWorker : BackgroundService` 用 lease 文件保证只有一个执行者，通过 `Changed` 事件通知界面 | 任务中心照搬这套模式，不另起炉灶 |
| `ViewModels/NavigationItem.cs` | `All = Enum.GetValues`，`AppSettings.LastNavItem` 按枚举序号保存 | 新枚举值加在最后，`All` 改成显式排序（见 5.1） |
| 云端调用（`WanVideoEditClient`、`CloneTtsClient`、`ParaformerAsrClient`、`VoiceCloneService`） | 走阿里云接口，不占本机 GPU | 不进 GPU 调度 |

---

## 3. 数据设计

### 3.1 存储

新建 `Services/TaskCenter/TaskCenterDb.cs`，和 `PublishingDb` 一样使用同一个 `AppPaths.DatabaseFile`，迁移历史表名 `__MixCutTaskCenterMigrations`。在 `App.xaml.cs` 迁移 `PublishingDb` 的地方后面紧接着 `MigrateAsync()`，然后再启动 `TaskCenterWorker`。

### 3.2 表 `ProductionTasks`

字段对应总方案 3.3 节的 JSON：

| 字段 | 类型 | 说明 |
|---|---|---|
| Id | TEXT PK | Guid |
| ParentId | TEXT NULL | 父任务（批次）。子任务的 ParentId 指向父任务 |
| DisplayNo | INTEGER | 界面显示用的递增编号，例如「混剪#0012」 |
| Pipeline | TEXT | `mixcut` / `article_video` / `digital_human` / `publish` |
| Kind | TEXT | 具体处理器，本阶段只有 `mixcut_export_batch`、`mixcut_export_item` |
| Title | TEXT | 例如「批次 012 · 方案 07」 |
| Status | TEXT | 见 3.3 |
| GpuClass | TEXT | `heavy` / `light` / `none`（父任务为 none，只汇总） |
| StagesJson | TEXT | `[{"name":"人声分离预检","status":"done","progress":1,"detail":""}, ...]` |
| Progress | REAL | 0–1，总进度 |
| EtaSeconds | INTEGER NULL | |
| PayloadJson | TEXT | 处理器自己的参数，例如 `{"schemeId":"…","config":{…},"outputPath":"…"}`。**只存 ID 和配置，不存对象快照**，执行时从数据库重建 |
| OutputsJson | TEXT | 输出文件路径数组 |
| Error | TEXT | 给人看的错误描述（已翻译成人话），原始错误只写日志 |
| Pinned | INTEGER | 手动置顶 |
| DeadlineAt | TEXT NULL | 截止时间（发布排期），本阶段混剪导出为空 |
| NightOnly | INTEGER | 只在夜间时段运行（阶段 14 的 InfiniteTalk 会用到） |
| Attempt | INTEGER | 第几次执行，重试加 1 |
| CreatedAt / QueuedAt / StartedAt / FinishedAt | TEXT | |
| LogPath | TEXT | `<AppPaths.Root>\tasks\<Id>\task.log`（完整日志）；界面只显示最后 200 行 |

索引：`(Status, Pinned, DeadlineAt, QueuedAt)`、`(ParentId)`。

### 3.3 状态机

```
queued ──(调度器选中，light 或拿到 GPU)──> running ──> succeeded
   │                                         │ └──> failed ──(人工重试)──> queued
   └─(heavy 但 GPU 被占用)──> waiting_gpu ───┘ └──> cancelled
running ──(MixCut 退出或崩溃)──> interrupted ──(人工重试)──> queued
```

- `interrupted` 是本阶段新增的状态（总方案验收要求「标记为中断」）。启动时把所有 `running` 改成 `interrupted`；`queued` 和 `waiting_gpu` 保持不变，启动后继续排队。
- 父任务的状态由子任务汇总：任一子任务在运行就是 running；全部结束后，有失败为 failed（界面写「部分失败 3/15」），全部成功为 succeeded，全部取消为 cancelled。
- 「重试」只对生产任务开放：对父任务重试，就把其中 failed、interrupted、cancelled 的子任务重新排队；已成功的子任务不重做。这就是现在「只重试失败的」功能的新位置。

### 3.4 进度

- 总进度：各阶段按权重加权。权重由处理器声明，例如混剪导出为「人声分离预检 0.2、合成导出 0.75、写入成片文件夹 0.05」；不需要预检的方案，把预检权重并给导出阶段。
- 剩余时间：按当前阶段的进度速度估算，用最近 30 秒的变化率，前 10 秒不显示（避免跳动）。父任务的剩余时间 = 运行中子任务的剩余时间 + 排队子任务数 × 已完成子任务的平均耗时。
- 写库节流：进度变化至少 1% 或间隔 1 秒才写一次库；界面通过 `Changed` 事件刷新，不轮询数据库。

---

## 4. 调度和执行

### 4.1 `GpuScheduler`（纯逻辑，无 I/O）

输入是当前所有任务的快照、当前时间、夜间时段设置和外部 GPU 占用；输出是「这一轮要启动哪些任务」和「每个 waiting_gpu 任务的排队序号」。规则：

1. 同一时间最多 1 个 heavy（MixCut 内部任务和外部 lease 合计）；light 任务不受这个限制，但总并发上限为 `ConcurrencyPolicy` 给出的数（导出现在恒为串行，保持不变）。
2. 排序：置顶的在前 → 有截止时间的按截止时间从早到晚 → 再按入队时间。子任务继承父任务的置顶和截止时间。
3. `NightOnly` 的任务只在夜间时段开始（例如 0:00–8:00，可跨午夜）；已经开始的不会被中途打断。
4. heavy 任务被外部 lease（例如导入时的 whisper）占用时，进入 waiting_gpu 并显示「等待 GPU（排第 N）· 当前：语音识别」。
5. 不抢占：运行中的 heavy 任务不会因为来了置顶任务而被打断。

单元测试（`MixCut.Tests/GpuSchedulerTests.cs`）至少覆盖：
- 两个 heavy 只启动一个，另一个排队序号为 1；light 不受影响；
- 置顶 > 截止时间 > 入队时间，三种排序组合；
- 子任务继承父任务的置顶；
- 夜间时段：时段内、时段外、跨午夜三种边界；已运行的 NightOnly 任务过了时段不被打断；
- 外部 lease 存在时，heavy 任务一律进 waiting_gpu；
- lease 释放后，下一轮按顺序启动；
- 已取消或已完成的任务不参与排序。

### 4.2 `TaskCenterWorker`（执行器）

- 沿用 `PublishingWorker` 的写法：`BackgroundService`，等迁移完成后启动；用 `<AppPaths.Root>\task-center-worker.lock` 保证只有一个 MixCut 进程在执行任务（双开 MixCut 时，第二个窗口只看不执行，界面上要标明）。
- 主循环：任务状态变化时立即调度，另外每 2 秒兜底一次。调用 `GpuScheduler` 得到要启动的任务，交给对应的 `ITaskHandler` 执行。
- 每个运行中的任务都有自己的 `CancellationTokenSource`；取消时先请求处理器停止，10 秒内停不下来，就结束它挂在 `ChildProcessTracker` 上的子进程。
- 处理器抛出的异常统一经 `ExceptionTranslator` / `ExportErrorMessage` 翻译成人话写入 `Error`，原始异常写入任务日志和 Serilog。

### 4.3 `ITaskHandler`

```csharp
public interface ITaskHandler
{
    string Kind { get; }
    GpuClass GpuClass(ProductionTask task);          // 运行时判断，例如导出看编码器
    IReadOnlyList<StageSpec> Stages(ProductionTask task);
    Task RunAsync(ProductionTask task, ITaskProgress progress, CancellationToken ct);
}
```

本阶段实现 `MixcutExportItemHandler`。父任务 `mixcut_export_batch` 本身不执行，只汇总子任务。

### 4.4 `IGpuWorker` 和 `GpuLease`

- `IGpuWorker`：占用 GPU 的外部服务。本阶段只注册 `ComfyUiGpuWorker`，提供 `ReleaseAsync()`（调用 `POST /free {"unload_models":true,"free_memory":true}`，ComfyUI 没启动就跳过）和 `ForceStopAsync()`（本阶段只留空实现，阶段 14 用来重启 ComfyUI）。阶段 12 再加 WSL（`wsl --shutdown` 或内存上限）。
- 调度器启动一个 heavy 任务之前，如果上一个 heavy 任务属于另一个 worker，就先调用那个 worker 的 `ReleaseAsync()`。
- `GpuLease`：给不走任务中心、但会用到 GPU 的现有代码。用法 `await using var lease = await gpu.AcquireHeavyAsync("语音识别 · xxx.mp4", ct);`。`ASRService` 在 whisper 后端为 cuda / vulkan 时申请（后端为 cpu 时不申请，本机就是这种情况），whisper 仍然串行。lease 在状态条上显示为「当前：语音识别 · xxx.mp4」。导出页面的分镜批量导出、变体导出、配音导出本阶段不迁入任务中心，但用 NVENC 时也要申请 lease，防止和数字人任务抢显存。

### 4.5 GPU 状态条数据

- `GpuMonitor`：常驻一个 `nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu,power.draw --format=csv,noheader,nounits -l 2` 进程，挂到 `ChildProcessTracker`，逐行解析，超过 6 秒没有新数据就重启这个进程。没有 NVIDIA 显卡或找不到 nvidia-smi 时，状态条显示「未检测到 NVIDIA 显卡」，调度照常进行。
- 同一条里显示内存：剩余物理内存、剩余可提交内存（`GlobalMemoryStatusEx`，阶段 11 的 `stability.py` 里有现成写法）。剩余可提交内存低于 8 GB 时标橙色，并在状态条上提示「内存紧张，大任务可能变慢」。只提示，不阻止调度。
- 解锁状态：直接用 `tools/gpu-bench/matmul_bench.py --quick`（阶段 11 收尾时补的脚本：ComfyUI 自带的 Python，4096³ FP16 矩阵乘法，3 次取中位数，约 3 秒），结果写到 `<AppPaths.Root>\gpu-unlock.json`，内容包括本次开机时间和 TFLOPS。MixCut 启动时，如果文件不是本次开机写的，就作为一个 light 任务「检测显卡解锁状态」运行一次（ComfyUI 没装就跳过，显示「未检测」）。≥ 65 TFLOPS 显示「已解锁」，≤ 55 显示「未解锁」，介于两者之间显示数值。只显示，不影响调度。

---

## 5. 界面

### 5.1 导航

- `NavigationItem` 末尾新增 `TaskCenter`（标签「任务中心」）。加在末尾，避免打乱 `AppSettings.LastNavItem` 已保存的序号。
- `NavigationItemExtensions.All` 改成显式数组，把任务中心放在「发布中心」前面。改完要回归：Ctrl+数字快捷键、上次页面恢复、侧边栏依赖警告徽章。

### 5.2 页面布局（按总方案 3.2 节，沿用 MixCut 现有的 `Resources/Theme` 样式）

1. **GPU 状态条**：显卡名、显存（已用 / 总量）、占用率、温度、功耗、内存剩余、解锁状态、当前 heavy 占用者。每 2 秒刷新。
2. **四张生产线卡片**：混剪 / 科普解读 / 数字人 / 发布。各显示运行中、排队、今日完成。科普解读和数字人本阶段没有任务来源，显示「将在后续版本接入」，不显示 0 冒充数据。发布卡片读 `PublishingDb`：今日已发 / 今日计划、失败数；点击跳转到发布中心。
3. **任务列表**：可按生产线和状态筛选；父任务可以展开子任务。每行显示编号、标题、进度条、「阶段 2/3 合成导出」、预计剩余时间；排队任务显示「等待 GPU（排第 2）」。列表用 INPC 局部刷新，不整体替换 `ItemsSource`（CLAUDE.md §5）。
4. **详情面板**（选中任务后显示）：阶段时间线（每个阶段的开始和结束时间、耗时）、实时日志（最后 200 行，自动滚动，可以复制）、输出预览（缩略图走现有的 `ThumbnailCache` / `FFmpegRunner` 抽帧，点击用系统播放器打开）。
5. **操作**：取消、重试（仅生产任务）、置顶 / 取消置顶、打开输出文件夹。危险操作（取消整批）要二次确认；完成后用 Toast 反馈。

### 5.3 导出页面（行为不能倒退）

- 点「批量导出」后，原来的预检、覆盖确认、选目录流程不变；确认后创建父任务和子任务，Toast 提示「已加入任务中心（混剪#0012）」，并带「查看」按钮。
- 导出页面原有的进度区保留，改为订阅这个父任务的进度：显示「串行导出（共 N 个）」、当前方案名、取消按钮（ESC 同样有效）；完成后的结果面板、失败清单、「只重试失败的」按钮都还在，按钮改为对父任务执行重试。
- 用户导出期间切到别的页面，或关掉导出页面，导出不受影响（以前依赖页面实例，这正是本阶段要解决的问题）。

---

## 6. 开源复用评估（按 AGENTS.md 记录）

| 需要 | 候选 | 结论 |
|---|---|---|
| 任务队列和调度 | Hangfire、Quartz.NET | 不引入。Hangfire 面向服务端，自带存储和仪表盘；Quartz 管的是定时触发，不管「同一时间只跑一个 heavy」和置顶 / 截止时间排序。我们的规则用一个纯函数 + 几十行执行循环就能表达，引入框架反而要做适配。把这个缺口和理由写进进度记录 |
| GPU 监控 | NVML（经 NVIDIA 驱动的 `nvml.dll`）、nvidia-smi | 用驱动自带的 nvidia-smi（总方案指定）。NVML 要 P/Invoke 绑定，收益不大 |
| 日志尾部、ETA | — | 自写，几十行 |
| 数据库 | EF Core + SQLite（已有） | 沿用 |

本阶段不新增任何 NuGet 包或二进制依赖。

---

## 7. 实施顺序（每步做完都要构建、启动，并读日志自验证）

1. `TaskCenterDb`、迁移、实体、状态机辅助方法；单元测试覆盖状态汇总和启动恢复。
2. `GpuScheduler` 纯逻辑和单元测试（第 4.1 节的清单）。
3. `TaskCenterWorker`、`ITaskHandler`、`GpuLease`、`IGpuWorker`（ComfyUI `/free`）。`ASRService` 改用 lease，回归导入 → 语音识别。
4. `MixcutExportItemHandler`：把 `RunSchemeBatchWithPrecheckAsync` / `RunSchemeBatchAsync` 的逻辑搬到服务层，导出页面改为提交加订阅。回归第 8 节导出清单的每一项。
5. `GpuMonitor` + 解锁检测（`matmul_bench.py --quick`）+ 状态条。
6. 任务中心页面：卡片、列表、详情、操作，以及导航。
7. 端到端验收（第 8 节），结果写入 `docs/进度.md`。

诊断日志 tag：`[TaskCenterDiag]`（任务状态变化、恢复）、`[GpuSchedDiag]`（每次调度决策：谁启动、谁等待、为什么）、`[GpuMonDiag]`（nvidia-smi 进程启停、解锁检测结果）。自验证时 grep 这几个 tag。

---

## 8. 验收

**总方案原有的三条**
1. 连续提交 3 个混剪批次（每批 ≥ 3 个方案），任务中心正确显示排队序号和进度；`[GpuSchedDiag]` 日志证明同一时间只有 1 个 heavy 任务在运行（本机编码器是 NVENC，所以导出按 heavy 处理）。
2. GPU 状态条每 2 秒刷新一次（日志里能看到采样时间戳的间隔）。
3. 导出进行中强制结束 MixCut 进程，重新打开后，运行中的子任务显示「已中断」，排队的子任务继续排队；对父任务点「重试」，只重做中断和失败的方案，成片完整、能播放。

**v2 新增和本方案补充**
4. 外部占用：本机 whisper 跑在 CPU 上，导入时的语音识别不申请 GPU，导出不应该等它（日志里没有对应的 lease）。GPU 后端下的等待逻辑用单元测试覆盖：whisper 持有 lease 时，导出任务进入 waiting_gpu 并显示「当前：语音识别」，lease 释放后自动开始。
5. ComfyUI 开着并加载了模型时启动 heavy 导出，日志里有 `/free` 调用，之后 ComfyUI 显存回落（用 nvidia-smi 读数证明）。
6. 解锁状态：本次开机解锁过就显示「已解锁」和 TFLOPS；ComfyUI 不存在时显示「未检测」，页面不报错。
7. 导出页面原有功能全部回归（CLAUDE.md「不要破坏已有功能」）：默认 H.264 硬件编码、首帧不黑、记住输出目录、取消 / ESC、失败面板和「只重试失败的」、BGM 人声分离预检和预检失败的处理、成片写入成片文件夹后被发布收件箱识别。
8. 双开 MixCut：只有一个实例执行任务，另一个能正常查看，并标明「由另一个窗口执行」。
9. 单元测试全部通过（原有测试 + 新增的调度、状态汇总、恢复测试）。

---

## 9. 阶段 11 遗留项（需要人决定或操作，不阻塞本阶段）

见 `docs/进度.md` 阶段 11「验收复核」一节，这里列结论：

1. **未解锁状态的对照数据不完整**：本机没测未解锁时的矩阵乘法（目前引用 4060 Ti 8GB 的公开数据），未解锁跑分每条线只跑了 1 次（方案要求 3 次取中位数）。需要人在某次冷启动时**不插 U 盘**正常开机，然后先启动 ComfyUI，再运行 `tools/gpu-bench/locked_baseline.ps1`（约 1–1.5 小时，可以无人值守）。脚本先测矩阵乘法，测出 FP16 高于 60 TFLOPS（说明本次开机已解锁）就直接退出，选错开机不会浪费时间。
2. **是否长期使用 U 盘解锁**：4 小时测试已通过（115/115，最高 72.5 °C，没有掉卡）。代价是每次冷启动都要人在场。由人决定。
3. **FP8 权重版 InfiniteTalk 对比没有做**：要另外下载约 17 GB 的 Wan2.1-I2V FP8 模型；用户已经定了 Q8 / INT8 精度方案，这项对比的意义不大。需要的话由人确认后再下载。
4. **阶段 14 才会用到的两项**：SAM2 权重（Animate「替换角色」模式用）目前由节点在运行时自动下载，阶段 14 要按 `node_assets.json` 的做法提前锁定；relight LoRA 已下载，但当前模板还没用上。
5. **商用前必须处理**：InsightFace buffalo_l 是非商业许可；ComfyUI-LatentSyncWrapper 没有 LICENSE 文件。
