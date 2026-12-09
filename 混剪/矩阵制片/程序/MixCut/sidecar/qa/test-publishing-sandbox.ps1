[CmdletBinding()]
param([Parameter(Mandatory)][string] $ApplicationDirectory, [switch] $PublishingCenter)
$ErrorActionPreference='Stop'
$sandbox=Join-Path $env:SystemRoot 'System32\WindowsSandbox.exe'
if (!(Test-Path -LiteralPath $sandbox)) { throw 'Windows Sandbox is unavailable on this machine.' }
$program=(Resolve-Path -LiteralPath $ApplicationDirectory).Path
if (!(Test-Path -LiteralPath (Join-Path $program 'MixCut.exe')) -or
    !(Test-Path -LiteralPath (Join-Path $program 'sidecar\dist\runtime.zip'))) { throw 'Select the complete published MixCut directory.' }
$run=[IO.Directory]::CreateDirectory((Join-Path $env:TEMP ('mixcut-sandbox-'+[guid]::NewGuid().ToString('N')))).FullName
$out=[IO.Directory]::CreateDirectory((Join-Path $run 'evidence')).FullName
$appXml=[Security.SecurityElement]::Escape($program)
$scriptsXml=[Security.SecurityElement]::Escape($PSScriptRoot)
$outXml=[Security.SecurityElement]::Escape($out)
$guest=@'
try {
    & C:\SmokeTools\smoke-publishing-settings.ps1 -Application C:\MixCut\App\MixCut.exe -RequireEmptyProfile -EvidenceFile C:\SmokeResults\ui.json
    if (Test-Path -LiteralPath 'C:\SmokeResults\test-center') {
        & C:\SmokeTools\smoke-publishing-center.ps1 -Application C:\MixCut\App\MixCut.exe -EvidenceFile C:\SmokeResults\center.json
    }
}
catch {
    [IO.File]::WriteAllText('C:\SmokeResults\failure.txt',$_.Exception.Message)
}
'@
$encoded=[Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($guest))
if ($PublishingCenter) { [IO.File]::WriteAllText((Join-Path $out 'test-center'),'1') }
$required=if($PublishingCenter){'center.json'}else{'ui.json'}
$config=@"
<Configuration>
  <Networking>Disable</Networking>
  <VGpu>Disable</VGpu>
  <MappedFolders>
    <MappedFolder><HostFolder>$appXml</HostFolder><SandboxFolder>C:\MixCut\App</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder>
    <MappedFolder><HostFolder>$scriptsXml</HostFolder><SandboxFolder>C:\SmokeTools</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder>
    <MappedFolder><HostFolder>$outXml</HostFolder><SandboxFolder>C:\SmokeResults</SandboxFolder><ReadOnly>false</ReadOnly></MappedFolder>
  </MappedFolders>
  <LogonCommand><Command>powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -EncodedCommand $encoded</Command></LogonCommand>
</Configuration>
"@
$wsb=Join-Path $run 'publishing.wsb'
[IO.File]::WriteAllText($wsb,$config)
$session=Start-Process -FilePath $sandbox -ArgumentList ('"'+$wsb+'"') -WindowStyle Hidden -PassThru
Write-Output "Waiting for guest evidence in $out"
$deadline=[DateTime]::UtcNow.AddMinutes(15)
do {
    Start-Sleep -Seconds 2
    foreach ($result in @('failure.txt',$required)) {
        $path=Join-Path $out $result
        if ([IO.File]::Exists($path)) {
            $body=[IO.File]::ReadAllText($path)
            if (!$body) {continue}
            if ($result -eq 'failure.txt') {throw $body}
            $report=$body | ConvertFrom-Json
            if ($PublishingCenter) {
                if ($report.confirmed -ne 30 -or !$report.verifiedQuotaGapAndBatch -or $report.runnerStarted -ne 0 -or
                    $report.validMp4Inputs -ne 15 -or $report.runnerProbe.status -ne 'failed' -or $report.runnerProbe.realPlatformSubmissions -ne 0 -or
                    $report.folderIntake.scheduledDrafts -ne 4 -or $report.folderIntake.confirmed -ne 0 -or
                    $report.folderIntake.uiActionsForFolderIntake -ne 0 -or !$report.realUnsignedCheck -or !$report.browserEvents.actualPngOnFailure -or
                    $report.browserEvents.manualSmsEvents -ne 1 -or $report.browserEvents.nativeButtonClicks -ne 1 -or
                    !$report.browserEvents.simulatedSessionReplacementVerified) {throw 'Incomplete publishing center evidence'}
            } elseif (!$report.emptyProfile -or !$report.generation -or !$report.chromium) {throw 'Incomplete sandbox evidence'}
            Write-Output $body
            return
        }
    }
} while ([DateTime]::UtcNow -lt $deadline)
throw "No guest evidence received. Inspect $out and the Windows Sandbox window."
