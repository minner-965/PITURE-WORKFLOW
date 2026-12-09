# 从原机 F:\codex 补传上次上传漏掉的代码文件到本仓库。
#
# 上次上传按目录名排除了 lib、models、runtime 等文件夹，连带丢了里面的自写代码；
# WHFactory\project 的工厂权威工程也没有上传。本脚本只补这些，只复制代码和配置类文件，
# 单个文件不超过 5 MB，跳过 node_modules、.venv、site-packages，仓库里已有的文件不覆盖。
#
# 用法（在原机 PowerShell 里，仓库已 clone 到本机）：
#   先预览：  powershell -ExecutionPolicy Bypass -File .\tools\补传本地缺失文件.ps1
#   再复制：  powershell -ExecutionPolicy Bypass -File .\tools\补传本地缺失文件.ps1 -Apply
#   然后：    python tools\check_restore.py   （核对是否还缺）
#             git add -A ; git commit -m "补传原机漏传的代码" ; git push
param(
    [string]$Source = 'F:\codex',
    [string]$Repo = (Split-Path -Parent $PSScriptRoot),
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
$CodeExt = @('.py', '.mjs', '.cjs', '.js', '.ts', '.tsx', '.cs', '.xaml', '.csproj', '.ps1', '.cmd', '.bat',
             '.json', '.jsonl', '.md', '.txt', '.yaml', '.yml', '.toml', '.css', '.html', '.ico')
$SkipSegments = @('node_modules', '.venv', 'site-packages', '__pycache__', '.git', 'python_embeded')
$MaxBytes = 5MB
$Plan = New-Object System.Collections.Generic.List[object]
$Skipped = New-Object System.Collections.Generic.List[string]

function Add-File([string]$From, [string]$To, [string]$Group) {
    if (-not (Test-Path -LiteralPath $From -PathType Leaf)) { $Skipped.Add("原机没有：$From"); return }
    if (Test-Path -LiteralPath $To) { return }
    $item = Get-Item -LiteralPath $From -Force
    if ($item.Length -gt $MaxBytes) { $Skipped.Add("超过 5 MB：$From"); return }
    $Plan.Add([pscustomobject]@{ Group = $Group; From = $From; To = $To; Bytes = $item.Length })
}

# 把 $FromDir 下符合条件的文件映射到 $ToDir。$Filter 接收相对路径（用 \ 分隔），返回 $true 才收。
function Add-Tree([string]$FromDir, [string]$ToDir, [string]$Group, [switch]$Recurse, [scriptblock]$Filter) {
    if (-not (Test-Path -LiteralPath $FromDir -PathType Container)) { $Skipped.Add("原机没有：$FromDir"); return }
    $files = Get-ChildItem -LiteralPath $FromDir -File -Force -Recurse:$Recurse
    foreach ($f in $files) {
        $rel = $f.FullName.Substring($FromDir.TrimEnd('\').Length + 1)
        $segments = $rel.Split('\')
        if (@($segments | Where-Object { $SkipSegments -contains $_ }).Count) { continue }
        if ($CodeExt -notcontains $f.Extension.ToLower()) { continue }
        if ($Filter -and -not (& $Filter $rel)) { continue }
        Add-File $f.FullName (Join-Path $ToDir $rel) $Group
    }
}

$S = $Source.TrimEnd('\')
$R = $Repo.TrimEnd('\')
$Project = "$S\WHFactory\project"
$MixCut = "$Project\work\mixcut-windows-main"

# 1. 工厂权威工程：MixCut 出片和换脸排版都调用这里的 mixcut_adapter.py
Add-File "$Project\AGENTS.md" "$R\共用\WHFactory项目\AGENTS.md" '工厂权威工程'
Add-Tree "$Project\work\wanwuhui_1125" "$R\共用\WHFactory项目\work\wanwuhui_1125" '工厂权威工程' -Recurse
Add-Tree "$Project\work\migration_factory\runtime" "$R\共用\WHFactory项目\work\migration_factory\runtime" '工厂权威工程'

# 2. MixCut 桌面程序：Models 目录、图标、上游许可证。缺了编译不过
Add-Tree "$MixCut\src\MixCut\Models" "$R\混剪\MixCut源码\src\MixCut\Models" 'MixCut 源码' -Recurse
Add-File "$MixCut\src\MixCut\Resources\AppIcon.ico" "$R\混剪\MixCut源码\src\MixCut\Resources\AppIcon.ico" 'MixCut 源码'
Add-File "$MixCut\LICENSE" "$R\混剪\MixCut源码\LICENSE" 'MixCut 源码'

# 3. 科普工作台 skill 里被排除的 lib 目录
Add-Tree "$S\WechatVideo\.agents\skills" "$R\科普\WechatVideo\.agents\skills" '科普 skill 的 lib' -Recurse `
    -Filter { param($rel) @($rel.Split('\') | Where-Object { $_ -eq 'lib' }).Count -gt 0 }

# 4. 工作区 skill 里缺的文件（如 wanwuhui-science-video\scripts\series.py）
Add-Tree "$S\.agents\skills" "$R\记忆与规则\工作区skills\skills" '工作区 skill' -Recurse

# 5. 其他各线中被目录名过滤误伤的代码（lib / models / runtime / vendor 下的自写脚本）
$Lines = @(
    @("$S\矩阵制片", "$R\混剪\矩阵制片"),
    @("$S\WechatVideo", "$R\科普\WechatVideo"),
    @("$S\万物荟\WWHP", "$R\共用\万物荟WWHP"),
    @("$S\AnimateSwap工作流", "$R\换脸\AnimateSwap工作流")
)
foreach ($pair in $Lines) {
    Add-Tree $pair[0] $pair[1] '各线 lib/models/runtime 下的代码' -Recurse -Filter {
        param($rel)
        $seg = $rel.Split('\')
        # 只收落在被误排除目录名下的文件；_kit\apps、_kit\legacy、style-library 是第三方或旧环境，不收
        (@($seg | Where-Object { @('lib', 'models', 'Models', 'runtime', 'vendor') -contains $_ }).Count -gt 0) -and
        -not ($rel -match '^(_kit\\(apps|legacy|materials|installers)|.*style-library|.*voice_runtime)')
    }
}

# ---- 输出 ----
$total = ($Plan | Measure-Object Bytes -Sum).Sum
Write-Host ""
Write-Host "原机：$S"
Write-Host "仓库：$R"
Write-Host ("待补 {0} 个文件，共 {1:N1} MB" -f $Plan.Count, ($total / 1MB))
$Plan | Group-Object Group | ForEach-Object {
    Write-Host ("  {0}：{1} 个" -f $_.Name, $_.Count)
}
if ($Skipped.Count) {
    Write-Host ""
    Write-Host "跳过："
    $Skipped | ForEach-Object { Write-Host "  $_" }
}
$list = Join-Path $R '补传清单.txt'
$Plan | ForEach-Object { "{0}`t{1}`t{2}" -f $_.Group, $_.Bytes, $_.To.Substring($R.Length + 1) } |
    Set-Content -LiteralPath $list -Encoding UTF8
Write-Host ""
Write-Host "完整清单已写入 $list"

if (-not $Apply) {
    Write-Host "这是预览，没有复制。确认清单无误后加 -Apply 再运行一次。"
    exit 0
}
foreach ($p in $Plan) {
    $dir = Split-Path -Parent $p.To
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    Copy-Item -LiteralPath $p.From -Destination $p.To
}
Write-Host ("已复制 {0} 个文件。下一步运行 python tools\check_restore.py 核对。" -f $Plan.Count)
