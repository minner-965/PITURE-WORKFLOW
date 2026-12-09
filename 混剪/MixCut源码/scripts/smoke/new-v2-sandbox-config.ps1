[CmdletBinding()]param([Parameter(Mandatory)][string]$Publish,[Parameter(Mandatory)][string]$FixtureDirectory,[Parameter(Mandatory)][string]$ModelDirectory,[Parameter(Mandatory)][string]$EvidenceDirectory,[Parameter(Mandatory)][string]$Output,[string]$DotnetDirectory)
$ErrorActionPreference='Stop'
foreach($p in @($Publish,$FixtureDirectory,$ModelDirectory,$EvidenceDirectory)){if(!(Test-Path -LiteralPath $p -PathType Container)){throw "Missing directory: $p"}}
foreach($p in @((Join-Path $Publish 'MixCut.exe'),(Join-Path $Publish 'sidecar\setup.ps1'),(Join-Path $FixtureDirectory 'fixture.json'),(Join-Path $EvidenceDirectory 'guest.ps1'))){if(!(Test-Path -LiteralPath $p -PathType Leaf)){throw "Missing file: $p"}}
function X($p){[Security.SecurityElement]::Escape((Resolve-Path -LiteralPath $p).Path)}
$entries=@(@($Publish,'C:\App','true'),@($FixtureDirectory,'C:\Fixture','true'),@($ModelDirectory,'C:\Model','true'),@($EvidenceDirectory,'C:\Evidence','false'),@($PSScriptRoot,'C:\Smoke','true'))
if ($DotnetDirectory) { if (!(Test-Path -LiteralPath $DotnetDirectory -PathType Container)) { throw 'Missing .NET runtime directory' }; $entries += ,@($DotnetDirectory,'C:\Dotnet','true') }
$map=($entries | ForEach-Object {"<MappedFolder><HostFolder>$(X $_[0])</HostFolder><SandboxFolder>$($_[1])</SandboxFolder><ReadOnly>$($_[2])</ReadOnly></MappedFolder>"}) -join "`r`n"
$xml="<Configuration><Networking>Disable</Networking><VGpu>Disable</VGpu><MemoryInMB>11264</MemoryInMB><MappedFolders>$map</MappedFolders><LogonCommand><Command>powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File C:\Smoke\v2-guest-bootstrap.ps1</Command></LogonCommand></Configuration>"
[xml]$null=$xml; [IO.File]::WriteAllText([IO.Path]::GetFullPath($Output),$xml,(New-Object Text.UTF8Encoding($false)))
