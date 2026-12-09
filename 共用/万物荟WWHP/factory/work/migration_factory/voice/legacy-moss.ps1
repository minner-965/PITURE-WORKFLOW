[CmdletBinding()]
param([string]$BundleRoot=(Join-Path $PSScriptRoot "../../../.."))
$ErrorActionPreference="Stop"
$bundle=(Resolve-Path -LiteralPath $BundleRoot).Path
$python=Join-Path $bundle "voice-assets/roaming/VoiceStudio/runtime/.python/cpython-3.11.16-windows-x86_64-none/python.exe"
& $python -I -X utf8 (Join-Path $PSScriptRoot "legacy_moss.py") $bundle
exit $LASTEXITCODE
