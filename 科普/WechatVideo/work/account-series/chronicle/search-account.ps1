param([long]$Handle,[string]$Account,[string]$Title)
$ErrorActionPreference='Stop'
if($Account -notin '检验检疫与跨境电商','跨境白皮书'){throw 'Unknown publisher'}
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$u=[Windows.Automation.AutomationElement]
$s=[Windows.Automation.TreeScope]
$types=[Windows.Automation.ControlType]
function Prop($property,$value){[Windows.Automation.PropertyCondition]::new($property,$value)}
function FindDoc($root,$name){$root.FindFirst($s::Descendants,[Windows.Automation.AndCondition]::new((Prop $u::ControlTypeProperty $types::Document),(Prop $u::NameProperty $name)))}
$win=$u::FromHandle([IntPtr]$Handle)
$doc=FindDoc $win $Account
if(!$doc){throw 'Publisher profile is not open'}
$trigger=$doc.FindFirst($s::Descendants,(Prop $u::ClassNameProperty 'icon__search'))
$trigger.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
for($attempt=0;$attempt -lt 16;$attempt++){Start-Sleep -Milliseconds 250;$sheet=FindDoc $win '搜一搜';if($sheet){break}}
if(!$sheet -or !$sheet.FindFirst($s::Descendants,(Prop $u::NameProperty "搜索「$Account」的内容"))){throw 'Search is not scoped to publisher'}
$box=$sheet.FindFirst($s::Descendants,(Prop $u::ControlTypeProperty $types::Edit))
$box.SetFocus()
$value=$box.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern)
$value.SetValue($Title)
Start-Sleep -Milliseconds 200
if($value.Current.Value -ne $Title){throw 'Public article title was not set'}
# Only submit within this active, publisher-scoped public search field.
Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class PublicArticleFocus { [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow(); }'
$focus=$u::FocusedElement
if([PublicArticleFocus]::GetForegroundWindow().ToInt64() -eq $Handle -and $focus -and [Windows.Automation.Automation]::Compare($focus,$box)){
  Add-Type -AssemblyName System.Windows.Forms
  [Windows.Forms.SendKeys]::SendWait('{ENTER}')
  Write-Output 'Submitted within the public account search field'
}else{
  Write-Output ('Designated public window active: '+([PublicArticleFocus]::GetForegroundWindow().ToInt64() -eq $Handle)+'; field focus: '+$box.Current.HasKeyboardFocus)
}
Start-Sleep -Seconds 3
foreach($e in $win.FindAll($s::Descendants,(Prop $u::ControlTypeProperty $types::Document))){
  if($e.Current.Name -match '搜|检验检疫|跨境白皮书'){Write-Output ('Public view '+$e.Current.Name)}
  $hit=$e.FindFirst($s::Descendants,(Prop $u::NameProperty $Title))
  if($hit){Write-Output ('Exact-title element '+$hit.Current.ControlType.ProgrammaticName)}
}
