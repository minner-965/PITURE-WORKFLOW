[CmdletBinding()]
param([Parameter(Mandatory)][string]$Application, [Parameter(Mandatory)][string]$EvidenceFile)
$ErrorActionPreference='Stop'
if ($env:USERNAME -ne 'WDAGUtilityAccount') { throw 'This writes a sample brand in a disposable Windows Sandbox only.' }
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$automation=[System.Windows.Automation.AutomationElement]
$tree=[System.Windows.Automation.TreeScope]
. (Join-Path $PSScriptRoot 'publishing-uia.ps1')
function Text-Of([string]$id) {
    $el=Find-Control $id
    if ($el) { return $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value }
}
function Open-Brand {
    $nav=Wait-For {Find-Control 'NavList'} 'main navigation'
    $label=-join [char[]](0x54c1,0x724c,0x4e0e,0x5408,0x89c4)
    $entry=Wait-For { $nav.FindAll($tree::Descendants,[System.Windows.Automation.Condition]::TrueCondition) |
        Where-Object {$_.Current.ControlType -eq [System.Windows.Automation.ControlType]::ListItem -and $_.Current.Name.EndsWith($label)} |
        Select-Object -First 1 } 'brand navigation'
    $entry.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    $null=Wait-For {Text-Of 'BrandName'} 'saved brand data loaded'
}
function End-App {
    if (!$app.HasExited) { $null=$app.CloseMainWindow(); if (!$app.WaitForExit(5000)) {$app.Kill()} }
}
$exe=(Get-Item -LiteralPath $Application).FullName
$app=Start-Process $exe -WorkingDirectory ([IO.Path]::GetDirectoryName($exe)) -WindowStyle Hidden -PassThru
try {
    Open-Brand
    $sample='MixCut QA Brand'
    (Find-Control 'BrandName').GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue($sample)
    Invoke-Control (Find-Control 'SaveBrand')
    $done=-join [char[]](0x5df2,0x5b8c,0x6210)
    $null=Wait-For {(Text-Of 'Status') -eq $done} 'brand save'
    End-App
    $app=Start-Process $exe -WorkingDirectory ([IO.Path]::GetDirectoryName($exe)) -WindowStyle Hidden -PassThru
    Open-Brand
    if((Text-Of 'BrandName') -ne $sample){throw 'Brand did not survive restart'}
    $tab=Find-Control 'BrandRulesTab'
    $tab.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    $word='QaPreviewWord'
    $editor=Wait-For {Find-Control 'Dictionary'} 'dictionary editor'
    $current=Text-Of 'Dictionary'
    $editor.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue($current+[Environment]::NewLine+'block | QA | '+$word)
    (Wait-For {Find-Control 'TestCopy'} 'copy input').GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue('123'+$word)
    Invoke-Control (Find-Control 'CheckLocalCopy')
    $result=Wait-For {
        $output=Find-Control 'TestOutput'
        if($output -and $output.Current.Name.Contains($word) -and $output.Current.Name.Contains('4')){return $output.Current.Name}
    } 'local rule and source offset'
    if(!(Text-Of 'Dictionary').Contains($word)){throw 'Testing lost the unsaved dictionary edit'}
    $saved=Join-Path $env:APPDATA 'MixCut\compliance\forbidden_words.json'
    if([IO.File]::ReadAllText($saved).Contains($word)){throw 'Preview changed the saved dictionary'}
    [IO.File]::WriteAllText($EvidenceFile,([ordered]@{brandRestart=$true;offlineTest=$true;unsavedPreview=$true;displayed=$result;sampleSourceOffset=3;
        submissions=0;at=[DateTime]::UtcNow.ToString('o')}|ConvertTo-Json))
} finally {End-App}
