param([Parameter(Mandatory)][long]$Handle,[Parameter(Mandatory)][string]$Account,[string]$Title,[switch]$All)
$ErrorActionPreference='Stop'
if($Account -notin '检验检疫与跨境电商','跨境白皮书'){throw 'Unknown publication'}
if(!$All -and !$Title){throw 'Choose the complete history or an exact public title'}
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$u=[Windows.Automation.AutomationElement]
$s=[Windows.Automation.TreeScope]
$w=$u::FromHandle([IntPtr]$Handle)
function Named($name){[Windows.Automation.PropertyCondition]::new($u::NameProperty,$name)}
$docType=[Windows.Automation.PropertyCondition]::new($u::ControlTypeProperty,[Windows.Automation.ControlType]::Document)
$textType=[Windows.Automation.PropertyCondition]::new($u::ControlTypeProperty,[Windows.Automation.ControlType]::Text)
$unchanged=0
$previous=-1
$checkpoint=Join-Path $PSScriptRoot ($Account+'-目录进度.json')
$checkpointNodes=0
if($All -and (Test-Path -LiteralPath $checkpoint)){
    $checkpointNodes=@(Get-Content -LiteralPath $checkpoint -Encoding utf8 -Raw | ConvertFrom-Json).Count
}
for($page=1; ;$page++){
    $doc=$w.FindFirst($s::Descendants,[Windows.Automation.AndCondition]::new($docType,(Named $Account)))
    if(!$doc){throw 'The dedicated public profile was closed or navigated elsewhere'}
    $lines=$doc.FindAll($s::Descendants,$textType)
    $names=@($lines|ForEach-Object {$_.Current.Name})
    if($names -match '访问过于频繁|环境异常|完成验证|请进行安全验证|操作频繁'){throw 'Platform verification or rate limit, stopped'}
    if($All){
        $currentCount=@($names|Where-Object {$_ -match '^(閱讀|阅读)'}).Count
        if($currentCount -gt $checkpointNodes){
            $archive=Join-Path (Split-Path $PSScriptRoot) 'read-public-index.ps1'
            $null=& $archive -Account $Account -Handle $Handle -OutFile $checkpoint -TextLines $names
            $checkpointNodes=$currentCount
        }
    }
    if($Title -and ($names -contains $Title)){Write-Output "FOUND $Title ($($lines.Count) public text nodes)";return}
    if(($names -contains '已无更多消息') -or ($names -contains '没有更多了')){
        if(!$All){throw 'Reached the public end without an exact title match'}
        $archive=Join-Path (Split-Path $PSScriptRoot) 'read-public-index.ps1'
        $audit = (& $archive -Account $Account -Handle $Handle) | ConvertFrom-Json
        if($audit.count -lt 1){throw 'End marker found but no publications were archived'}
        [ordered]@{account=$Account;checked=(Get-Date).ToString('o');endMarker='已无更多消息';count=$audit.count;oldest=$audit.oldest} |
          ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $PSScriptRoot ($Account+'-目录核验.json')) -Encoding utf8
        Write-Output "END verified; $($audit.count) publication entries"
        return
    }
    $marker=$doc.FindFirst($s::Descendants,(Named '正在加载...'))
    if(!$marker){throw 'The public loading marker is unavailable'}
    if($previous -eq $lines.Count){$unchanged++}else{$unchanged=0}
    if($unchanged -ge 6){throw 'Public list stopped growing'}
    $previous=$lines.Count
    if($unchanged -in 2,4 -and !$marker.Current.IsOffscreen){
        $walk=[Windows.Automation.TreeWalker]::RawViewWalker
        $ancestor=$walk.GetParent($marker)
        while($ancestor -and ![Windows.Automation.Automation]::Compare($ancestor,$doc)){
            $scroll=$null
            if($ancestor.TryGetCurrentPattern([Windows.Automation.ScrollPattern]::Pattern,[ref]$scroll) -and $scroll.Current.VerticallyScrollable){
                $scroll.Scroll([Windows.Automation.ScrollAmount]::NoAmount,[Windows.Automation.ScrollAmount]::LargeDecrement)
                Start-Sleep -Milliseconds 500
                break
            }
            $ancestor=$walk.GetParent($ancestor)
        }
    }
    $marker.GetCurrentPattern([Windows.Automation.ScrollItemPattern]::Pattern).ScrollIntoView()
    Write-Output ("{0:HH:mm:ss}  page {1}, text nodes {2}" -f (Get-Date),$page,$lines.Count)
    Start-Sleep -Seconds 9
}
