[CmdletBinding()]
param([Parameter(Mandatory)][string]$Application,[string]$EvidenceDirectory = "C:\Evidence")
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$element = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]
$types = [System.Windows.Automation.ControlType]
$app = Start-Process -FilePath $Application -WorkingDirectory (Split-Path $Application) -PassThru -WindowStyle Normal
function Find-Id([string]$id) {
    $app.Refresh()
    if ($app.MainWindowHandle -eq [IntPtr]::Zero) { return $null }
    $root = $element::FromHandle($app.MainWindowHandle)
    if ($null -eq $root) { return $null }
    return $root.FindFirst($scope::Descendants, [System.Windows.Automation.PropertyCondition]::new($element::AutomationIdProperty, $id))
}
function Read-ContentStatus {
    $box = Find-Id 'ContentStatus'
    if ($null -eq $box) { return '' }
    try { return $box.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value }
    catch [System.Windows.Automation.ElementNotAvailableException] { return '' }
}
function Wait-Id([string]$id) {
    $limit = (Get-Date).AddSeconds(45)
    do { if ($app.HasExited) { throw "Application exited while waiting for $id" }; $found = Find-Id $id; if ($found) { return $found }; Start-Sleep -Milliseconds 300 } while ((Get-Date) -lt $limit)
    throw "Timed out waiting for $id"
}
try {
    $deadline=(Get-Date).AddSeconds(120)
    do {
        $skip=Find-Id 'SkipButton'
        if ($skip) { try { $skip.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke() } catch {} }
        $nav=Find-Id 'NavList'
        if ($nav) { break }
        if ($app.HasExited) { throw 'Application exited during startup' }
        Start-Sleep -Milliseconds 300
    } while ((Get-Date) -lt $deadline)
    if (!$nav) { throw 'Navigation did not appear' }
    $entry = @($nav.FindAll($scope::Descendants, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.ControlType -eq $types::ListItem -and $_.Current.Name.Contains('爆款对标') }) | Select-Object -First 1
    if (-not $entry) { throw 'Content navigation entry missing' }
    $entry.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    $null = Wait-Id 'V2Source'
    foreach ($id in @('V2Stage', 'V2Variants', 'V2Lines', 'V2SelectionSummary', 'ContentStatus', 'AutoProduce', 'AutoPublish', 'FilmMusic', 'V2PublishTitle', 'V2PublishDescription', 'V2PublishTags')) { $null = Wait-Id $id }
    $deadline = (Get-Date).AddSeconds(45)
    do { $status = Read-ContentStatus; if ($status -eq '已完成') { break }; Start-Sleep -Milliseconds 300 } while ((Get-Date) -lt $deadline)
    if ($status -ne '已完成') { throw "Content load did not complete: $status" }
    $deadline=(Get-Date).AddSeconds(60);$stageNames=@()
    do {
        $root=$element::FromHandle($app.MainWindowHandle)
        $stageNames=@($root.FindAll($scope::Descendants,[System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.ControlType -eq $types::Button } | ForEach-Object { $_.Current.Name })
        if (($stageNames | Where-Object { $_ -match '^待审 [0-9]+' }) -and ($stageNames | Where-Object { $_ -match '^新片 [0-9]+' })) { break }
        Start-Sleep -Milliseconds 300
    } while ((Get-Date) -lt $deadline)
    if (-not ($stageNames | Where-Object { $_ -match '^待审 [0-9]+' }) -or -not ($stageNames | Where-Object { $_ -match '^新片 [0-9]+' })) { throw 'Pipeline statistics were not displayed' }
    $previousName = ''
    for ($i = 0; $i -lt 2; $i++) {
        $deadline = (Get-Date).AddSeconds(45); $choices = @()
        do {
            $library = Find-Id 'Library'
            if ($library) {
                try {
                    $expand = $library.GetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern)
                    if ($expand.Current.ExpandCollapseState -ne [System.Windows.Automation.ExpandCollapseState]::Expanded) { $expand.Expand() }
                    $choices = @($library.FindAll($scope::Descendants, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.ControlType -eq $types::ListItem })
                } catch [System.Windows.Automation.ElementNotAvailableException] { $choices = @() }
            }
            if ($choices.Count -ge 2) { break }; Start-Sleep -Milliseconds 300
        } while ((Get-Date) -lt $deadline)
        if ($choices.Count -lt 2) { throw 'Need two references for multi-selection check' }
        $targetName = $choices[$i].Current.Name
        if ($i -gt 0 -and $targetName -eq $previousName) { throw 'Expected distinct references' }
        $choices[$i].GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
        $deadline = (Get-Date).AddSeconds(45); $selectedName = ''; $status = ''
        do {
            try {
                $library = Find-Id 'Library'
                if ($null -ne $library) {
                    $selected = $library.GetCurrentPattern([System.Windows.Automation.SelectionPattern]::Pattern).Current.GetSelection()
                    if ($selected.Count) { $selectedName = $selected[0].Current.Name }
                }
                $status = Read-ContentStatus
                if ($selectedName -eq $targetName -and $status -eq '已完成') { break }
            } catch [System.Windows.Automation.ElementNotAvailableException] {}
            Start-Sleep -Milliseconds 300
        } while ((Get-Date) -lt $deadline)
        if ($selectedName -ne $targetName -or $status -ne '已完成') { throw "Reference selection did not settle: $selectedName / $status" }
        $previousName = $selectedName
        $root = $element::FromHandle($app.MainWindowHandle)
        $add = @($root.FindAll($scope::Descendants, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.ControlType -eq $types::Button -and $_.Current.Name -eq '加入送阅素材' }) | Select-Object -First 1
        if (-not $add) { throw 'Add reference button missing' }
        $add.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
    }
    $deadline = (Get-Date).AddSeconds(45)
    do {
        $summary = (Find-Id 'V2SelectionSummary').Current.Name
        if ($summary -match '2 条素材') { break }
        Start-Sleep -Milliseconds 300
    } while ((Get-Date) -lt $deadline)
    if ($summary -notmatch '2 条素材') { throw "Multi-reference selection incorrect: $summary" }
    $tabs = Find-Id 'Tabs'
    $allTabs = @($tabs.FindAll($scope::Descendants, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.ControlType -eq $types::TabItem })
    if (@($allTabs | Where-Object { $_.Current.Name -in @('脚本审批','选片与素材') }).Count) { throw 'Retired tabs are visible' }
    $batch = $allTabs | Where-Object { $_.Current.Name -eq '手动操作' } | Select-Object -First 1
    if (-not $batch) { throw 'Batch tab missing' }
    $batch.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    $null = Wait-Id 'BatchItems'
    $null = Wait-Id 'V2Batches'
    $nav=Wait-Id 'NavList'
    $entry=@($nav.FindAll($scope::Descendants, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.ControlType -eq $types::ListItem -and $_.Current.Name.Contains('发布中心') }) | Select-Object -First 1
    if (-not $entry) { throw 'Publishing navigation entry missing' }
    $entry.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    $tab=Wait-Id 'ScheduleTab'; $tab.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    foreach ($id in @('WindowsBox','Gap','DailyLimitBox','AccountsPerPlatformBox','AiDouyin','AiXhs','AiChannels')) { $null=Wait-Id $id }
    function Read-Value([string]$id) { (Wait-Id $id).GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value }
    function Checked([string]$id) { (Wait-Id $id).GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern).Current.ToggleState -eq [System.Windows.Automation.ToggleState]::On }
    $deadline=(Get-Date).AddSeconds(45)
    do { $gap=Read-Value 'Gap'; $accounts=Read-Value 'AccountsPerPlatformBox'; if ($gap -eq '0' -and $accounts -eq '1') { break }; Start-Sleep -Milliseconds 300 } while ((Get-Date) -lt $deadline)
    if ($gap -ne '0' -or $accounts -ne '1' -or (Read-Value 'WindowsBox') -ne '' -or (Read-Value 'DailyLimitBox') -ne '') { throw 'Unexpected default publishing policy' }
    if (!(Checked 'AiDouyin') -or !(Checked 'AiXhs') -or !(Checked 'AiChannels')) { throw 'AI declaration switches are not all enabled' }
    Add-Type -AssemblyName System.Windows.Forms,System.Drawing
    $bounds=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bitmap=[System.Drawing.Bitmap]::new($bounds.Width,$bounds.Height)
    $graphics=[System.Drawing.Graphics]::FromImage($bitmap)
    try { $graphics.CopyFromScreen($bounds.Location,[System.Drawing.Point]::Empty,$bounds.Size); $bitmap.Save((Join-Path $EvidenceDirectory 'desktop-policy.png'),[System.Drawing.Imaging.ImageFormat]::Png) } finally { $graphics.Dispose(); $bitmap.Dispose() }
    [ordered]@{content_sources=2; manual_tab=$true; pipeline_stats=$true; publish_copy_fields=$true; policy_defaults=$true; ai_switches=3; screenshot='desktop-policy.png'} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $EvidenceDirectory 'uia-result.json') -Encoding UTF8
    Write-Output 'PASS: two references, current manual tab, pipeline statistics, publish text and policy/AI defaults.'
} finally {
    if ($app -and -not $app.HasExited) { $app.CloseMainWindow() | Out-Null; if (-not $app.WaitForExit(5000)) { $app.Kill() } }
}
