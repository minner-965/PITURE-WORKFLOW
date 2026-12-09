$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$work = $PSScriptRoot
$rows = Get-Content -LiteralPath (Join-Path $work 'scripts.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voice.SelectVoice('Microsoft Huihui Desktop')
$voice.Rate = 0
$format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
function Measure-Reading([string]$copy) {
    $audioStream = New-Object IO.MemoryStream
    try {
        $voice.SetOutputToAudioStream($audioStream, $format)
        $voice.Speak($copy)
        $voice.SetOutputToNull()
        return [Math]::Round($audioStream.Length / $format.AverageBytesPerSecond, 3)
    } finally {
        $audioStream.Dispose()
    }
}
$timings = foreach ($row in $rows) {
    $sec = Measure-Reading ($row.blocks -join '')
    $parts = @($row.blocks | ForEach-Object { Measure-Reading $_ })
    [PSCustomObject]@{id=$row.id; duration=$sec; blocks=$parts; voice=$voice.Voice.Name; rate=$voice.Rate}
}
$timings | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $work 'timing.json') -Encoding UTF8
$timings | Select-Object id,duration | Format-Table -AutoSize
$voice.Dispose()
