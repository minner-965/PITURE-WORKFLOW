[CmdletBinding()]
param(
  [string]$BundleRoot = (Join-Path $PSScriptRoot "../../../.."),
  [ValidateSet("prepare","verify","start","status","stop","speak","desktop")]
  [string]$Action = "prepare",
  [int]$Port = 43917,
  [ValidateSet("zhenzhen","yangping")][string]$Voice,
  [string]$TextFile,
  [string]$Output
)
$ErrorActionPreference = "Stop"
$bundle = (Resolve-Path -LiteralPath $BundleRoot).Path
$python = "F:/codex/万物荟/WWHP/tools/python/python.exe"
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw "Missing authoritative factory Python runtime." }
$parameters = @("-I","-X","utf8",(Join-Path $PSScriptRoot "portable_voice.py"),$Action,"--root",$bundle,"--port",$Port)
if ($Voice) { $parameters += @("--voice",$Voice) }
if ($TextFile) { $parameters += @("--text-file",$TextFile) }
if ($Output) { $parameters += @("--output",$Output) }
& $python @parameters
exit $LASTEXITCODE
