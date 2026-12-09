[CmdletBinding(DefaultParameterSetName='Launch')]
param(
    [Parameter(Mandatory, ParameterSetName='Launch')][string] $Application,
    [Parameter(Mandatory, ParameterSetName='Attach')][int] $ApplicationProcessId,
    [switch] $RequireEmptyProfile,
    [string] $EvidenceFile
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$automation = [System.Windows.Automation.AutomationElement]
$tree = [System.Windows.Automation.TreeScope]
$active = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'MixCut\sidecar\current.txt'
$fresh = ![IO.File]::Exists($active)
if ($RequireEmptyProfile -and !$fresh) { throw 'Expected an empty publishing profile.' }
$started = $PSCmdlet.ParameterSetName -eq 'Launch'
if ($started) {
    $exe = (Get-Item -LiteralPath $Application).FullName
    $app = Start-Process -FilePath $exe -WorkingDirectory ([IO.Path]::GetDirectoryName($exe)) -WindowStyle Hidden -PassThru
} else {
    $app = Get-Process -Id $ApplicationProcessId
}

. (Join-Path $PSScriptRoot 'publishing-uia.ps1')

function Wait-Ready {
    $null = Wait-For { $button=Find-Control 'InstallButton'; $button -and $button.Current.IsEnabled } 'component operation' 600
}

try {
    $button = Wait-For {
        $skip = Find-Control 'SkipButton'
        if ($skip -and $started -and $RequireEmptyProfile) { Invoke-Control $skip; return }
        $shortcut = Find-Control 'OpenSettingsButton'
        if ($shortcut -and $shortcut.Current.IsEnabled) { return $shortcut }
        $settings = Find-Control 'SettingsButton'
        if ($settings -and $settings.Current.IsEnabled) { return $settings }
    } 'settings button'
    Invoke-Control $button
    $tab = Wait-For { Find-Control 'PublishingTab' } 'publishing tab'
    $tab.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    Wait-Ready
    $initial = (Find-Control 'Summary').Current.Name
    Invoke-Control (Find-Control 'InstallButton')
    $null = Wait-For { $cancel=Find-Control 'CancelButton'; $cancel -and $cancel.Current.IsEnabled } 'installation started'
    Wait-Ready
    if (![IO.File]::Exists($active)) {
        $log=Find-Control 'LogOutput'
        throw $log.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value
    }
    $generation = [IO.File]::ReadAllText($active).Trim()
    $installed = (Find-Control 'Summary').Current.Name
    Invoke-Control (Find-Control 'CheckButton')
    $null = Wait-For { $cancel=Find-Control 'CancelButton'; $cancel -and $cancel.Current.IsEnabled } 'check started'
    Wait-Ready
    $python = (Find-Control 'PythonResult').Current.Name
    $sau = (Find-Control 'SauResult').Current.Name
    $chromium = (Find-Control 'BrowserResult').Current.Name
    if ($python -notmatch '3\.12\.' -or $sau -notmatch '0012d2c355f88f683cc38dde2a2db209e14091bc' -or
        $chromium -notmatch 'Patchright 1\.58\.2' -or $installed -ne (Find-Control 'Summary').Current.Name) {
        throw "Incomplete checks: $python / $sau / $chromium"
    }
    $evidence = [ordered]@{ timestamp=(Get-Date).ToUniversalTime().ToString('o'); computer=$env:COMPUTERNAME;
        windows=[Environment]::OSVersion.VersionString; emptyProfile=$fresh; initial=$initial; summary=$installed;
        generation=$generation; python=$python; sau=$sau; chromium=$chromium }
    $json=$evidence | ConvertTo-Json
    if ($EvidenceFile) { [IO.File]::WriteAllText([IO.Path]::GetFullPath($EvidenceFile),$json) }
    $json
}
finally {
    if ($started -and !$app.HasExited) {
        $main=$automation::FromHandle($app.MainWindowHandle)
        $dialogs=New-Object System.Windows.Automation.PropertyCondition($automation::ControlTypeProperty,[System.Windows.Automation.ControlType]::Window)
        foreach ($dialog in $main.FindAll($tree::Children,$dialogs)) {
            try { $dialog.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close() } catch {}
        }
        $null=$app.CloseMainWindow()
        if (!$app.WaitForExit(4000)) { $app.Kill() }
    }
}
