# MixCut CLI-Anything 发布队列适配器

代码位于 `agent-harness`，调用 `src/MixCut.CliBridge`，桥接原项目 PublishInbox、PublishQueue 和 PublishScheduler；不控制网站，不实现另一个上传器。CLI-Anything 上游 https://github.com/HKUDS/CLI-Anything ，采用本机检出的项目和仓库 LICENSE；本适配器 0.1.0，范围是发布队列，不是视频编辑器全功能 CLI。

已安装入口 `F:/codex/CLI-Anything/.venv/Scripts/cli-anything-mixcut.exe`。`--json` 输出 UTF-8 JSON。`inbox configure PATH --platform douyin --account GUID --test` 持久登记路径，`inbox watch` 通过原服务每20秒检查、同机单实例并在单次错误后继续；`inbox status` / `inbox scan` 查看/手动检查。新版 MixCut 后台自身调用同一服务，旧后台进程升级前由单独 watcher 代跑。正常任务默认非测试。

`tasks inspect ID` 的 PostUrl 是已回读的作品链接，PlanNote 列出需补 AI 声明和具体话题，Screenshot 指向发布表单截图。

`tasks list/inspect/import/edit-schedule/confirm` 调用真实队列服务；confirm 只确认指定一条、要求账号和 SHA 匹配，由现有 MixCut worker 处理，绝不直接上传。`preview` 只计算，`plan` 只持久化所选草稿排期且不更新全局窗口。`batch handoff` 通过现有 content/studio.py 的 batch-handoff 发起，需提供 ref、rev 和收件目录。

本轮已用 CLI 迁移、配置、启动自动监看和投递真实批次：15 个测试草稿、标题话题与 SHA 均已回读，重复扫描新增0。首次 handoff 的服务已成功写入，但旧 CLI 回显遇 GBK 编码错误；UTF-8 已修复，未重复交付。当前 watcher 仅本机进程，需在新版 MixCut 后台完成接管前保持运行，不保证机器重启后独立 watcher 自启。真实发布尚未发生。

验证：本地 .NET 构建成功，桌面端报告原服务 35 项测试通过；CLI 本地 unittest 3 项通过，另完成实际迁移、目录收件、去重和真实 SHA 回读。pytest 未安装；没有以其通过冒充完整 CLI-Anything 测试。记录：`docs/验收/06-正式批次收件与回读-20261130.json`。

## 完整口播文案

`content list` 查看素材；`content import VIDEO...` 导入本地视频；
`content stage --ref ID --rev REV --stage ecommerce` 修改环节；
`content generate --ref ID --rev REV --count 3 --source-file 单条转写.txt` 生成稿件；
`content review --ref ID --rev REV --variant VARIANT --decision approve|reject` 审批；
`content rewrite --ref ID --rev REV --variant VARIANT` 重写；
`content export-scripts --ref ID --ref ID --output 文案.md` 导出多素材。
`content batch create --name 名称 --item REF=VARIANT` 仅接受后端已批准的完整稿件；
`content batch list` 查看批次，`content batch render ID`、`content batch handoff ID`
分别调用正常出片和收件接口。`content request 请求.json` 可调用其他 v2 操作。
各命令直接调用配置的内容工作室后端；正式操作前应确认后端已部署对应版本。

自动选镜按字幕停顿切分，单镜约 3 到 5 秒。出片前增量刷新 E 盘素材库；先从已核镜头选画面，确实缺画面才补料，同一份审批最多两轮。讲万物荟自身工厂、资质或证书时使用自有素材。保税仓素材用于跨境物流、入仓和清关。下载素材先核对画面、字幕、商标和水印，合格拆镜留在 E 盘，原始长视频存 I 盘。

### 配乐管理

`cli-anything-mixcut content music on|off` 设置成片配乐；`content music-library list` 查看轮换与待听审曲目。`search 关键词` 只获取候选，`import 音轨路径或音乐直链 --title 曲名 --author 作者 --source-url 来源链接` 下载或导入并筛查。试听返回的 `preview_path` 后，`approve SHA256` 才加入轮换；`withdraw 曲目文件名 --reason 原因` 立即撤回并返回相关成片路径。无独立音乐且有视频来源时可用搜索返回的 `douyin-video:作品ID`，先由 Demucs 分离并再筛查。渲染时按口播主题、本地曲目的节奏、情绪和人声标签，从合适的几首里轮换，并避开上一条用过的曲目。没有理想曲目时使用库内最接近的可用曲目，在配乐记录中写明缺项。先制作纯人声，素材原声静音，在最终混音时加入一次配乐。

### 素材搜索与下载

`factory replenish --keyword 食品工厂` 按词补素材，重复 `--link` 可批量提交抖音链接。用 `factory replenish --keyword-document` 每次读取桌面的「素材搜索关键词.txt」，按空格、逗号和换行拆词并去重。`factory replenish-settings --per-keyword 5` 修改每词下载条数，`factory refresh-assets` 可立即增量刷新。抖音任务复用 MixCut 已登录账号档案；遇验证时保存当前批次，用户在「抖音要验证」窗口处理完成后继续。同批次已完成的搜索和作品不再重复。搜索之间至少间隔 30 秒。联网配乐须通过完整曲目、来源、音频及人声核对，静音或有版权提示可用配乐管理撤回并查用过的成片。

### 发布策略

`policy show` 查看全局设置；`policy set --daily-limit 0 --gap 0 --windows "" --accounts 1` 设置每日不限、无间隔、全天、每平台一个账号；三个 `--ai-douyin/--no-ai-douyin`、`--ai-xiaohongshu/--no-ai-xiaohongshu`、`--ai-channels/--no-ai-channels` 控制平台 AI 声明。`policy account ID --content-types factory,article --factory-ratio 2 --article-ratio 1` 配置账号内容与比例，账号可用 `--daily-limit`、`--gap`、`--windows` 覆盖全局；`--inherit-limit`、`--inherit-gap`、`--inherit-windows` 恢复继承。`policy accounts --id ID --id ID --content-types factory` 批量设置账号内容。手工改过账号或时间的任务不会被自动重排。

抖音同账号发布默认至少间隔 60 分钟，账号后台登录检查默认每 24 小时一次。桌面「发布账号」页与 `policy set --douyin-gap-minutes 60 --login-check-hours 24` 使用同一份设置。抖音间隔和其他已配置的间隔取较大值，未到时间的任务留在队列。手动登录检查和上传前核对照常执行。

抖音后台登录检查、上传和发布共用账号在 `mixcut-store/sidecar/state/browser-profiles/douyin/` 下的无头 Chromium 档案。首次使用会从现有登录状态迁移并复读；登录管理中的重新扫码仍可更新账号状态。检测到验证码时立即停在待处理，保留截图和步骤，不再次上传、不弹出浏览器。若已有提交迹象，继续核对回执。测试用 `tasks prepare-only` 也受同账号间隔限制，且只准备上传表单。

### 生产同步检查

启动与内容页使用同一个 `content sync-check`：检查活动工作区、源码资源、已安装资源、Release 主程序及 CLI bridge、实际发布 sidecar 版本；旧音色备份和历史进度只保留，不作为活动代码。`content sync-check --full` 额外读取并校验音色基础模型 SHA；检查是只读的，报错应先核对对应路径，不能代替完整回归测试。
