[CmdletBinding()]param([Parameter(Mandatory)][string]$EvidenceDirectory,[Parameter(Mandatory)][string]$GuestScript,[Parameter(Mandatory)][string]$DataRoot,[Parameter(Mandatory)][string]$ContentData,[Parameter(Mandatory)][string]$ModelDirectory,[Parameter(Mandatory)][string]$BinDirectory)
$ErrorActionPreference='Stop'
foreach($p in @($EvidenceDirectory,$GuestScript,$DataRoot,$ContentData,$ModelDirectory,$BinDirectory)){if(!(Test-Path -LiteralPath $p)){throw "Missing required isolated path: $p"}}
$env:MIXCUT_DATA_ROOT=$DataRoot; $env:MIXCUT_CONTENT_DATA=$ContentData; $env:MIXCUT_CONTENT_LOCAL_MODEL_DIR=$ModelDirectory; $env:PATH="$EvidenceDirectory;$BinDirectory;"+$env:PATH
$key=[Convert]::ToBase64String([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes(([IO.Path]::GetFullPath($EvidenceDirectory)).ToLowerInvariant()))).Replace('/','_').Replace('+','-').TrimEnd('=')
$mutex=New-Object Threading.Mutex($false,('Local\MixCutV2Uat-'+$key))
if(!$mutex.WaitOne(0)){throw 'A runner already owns this evidence directory'} 
$log=Join-Path $EvidenceDirectory 'runner.log'; $trigger=Join-Path $EvidenceDirectory 'run-uia.trigger'
Add-Content $log ((Get-Date -Format o)+' runner ready; isolated data retained')
try { while($true){if(Test-Path -LiteralPath $trigger){Remove-Item -LiteralPath $trigger; Add-Content $log ((Get-Date -Format o)+' guest stage starting'); $p=Start-Process powershell.exe -ArgumentList @('-NoProfile','-STA','-ExecutionPolicy','Bypass','-File',('"'+$GuestScript+'"')) -PassThru -Wait -WindowStyle Hidden -RedirectStandardOutput (Join-Path $EvidenceDirectory 'guest.stdout') -RedirectStandardError (Join-Path $EvidenceDirectory 'guest.stderr'); Add-Content $log ((Get-Date -Format o)+' guest exit '+$p.ExitCode)}; Start-Sleep -Milliseconds 500}

} finally { $mutex.ReleaseMutex(); $mutex.Dispose() }

