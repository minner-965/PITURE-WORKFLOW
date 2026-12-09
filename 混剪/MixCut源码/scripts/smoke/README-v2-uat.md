# Windows 沙盒验收 MixCut 原文轻改 v2

需要已经启用 Windows Sandbox 的宿主机，以及可运行的自包含 MixCut 桌面包、离线 sidecar、本地模型与模型所需的 VC++ 运行库。使用单独的测试库，沙盒内的界面测试会编辑其中一条测试稿。

## 准备测试数据

在测试资料目录放入 `fixture.json`，包含 `settings`、`ref` 和 `rules`。选用已逐镜校正的固定标题片，将原片、缩略图及镜头路径指向来宾可读的测试副本。要复现已有稿件的审批状态，请搭配校稿时使用的品牌配置和词库。

在证据目录保存 `guest.ps1`。例如下面这段可以反复验证固定标题、重开后读回、禁词拦截和恢复有效标题。

```powershell
$params = @{
    Application       = 'C:\App\MixCut.exe'
    EvidenceDirectory = 'C:\Evidence'
    SourceText        = '核对画面后确认，全片使用固定标题。'
    TitleOne          = '跨境保健食品工厂'
    TitleTwo          = '从产线看到装车'
    ForbiddenWord     = '治疗'
}
& 'C:\Smoke\v2-uia.ps1' @params
```

## 启动沙盒

在本目录打开 PowerShell。以下示例使用 `C:\MixCut-UAT` 存放验收输入和输出，将路径换为实际测试目录。

```powershell
$uatRoot = 'C:\MixCut-UAT'
$evidence = Join-Path $uatRoot 'evidence'
$config = Join-Path $uatRoot 'uat.wsb'
$inputFolders = @{
    Publish           = Join-Path $uatRoot 'publish'
    FixtureDirectory  = Join-Path $uatRoot 'fixture'
    ModelDirectory    = Join-Path $uatRoot 'model'
    EvidenceDirectory = $evidence
    Output            = $config
}
.\new-v2-sandbox-config.ps1 @inputFolders
.\start-v2-sandbox.ps1 -Configuration $config -SessionRecord (Join-Path $evidence 'session.json')
```

启动器先等 `WindowsSandbox` 和 `WindowsSandboxClient` 都退出。超时后，它用上一次记录的进程名、PID、启动时间和路径核对身份，先请求正常关闭，必要时结束残留进程。遇到身份不符的会话会停下。确认两个进程都已退出后才启动 `uat.wsb`。

WSB 将程序、模型、测试资料和本目录映射为只读，另将证据目录映射到来宾可写的 `C:\Evidence`。来宾启动脚本安装测试所用的离线 sidecar，导入单条测试资料，然后启动常驻的 `v2-guest-runner.ps1`。若本地模型需要额外运行库，请把已配好的完整运行时放进模型目录，或将对应 VC++ DLL 提供给来宾的运行时搜索路径。

## 在同一沙盒重跑

常驻脚本在 `runner.log` 写入 `runner ready` 后，在宿主的同一 PowerShell 窗口触发一次。

```powershell
New-Item -ItemType File -Path (Join-Path $evidence 'run-uia.trigger') -Force | Out-Null
Get-Content -LiteralPath (Join-Path $evidence 'runner.log') -Tail 8
```

看到本轮 `guest exit 0` 后，可以修改证据目录中的 `guest.ps1`，再运行同一条触发命令。调用和输出串行，同一证据目录由一个常驻脚本持有。`guest.stdout`、`guest.stderr` 和 `uia.log` 记录来宾阶段的结果。

界面脚本每次都等 MixCut 主窗口和导航控件就绪后才操作。首次运行会生成变体，再次运行会选中已存的测试变体，复查禁词拦截，并在结束时恢复有效标题。调试新版程序时，可在来宾本地副本覆盖改动的文件、核对 SHA-256，再触发下一轮。这套流程会复用当前沙盒、sidecar 和测试库。

[查看本轮四镜出片、原创口播配对及沙盒验收记录](../../docs/验收/内容生产增强-v2文案与混剪.json)
