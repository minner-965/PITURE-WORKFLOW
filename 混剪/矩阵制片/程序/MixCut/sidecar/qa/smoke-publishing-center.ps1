[CmdletBinding()]
param([Parameter(Mandatory)][string] $Application,[Parameter(Mandatory)][string] $EvidenceFile,[switch] $DouyinChannels)
$ErrorActionPreference='Stop'
$secondControl=if($DouyinChannels){'Channels'}else{'Xhs'}
$env:MIXCUT_QA_SECOND_PLATFORM=if($DouyinChannels){'channels'}else{'xiaohongshu'}
if ($env:USERNAME -ne 'WDAGUtilityAccount') { throw 'This fixture is for a disconnected disposable Windows Sandbox only.' }
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$automation=[System.Windows.Automation.AutomationElement]
$tree=[System.Windows.Automation.TreeScope]
. (Join-Path $PSScriptRoot 'publishing-uia.ps1')
$root=Join-Path $env:LOCALAPPDATA 'MixCut\sidecar'
$generation=[IO.File]::ReadAllText((Join-Path $root 'current.txt')).Trim()
$python=Join-Path $root "releases\$generation\venv\Scripts\python.exe"
$fixture=Join-Path $PSScriptRoot 'publishing-fixture.py'
function Read-State([string]$Mode='state') {
    $raw=& $python -I -B $fixture $Mode
    if ($LASTEXITCODE -ne 0) { throw "Guest fixture failed: $Mode" }
    return ($raw | ConvertFrom-Json)
}
function Set-Box([string]$Id,[string]$Value) {
    $control=Wait-For {Find-Control $Id} $Id
    $control.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue($Value)
}
function Click-Id([string]$Id) { Invoke-Control (Wait-For {Find-Control $Id} $Id) }
function Select-Tab([string]$Id) {
    $tab=Wait-For {Find-Control $Id} $Id
    $tab.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
}
function Log-Step([string]$Message) { [IO.File]::AppendAllText((Join-Path ([IO.Path]::GetDirectoryName($EvidenceFile)) 'steps.txt'),$Message+[Environment]::NewLine) }
$exe=(Get-Item -LiteralPath $Application).FullName
$folder=[IO.Directory]::CreateDirectory((Join-Path $env:TEMP ('films-'+[guid]::NewGuid().ToString('N')))).FullName
$ffmpeg=Join-Path ([IO.Path]::GetDirectoryName($exe)) 'bin\ffmpeg.exe'
$pattern=Join-Path $folder '%02d.mp4'
& $ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc2=size=96x160:rate=10 -t 18 -c:v libx264 -pix_fmt yuv420p -g 10 -sc_threshold 0 -f segment -segment_time 1 -segment_start_number 1 -reset_timestamps 1 $pattern
if ($LASTEXITCODE -ne 0) { throw 'Guest MP4 creation failed.' }
$env:MIXCUT_MATRIX_WORKSPACE=Join-Path $folder 'workspace'
$null=Read-State 'prepare-inbox'
$app=Start-Process -FilePath $exe -WorkingDirectory ([IO.Path]::GetDirectoryName($exe)) -WindowStyle Hidden -PassThru
try {
    Log-Step 'Opening publishing center'
    $nav=Wait-For {Find-Control 'NavList'} 'navigation'
    $label=-join [char[]](0x53d1,0x5e03,0x4e2d,0x5fc3)
    $entry=Wait-For { $nav.FindAll($tree::Descendants,[System.Windows.Automation.Condition]::TrueCondition) |
        Where-Object {$_.Current.ControlType -eq [System.Windows.Automation.ControlType]::ListItem -and $_.Current.Name.EndsWith($label)} | Select-Object -First 1 } 'publishing center'
    $entry.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    Click-Id 'AddAccountButton'
    Set-Box 'AccountName' 'Sandbox-Login'; Click-Id 'SaveAccountButton'
    $null=Wait-For {(Read-State).accounts -eq 1} 'saved account'
    Click-Id 'CheckAccountsButton'
    $null=Wait-For {(Read-State).realUnsignedCheck} 'unsigned account check'
    Log-Step 'Verified an unsigned account via the shipped sidecar; seeding isolated scheduling fixtures'
    $null=Read-State 'seed'
    Select-Tab 'TaskTab'; Click-Id 'ImportTasksButton'
    Set-Box 'Folder' $folder; Set-Box 'BatchName' 'Sandbox-template'
    foreach($id in 'Douyin',$secondControl) {
        $box=Wait-For {Find-Control $id} $id
        $box.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern).Toggle()
    }
    Click-Id 'ImportButton'
    $null=Wait-For {(Read-State).drafts -eq 30} '30 drafts'
    Log-Step 'Imported 15 real MP4 files for two platforms as 30 drafts'
    Select-Tab 'ScheduleTab'
    $slot=(Get-Date).AddHours(2).ToString('HH:mm')
    Set-Box 'WindowsBox' ($slot+'-'+$slot)
    Click-Id 'PlanAllButton'
    $null=Wait-For {(Read-State).planned -eq 30} '30 scheduled drafts'
    Log-Step 'Scheduled all 30 tasks and verified they were still drafts'
    $null=Read-State 'block-draft'
    Click-Id 'ConfirmRangeButton'; Click-Id 'ConfirmButton'
    $needle=-join [char[]](0x7b2c,0x4e00)
    $feedback=Wait-For {
        $box=Find-Control 'Feedback'
        if($box){$msg=$box.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value
            if($msg.Contains($needle)){return $msg}}
    } 'blocked title feedback'
    $null=Read-State 'restore-draft'
    Click-Id 'ConfirmRangeButton'; Click-Id 'ConfirmButton'
    $null=Wait-For {(Read-State).confirmed -eq 30} '30 confirmed tasks'
    $report=Read-State 'audit'
    $report | Add-Member NoteProperty blockedBatchKeptAll30Drafts $true
    $null=Read-State 'make-one-due'
    $null=Wait-For {(Read-State).failed -eq 1} 'runner to catch the due unsigned account' 75
    $report | Add-Member NoteProperty runnerProbe (Read-State 'verify-runner')
    Log-Step 'The real worker picked up the due task and stopped before uploading because its test account had no session'
    $null=Read-State 'deliver-inbox'
    $null=Wait-For {(Read-State).autoScheduled -eq 4} 'background folder intake and automatic planning' 95
    $report | Add-Member NoteProperty folderIntake (Read-State 'audit-inbox')
    Log-Step 'New files in the two output folders became four scheduled drafts without UI input'
    $browserTest=& $python -I -B (Join-Path $PSScriptRoot 'test-publishing-events.py')
    if ($LASTEXITCODE -ne 0) { throw 'The real offline browser event test failed.' }
    $report | Add-Member NoteProperty browserEvents ($browserTest | ConvertFrom-Json)
    [IO.File]::WriteAllText($EvidenceFile,($report | ConvertTo-Json -Depth 5))
}
catch {
    $errorMessage=$_.Exception.Message
    $detail=Find-Control 'Feedback'
    if($detail) { $errorMessage+=' '+$detail.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value }
    throw $errorMessage
}
finally {
    if(!$app.HasExited) { $null=$app.CloseMainWindow(); if(!$app.WaitForExit(4000)){$app.Kill()} }
}
