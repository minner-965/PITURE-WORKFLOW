[CmdletBinding()]
param([Parameter(Mandatory)][string]$Application)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$element = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]
$types = [System.Windows.Automation.ControlType]
$app = Start-Process -FilePath $Application -WorkingDirectory (Split-Path $Application) -PassThru -WindowStyle Hidden
function Find-Id([string]$id) {
    $app.Refresh()
    if ($app.MainWindowHandle -eq [IntPtr]::Zero) { return $null }
    $root = $element::FromHandle($app.MainWindowHandle)
    return $root.FindFirst($scope::Descendants, [System.Windows.Automation.PropertyCondition]::new($element::AutomationIdProperty, $id))
}
function Wait-Id([string]$id) {
    $limit = (Get-Date).AddSeconds(45)
    do { if ($app.HasExited) { throw "Application exited while waiting for $id" }; $found = Find-Id $id; if ($found) { return $found }; Start-Sleep -Milliseconds 300 } while ((Get-Date) -lt $limit)
    throw "Timed out waiting for $id"
}
try {
    $nav = Wait-Id 'NavList'
    $entry = @($nav.FindAll($scope::Descendants, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.ControlType -eq $types::ListItem -and $_.Current.Name.Contains('爆款对标') }) | Select-Object -First 1
    if (-not $entry) { throw 'Content navigation entry missing' }
    $entry.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    $null = Wait-Id 'V2Source'
    foreach ($id in @('V2Stage', 'V2Variants', 'V2Lines', 'V2SelectionSummary', 'ContentStatus')) { $null = Wait-Id $id }
    $deadline = (Get-Date).AddSeconds(45)
    do { $status = (Find-Id 'ContentStatus').GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value; if ($status -eq '已完成') { break }; Start-Sleep -Milliseconds 300 } while ((Get-Date) -lt $deadline)
    if ($status -ne '已完成') { throw "Content load did not complete: $status" }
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
                $selected = $library.GetCurrentPattern([System.Windows.Automation.SelectionPattern]::Pattern).Current.GetSelection()
                if ($selected.Count) { $selectedName = $selected[0].Current.Name }
                $status = (Find-Id 'ContentStatus').GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value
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
    $summary = (Find-Id 'V2SelectionSummary').Current.Name
    if ($summary -notmatch '2 条素材') { throw "Multi-reference selection incorrect: $summary" }
    $tabs = Find-Id 'Tabs'
    $allTabs = @($tabs.FindAll($scope::Descendants, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.ControlType -eq $types::TabItem })
    if (@($allTabs | Where-Object { $_.Current.Name -in @('脚本审批','选片与素材') }).Count) { throw 'Retired tabs are visible' }
    $batch = $allTabs | Where-Object { $_.Current.Name -eq '文案批次' } | Select-Object -First 1
    if (-not $batch) { throw 'Batch tab missing' }
    $batch.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    $null = Wait-Id 'BatchItems'
    $null = Wait-Id 'V2Batches'
    Write-Output 'PASS: content editor and batch controls opened; no writes or rendering performed.'
} finally {
    if ($app -and -not $app.HasExited) { $app.CloseMainWindow() | Out-Null; if (-not $app.WaitForExit(5000)) { $app.Kill() } }
}
