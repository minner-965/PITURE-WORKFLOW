# MixCut CLI adapter scope

MixCut Windows source: ../src/MixCut. PublishingCenter calls PublishQueue, PublishScheduler and PublishingWorker. The bridge uses those same .NET services against the configured MixCut database. `preview` invokes the scheduler as a pure calculation; `schedule` and `confirm` mutate the selected task via the queue. Confirm schedules work for the existing MixCut worker; it does not implement an uploader. The harness does not create browser sessions or drive the GUI.

This is a focused publishing-queue adapter, not a complete command-line replacement for the video editor. No session undo is exposed because publishing actions use durable service transactions and have no general undo semantics.

完整口播接口：`content` 对接工作室 v2 操作，支持多素材文案导出及已批准稿组批；
批次渲染和收件必须按实际授权执行。详见 README。

用 `content list` 读取登记音色的版本和语速。`content voice-preview 杨平` 返回按当前音色合成的 WAV。`content music on` 和 `content music off` 切换单条及批量成片的配乐，与桌面开关共用生产设置。正式音色与用曲由同一渲染器确定，每条的用曲和实际电平记录在批次成片资料中。
