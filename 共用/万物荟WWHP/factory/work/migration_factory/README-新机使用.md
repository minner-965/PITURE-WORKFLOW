# 万物荟工厂宣传混剪 · Windows 离线迁移

这是 2026 年 11 月 27 日的生产项目快照。新电脑可以直接看原成片、用已验收的人声和原素材重剪，也可以用本机 VoiceStudio 为新稿生成真真或杨平的声音。第一次使用从下面三步开始。

## 一、在新电脑打开

1. 把交付目录中的 `WanWuHui-Factory-20261127.zip` 和旁边的 `Extract.cmd` 放在一起。选一个空间够用的本地 NTFS 盘。双击 `Extract.cmd`，输入一个新的空目录，例如 `D:\WHFactory`，直接回车。也可以在终端运行 `.\Extract.cmd "D:\WHFactory"`。这个目录是下文的“包根”。解包器会边写边核对所有文件的 SHA-256。中途断开时，再填同一目录即可校验并续解。若提示空间不足，另选空间更大的盘。压缩包本身和展开内容各占一份空间，具体容量见交付目录中的《迁移验收.txt》。
2. 显示 `PASS` 后，打开包根，双击 **`00-首次配置.cmd`**。它将制作工程、素材、字体、模型和角色路径定位到新盘，并生成新的项目执行入口。在屏幕上出现 `Ready` 后继续。建议用 Windows x64 的本地短路径，原机使用 16 GB 内存和 CPU 推理。运行环境、字体、模型和程序已随包提供；配音第一次启动需要加载较大的权重。需要 Windows 的 Visual C++ x64 运行库时，可运行包内经签名核验的 `tools\VC_redist.x64.exe` 后重新配置。
3. 在新电脑的 Codex 里打开 **`D:\WHFactory\project`**。第一条消息可以直接写“请先读项目 AGENTS.md、work/migration_factory/context/新机接手.md 和 项目定稿.md，然后按 08 的排版、10–12 的真真口播制作接下来的文案。先检查本机包内工具可用。”工程内的项目规则和对话索引会随这个目录一起打开。个人 Codex 用自己的账号登录。包中另有原机版本的 Windows x64 Codex CLI，在 `tools\codex-cli`。桌面应用及项目规则的官方说明见 [Windows 应用文档](https://learn.chatgpt.com/docs/windows/windows-app) 和 [AGENTS.md 文档](https://learn.chatgpt.com/docs/agent-configuration/agents-md)。

PowerShell 命令示例均按包根为 `D:\WHFactory` 编写。实际选择别的目录时，只需替换开头的路径。压缩包保留了迁移前的文件字节，首次配置后工作副本里的原机路径会更新。保留原 ZIP 可随时在另一个空文件夹重新展开。

## 二、先验收，再接新稿

首次配置会自动检查渲染工具、四条代表片、配音角色与模型摘要。以后可在 PowerShell 中单独复查。下列检查覆盖 Python、FFmpeg、模型、字体，以及四个已交付的代表片。

```powershell
Set-Location 'D:\WHFactory\project'
.\执行工厂混剪.cmd --check
.\执行工厂混剪.cmd --verify 08 10 11 12
```

| 片号 | 成片、版本 | 时长 | 字幕 | 重点观察 |
|---|---|---:|---:|---|
| 08 | 值不值得为一个圆角开模，排版优化版 | 36.24 秒 | 21 | 首帧主标题完整，圆片和三角片辨识清楚，标题在约 2.52 秒退出 |
| 10 | 报价单上那两个字 | 37.56 秒 | 22 | 每粒 500 毫克与每份 500 毫克分清，两粒一份时折合每粒 250 毫克 |
| 11 | 碎瓶之后，先看纸箱 | 36.40 秒 | 20 | 采用补录后的“试寄一趟”，末句读到“还在不在原位” |
| 12 | 渠道开口要独家 | 36.40 秒 | 20 | 先讲单瓶与双瓶礼盒，再问平台与期限，读完“卖到几月” |

原成片双击 `project\outputs` 中的 MP4 即可播放。验证渲染能力时，可以在一份工作副本中从第 10 条开始：

```powershell
.\执行工厂混剪.cmd 10
.\执行工厂混剪.cmd --verify 10
```

这会写入对应的项目输出位置。如需留存自己的改版，先复制或另命名该版成片。重导认可版 08 用 `.\执行工厂混剪.cmd 08 --brand-preview`。重导 10–12 用 `.\执行工厂混剪.cmd 10 11 12`。已验收的录音、编码参数、镜头入点、图示、音乐入点、字幕时点和字体均有存档。每集 `delivery.json`、`voice-check.json` 和 `phone-contact.jpg` 可用于比对，四个代表片的 MP4 和编码音视频基准在 `project\work\migration_factory\runtime\golden-media.json`。

## 三、找到每一类内容

| 位置（相对包根） | 用途 |
|---|---|
| `project/AGENTS.md`、`project/work/wanwuhui_1125/制作规则.json` | 当前执行规则。前者适合阅读，后者直接供制作脚本加载。 |
| `project/work/migration_factory/context` | 用户与助手的项目对话、批注与修改、制作协作、执行事件索引、附件索引、现行偏好和历史记忆。先看《新机接手.md》和《项目定稿.md》，具体原话按《索引.json》定位。 |
| `project/work/wanwuhui_1125/new` | 各批口播与镜头 JSON、分段录音、已选用的 take、每集字幕、图示、封面预览、成片验收。片号目录 08、10、11、12 是当前参考。 |
| `project/outputs`、`project/work/trial`、`project/work/wanwuhui_1125` | 现存各版成片、试听、较早试剪和可追溯的工程中间件。 |
| `media/shared` | 原 `E:\素材共享` 的素材目录，包括工厂、包装、仓储、剪映音乐、公司组合商标及透明版。 |
| `media/openings` | 原 `she\outputs` 开头素材目录，保留目录结构和已有打包件。 |
| `runtime` | 项目自带 Python、PowerShell、MixCut、FFmpeg/FFprobe、字幕对齐及音频处理依赖、Whisper/Demucs 模型、字体和跨工程的运行依赖。 |
| `voice-assets` | VoiceStudio 安装版本、隔离的运行环境、语音引擎、模型、项目角色数据库种子、参考音和原始录音资料。 |
| `project/work/voicestudio` | VoiceStudio 安装程序、源码、历史测试、真真重建与杨平双 11 试听、参考及确认资料。 |
| `project/work` 中的 MixCut、Demucs、Whisper、FFmpeg 及构建工具目录 | 原项目保留的开源源码、工程、发布件、SDK、编译工具及安装排查记录。平时先使用已验证的包内二进制。 |
| `catalog.json` | 路径、原始文件长度和 SHA-256 的完整清单。另见交付目录外层的 ZIP 校验值。 |

本项目的历史以项目文件的形式携带，新会话可以直接检索。可选的 `project\work\migration_factory\context\导入本项目定稿记忆.ps1` 能把定稿偏好添加到新电脑本用户的记忆目录；它会核对同名文件。原始记忆和历史规则也逐份保存在 context 中。历史上明确清理的旧杨平桌面参考《11月25日.mp3》及相关旧分轨见《附件索引.json》。01、02 的旧成片以及 01–03 的早期企业配乐参考 MP4 已在原机清理；可用随包切片复原对应旧版画面。03 后续两版有完整 MP4。原截图 `1.PNG` 按当时消息的附件归档。

**工具版本与原始依据**保存在项目内。MixCut 源码与说明在 `work/mixcut-windows-main`，VoiceStudio 的 v0.5.8 安装包、`release.json`、源码及 LICENSE 在 `work/voicestudio`。FFmpeg、Demucs、Whisper 的可执行文件随 `runtime/MixCut/bin` 携带。正式语音模型的固定摘要、角色种子和验证步骤见 `work/migration_factory/voice/voice-integrity.json` 和《配音离线迁移说明.md》。历史 MOSS 引擎的固定源码、通用模型、离线依赖在 `voice-assets/optional-moss`。新标题全字库的来源与 OFL 保存在 `work/migration_factory/new-episode-font`。这些 work 路径均从 project 算起。软件原项目见 [MixCut](https://github.com/RoshanGH/mixcut-windows) 和 [VoiceStudio v0.5.8](https://github.com/debpalash/VoiceStudio/releases/tag/v0.5.8)。

## 四、用原角色生成新口播

新机首次配置已经建立包内角色环境。两种正式角色都用本机 VoiceStudio 的 CosyVoice 3 Q8。**真真**用工厂角色 `5f44ffc0`，成片保持音高的 **1.1 倍速**；**杨平**用双 11 新版工厂角色 `9524645c`、桌面角色 `4e06f14f`，当前为 **1.0 倍原速**。杨平的验收试听在 `project\outputs\杨平新旧配音试听\新版杨平-1.0倍速.mp3`。真真的验收视频以 08 优化版和 10–12 最终版为准。7 段真真原视频与双 11 原 MP3 在 `voice-assets\references`。

单独试音时从**包根**执行：

```powershell
Set-Location 'D:\WHFactory'
$voice = '.\project\work\migration_factory\voice\prepare-voice.ps1'
powershell -NoProfile -ExecutionPolicy Bypass -File $voice -BundleRoot . -Action verify
powershell -NoProfile -ExecutionPolicy Bypass -File $voice -BundleRoot . -Action speak -Voice zhenzhen -Output .\voice-test\真真首次.wav
powershell -NoProfile -ExecutionPolicy Bypass -File $voice -BundleRoot . -Action speak -Voice yangping -Output .\voice-test\杨平首次.wav
```

脚本默认读随包的 UTF-8 试音稿。要试自己的稿，增加 `-TextFile .\新稿.txt` 并指定新的输出名。单独试音得到角色原速原录。工厂视频工作流在合成后统一对真真做一次保音高的 1.1 倍调整，配乐保持原拍速。直接复现老片时复用该片已批准的 take；新句生成具有随机性，跨硬件试听以音色、读音、气口、数字和末字为准。需要查看 MixCut 或 VoiceStudio 界面时，使用 runtime 和 voice 子目录的便携启动说明，以便程序加载同一套素材、模型及角色。

## 五、在 Codex 里制作下一条

1. **保存原稿。** 给新片分配未使用的编号。在 `work/wanwuhui_1125/new` 参照 `10-12口播.json` 新建批次口播 JSON。每集保存 `name`、原稿约数 `seconds`、`blocks`。每个 block 是一次连贯的录音，里面按语义划成手机上一行能读完的字幕；拼接后与原文逐字比对。标题单独保存在 `name`，口播从正文第一句开始。
2. **刷新素材和选镜。** 让 Codex 读取包内两个素材根并调用项目原刷新逻辑。参照 `new/10-12镜头.json` 建本批次镜头单。每段记录起始字幕编号、视频内容哈希前缀、素材入点和构图；第一段从编号 0 开始。背景音乐填当前库里真实文件名、入点和节拍。逐镜看实际画面是否与台词相符。对于真实库中没有的破损、商品配置、数量或条款，用标明“示意”的简图讲清。
3. **录音和对齐。** 在制作规则里登记新片、批次、脚本路径、镜头单和输出目录。真真可照 10–12 的 `zhenzhen_production.series` 登记；加上 `episodes`、`branding.production_episodes`、`intro_title_end_cue` 和该片 `layout`。其他角色按该角色的模型、ID、参考与速度配置安排录音。先产原速分段 WAV，逐句核对文字、听尾音，必要时补录同角色，锁定批准录音后对齐。检查容易读混的计量单位、量词、否定和疑问词。
4. **排版。** 以 1080×1920、25 fps 为基准，首帧完整显示主题。样片 08 使用 135 px 两行重宋体、一个关键词用深绿；首段字幕 65 px，正文 93 px 基准，按单行安全宽度缩放。口播字幕左右至少各留约 6%，短句自然居中。组合商标的香港製造圆章、萬物薈和 Vis Naturalis 按原比例整体置于左上。标题退出时间根据新画面和可读性决定。已有标题使用原字形子集；新标题用随包全字库 `../migration_factory/new-episode-font/NotoSerifSC-Black.ttf`（此路径从 `work/wanwuhui_1125` 计算）。如标题含生僻字，渲染首帧核对字形。
5. **混音和时长。** 配乐从本批实际素材中选明亮、适合企业宣传的曲子；对白段的人声与配乐电平差读取 WHFactory 权威制作规则。使用源分轨一次性混音，共同限幅后定整体响度，再对最终 AAC 验收。检查整段停顿、专有名词和最后一个字，按实际收音结束收尾。保留每段原音、批准时点、替换记录、混音分轨。
6. **交付。** 从根入口传入已登记片号，生成完整 MP4。核对每条字幕与原稿、镜头满帧、配音与字幕切换、首帧标题、商标和尾音。用手机尺寸查看首帧、标题退出、图示和收尾。在当集目录保留 `cutplan.json`、`layout.json`、`voice-check.json`、`delivery.json` 和手机校样。用户确认新的修改后，把新要求写进执行参数或脚本、项目规则和项目记忆，记录生效范围和对应样片。

## 六、常见恢复操作

| 现象 | 处理 |
|---|---|
| 解包中断、文件数量或 SHA 不一致 | 同一 ZIP、同一未配置目录重新运行 Extract.cmd。先将大文件完整复制到本地 NTFS 盘；在 PowerShell 用 `Get-FileHash -Algorithm SHA256 .\WanWuHui-Factory-20261127.zip` 对照交付目录的 SHA-256。 |
| 工程仍然找原机 C 盘用户名或 E 盘素材 | 先确认 Codex 打开的是解包后的 project。从包根重跑首次配置，再用 project 下的新入口。对话、原始采集清单和历史日志保留当时的路径文字；实际渲染用重定位后的路径。 |
| 迁移后找不到模型、语音角色或端口已占用 | 先从 voice 子目录的便携入口运行 verify，核对项目角色和模型。默认 Q8 端口为本地 43917；独立试音可用 `-Port` 指定空闲端口。正式混剪按同一规则配置端口。 |
| 回放原样片与重新生成的声音有差别 | 对老片核对 `approved-takes.json`（如有）、`raw.source.json`、参考录音和 `narration.wav`，再查是否重复加速。新稿先对听同角色的一句，再确认整篇。 |
| 想把生产工程交给另一台电脑继续改 | 保留母版 ZIP、SHA 校验值及新电脑当前工作工程。新拍素材、补录、修改过的规则、最后确认的成片和记忆属于新机后续增量，应另作下一次快照。 |
