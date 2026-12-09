param([string]$Account, [long]$Handle, [string]$OutFile, [string[]]$TextLines)
$ErrorActionPreference='Stop'
if ($Account -notin '检验检疫与跨境电商','跨境白皮书') { throw 'Unknown account' }
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$el=[Windows.Automation.AutomationElement]
$tree=[Windows.Automation.TreeScope]
$lines=$TextLines
if(!$lines){
  $window=$el::FromHandle([IntPtr]$Handle)
  $name=[Windows.Automation.PropertyCondition]::new($el::NameProperty,$Account)
  $type=[Windows.Automation.PropertyCondition]::new($el::ControlTypeProperty,[Windows.Automation.ControlType]::Document)
  $doc=$window.FindFirst($tree::Descendants,[Windows.Automation.AndCondition]::new($type,$name))
  if(!$doc){throw 'Specified public profile not in current window'}
  $typeText=[Windows.Automation.PropertyCondition]::new($el::ControlTypeProperty,[Windows.Automation.ControlType]::Text)
  $elements=$doc.FindAll($tree::Descendants,$typeText)
  $lines=@($elements | ForEach-Object {$_.Current.Name})
}
$items=[Collections.Generic.List[object]]::new(); $date=''
for ($i=0;$i -lt $lines.Count-1;$i++){
  if ($lines[$i] -match '^(今天|昨天|星期.|周.|(\d{4}年)?\d{1,2}月\d{1,2}日)$'){ $date=$lines[$i] }
  if ($lines[$i+1] -match '^(閱讀|阅读)' -and $lines[$i] -notmatch '^(閱讀|阅读)' -and $lines[$i]){ $items.Add([pscustomobject]@{date=$date;title=$lines[$i]}) }
}
$target=if($OutFile){$OutFile}else{Join-Path $PSScriptRoot "$Account-历史页.json"}
if($items.Count -gt 0){
  $staged=$target+'.pending'
  ConvertTo-Json -InputObject $items -Depth 3 | Set-Content -LiteralPath $staged -Encoding utf8
  [IO.File]::Move($staged,$target,$true)
}
[pscustomobject]@{count=$items.Count;textElements=$lines.Count;tail=$lines[-1];oldest=$items[-1]} | ConvertTo-Json -Compress
