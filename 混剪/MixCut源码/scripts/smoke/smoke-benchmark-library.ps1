[CmdletBinding()] param(
    [Parameter(Mandatory)][string]$Application,
    [Parameter(Mandatory)][string]$SampleFolder,
    [Parameter(Mandatory)][string]$EvidenceFile
)
$ErrorActionPreference = 'Stop'
if (!$env:MIXCUT_CONTENT_DATA -or (Test-Path (Join-Path $env:MIXCUT_CONTENT_DATA 'content.sqlite3'))) {
    throw 'Use a new, isolated benchmark data directory for this test.'
}
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$automation = [System.Windows.Automation.AutomationElement]
$tree = [System.Windows.Automation.TreeScope]
. (Join-Path $PSScriptRoot 'publishing-uia.ps1')
$inbox = New-Item -ItemType Directory -Path (Join-Path $env:MIXCUT_CONTENT_DATA 'benchmark_inbox') -Force
Get-ChildItem -LiteralPath $SampleFolder -File | Copy-Item -Destination $inbox.FullName
$expected = @(Get-ChildItem -LiteralPath $SampleFolder -Filter '*.mp4').Count
if ($expected -ne 3) {throw 'Supply exactly three test movies.'}
function Control([string]$name) {
    $condition = New-Object System.Windows.Automation.PropertyCondition($automation::AutomationIdProperty,$name)
    $root = $automation::FromHandle($app.MainWindowHandle)
    if ($root) { return $root.FindFirst($tree::Descendants,$condition) }
}
function Value-Of($id) {
    $el = Control $id
    if ($el) {return $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value}
}
function Log-Step($message) {
    [IO.File]::AppendAllText($EvidenceFile+'.log',([DateTime]::UtcNow.ToString('o')+' '+$message+[Environment]::NewLine))
}
function Open-Library {
    $nav = Wait-For {Find-Control 'NavList'} 'main window'
    $entry = $nav.FindAll($tree::Descendants,[System.Windows.Automation.Condition]::TrueCondition) |
        Where-Object {$_.Current.ControlType -eq [System.Windows.Automation.ControlType]::ListItem -and $_.Current.Name.Contains('爆款对标')} |
        Select-Object -First 1
    $entry.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    $null = Wait-For {(Value-Of 'Status') -eq '已完成' -and (Control 'ImportBenchmarkInbox')} 'benchmark library loaded' 80
}
function Select-Tab($id) {
    (Control $id).GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
}
function Stop-TestApp {
    if (!$app.HasExited) {
        [void]$app.CloseMainWindow()
        if (!$app.WaitForExit(6000)) {$app.Kill()}
    }
}
$app = Start-Process $Application -WorkingDirectory (Split-Path $Application) -PassThru
try {
    Open-Library
    Log-Step 'library loaded; importing three real videos'
    Invoke-Control (Control 'ImportBenchmarkInbox')
    $last = ''
    $outcomes = Wait-For {
        $current = Value-Of 'Status'
        if ($current -and $current -ne $script:last) { Log-Step $current; $script:last = $current }
        $value = Value-Of 'ImportResults'
        if ($value -and $value.Contains('mp4') -and (Control 'ImportBenchmarkInbox').Current.IsEnabled) {return $value}
    } 'three imports and analysis' 2700
    if ([regex]::Matches($outcomes,'已导入并生成模板').Count -ne $expected) {throw "Incomplete analysis: $outcomes"}
    Invoke-Control (Control 'ImportBenchmarkInbox')
    $duplicates = Wait-For { $value=Value-Of 'ImportResults'; if ($value -and [regex]::Matches($value,'内容已存在').Count -eq $expected) {return $value} } 'duplicate imports'
    Select-Tab 'StructureTab'
    $name = Wait-For {Value-Of 'TemplateName'} 'template detail'
    $hook = (Control 'HookEnd').GetCurrentPattern([System.Windows.Automation.RangeValuePattern]::Pattern)
    $before = $hook.Current.Value
    $hook.SetValue($before * .83)
    $after = $hook.Current.Value
    if ([math]::Abs($before-$after) -lt .00001) {throw 'Timeline did not change'}
    $edited = $name + '（分段复核）'
    (Control 'TemplateName').GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue($edited)
    $original = Value-Of 'Original'
    if (!$original.Contains('钩子') -or !$original.Contains('结尾')) {throw 'Source timeline missing'}
    Invoke-Control (Control 'SaveBenchmarkTemplate')
    $null = Wait-For { $info=Control 'ReferenceInfo'; if ((Value-Of 'Status') -eq '已完成' -and (Control 'SaveBenchmarkTemplate').Current.IsEnabled) {return $true} } 'save correction'
    Stop-TestApp
    $app = Start-Process $Application -WorkingDirectory (Split-Path $Application) -PassThru
    Open-Library
    Select-Tab 'StructureTab'
    $null = Wait-For {(Value-Of 'TemplateName') -eq $edited} 'persisted correction'
    $reopened = (Control 'HookEnd').GetCurrentPattern([System.Windows.Automation.RangeValuePattern]::Pattern).Current.Value
    if ([math]::Abs($reopened-$after) -gt .001) {throw 'Corrected time did not survive restart'}
    [IO.File]::WriteAllText($EvidenceFile,([ordered]@{imports=$outcomes;duplicates=$duplicates;before=$before;after=$reopened;
        templateBefore=$name;templateAfter=$edited;original=$original;restart=$true;at=[DateTime]::UtcNow.ToString('o')} | ConvertTo-Json))
} finally {Stop-TestApp}

