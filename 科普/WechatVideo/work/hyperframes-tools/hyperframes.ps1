# Run the HyperFrames CLI installed in this workspace.
. (Join-Path $PSScriptRoot '../project-tools.ps1')
$env:HYPERFRAMES_FFMPEG_PATH = Join-Path $PSScriptRoot 'ffmpeg/bin/ffmpeg.exe'
$env:HYPERFRAMES_FFPROBE_PATH = Join-Path $PSScriptRoot 'ffmpeg/bin/ffprobe.exe'
if (!$env:HYPERFRAMES_BROWSER_PATH) { $env:HYPERFRAMES_BROWSER_PATH = 'C:/Program Files/Google/Chrome/Application/chrome.exe' }
$env:HYPERFRAMES_NO_TELEMETRY = '1'
$cli = Join-Path $PSScriptRoot 'runtime/node_modules/hyperframes/bin/hyperframes.mjs'
& node $cli @args
exit $LASTEXITCODE
