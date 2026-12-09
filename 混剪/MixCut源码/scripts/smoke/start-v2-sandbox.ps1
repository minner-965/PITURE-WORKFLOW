[CmdletBinding()]param([Parameter(Mandatory)][string]$Configuration,[Parameter(Mandatory)][string]$SessionRecord,[int]$TimeoutSeconds=180,[int]$GraceSeconds=15)
$ErrorActionPreference='Stop'
function SandboxProcesses { @(Get-Process WindowsSandbox,WindowsSandboxClient -ErrorAction SilentlyContinue) }
function Identity($p) { [ordered]@{id=$p.Id; name=$p.ProcessName; start=$p.StartTime.ToUniversalTime().ToString('o'); path=$p.Path} }
function WaitEmpty([int]$seconds) { $until=(Get-Date).AddSeconds($seconds); do { $found=@(SandboxProcesses); if(!$found.Count){return $true}; Start-Sleep -Seconds 2 } while((Get-Date) -lt $until); return $false }
if (!(WaitEmpty $TimeoutSeconds)) {
 if (!(Test-Path $SessionRecord)) { throw 'Unidentified Sandbox session remains; refusing to close it or start another.' }
 $record=Get-Content $SessionRecord -Raw | ConvertFrom-Json
 $live=@(SandboxProcesses)
 foreach($p in $live) {
  $match=@($record.processes | Where-Object {$_.id -eq $p.Id -and $_.name -eq $p.ProcessName -and $_.start -eq $p.StartTime.ToUniversalTime().ToString('o') -and $_.path -eq $p.Path})
  if(!$match.Count){throw "Unidentified Sandbox process $($p.Id); refusing to close it."}
 }
 foreach($p in $live) { if($p.MainWindowHandle -ne 0){[void]$p.CloseMainWindow()} }
 if (!(WaitEmpty $GraceSeconds)) {
  foreach($p in (SandboxProcesses)) {
   $match=@($record.processes | Where-Object {$_.id -eq $p.Id -and $_.name -eq $p.ProcessName -and $_.start -eq $p.StartTime.ToUniversalTime().ToString('o') -and $_.path -eq $p.Path})
   if(!$match.Count){throw "Sandbox identity changed for $($p.Id); refusing to terminate."}
   Stop-Process -Id $p.Id -Force; $p.WaitForExit()
  }
  if (!(WaitEmpty 30)){throw 'Sandbox processes did not exit.'}
 }
}
$config=(Resolve-Path -LiteralPath $Configuration).Path
$launched=Start-Process "$env:WINDIR\System32\WindowsSandbox.exe" -ArgumentList "`"$config`"" -PassThru
Start-Sleep -Seconds 5
$all=@(SandboxProcesses)
if(!@($all | Where-Object Id -eq $launched.Id).Count){throw 'Launched Sandbox exited before recording ownership.'}
[ordered]@{configuration=$config; configurationSha256=(Get-FileHash -LiteralPath $config).Hash; created=(Get-Date).ToUniversalTime().ToString('o'); processes=@($all|ForEach-Object {Identity $_})} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $SessionRecord -Encoding UTF8
Write-Host "Sandbox process $($launched.Id) recorded in $SessionRecord"


