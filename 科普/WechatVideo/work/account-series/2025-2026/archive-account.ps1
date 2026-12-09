param([Parameter(Mandatory)][ValidateSet('跨境白皮书','检验检疫与跨境电商')][string]$Account,[Parameter(Mandatory)][long]$Handle,[int]$Through=0)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$u=[Windows.Automation.AutomationElement]
$scope=[Windows.Automation.TreeScope]::Descendants
$kind=[Windows.Automation.ControlType]
$window=$u::FromHandle([IntPtr]$Handle)
function P($property,$value){[Windows.Automation.PropertyCondition]::new($property,$value)}
function ExactDoc([string]$name){$window.FindFirst($scope,[Windows.Automation.AndCondition]::new((P $u::ControlTypeProperty $kind::Document),(P $u::NameProperty $name)))}
$shared=Join-Path (Split-Path $PSScriptRoot) 'chronicle'
. (Join-Path $PSScriptRoot '../../project-tools.ps1')
$python=$projectPython
$queue=Join-Path $PSScriptRoot '公众号制作队列.json'
& $python (Join-Path $shared 'update-queue.py')| Out-Null
$records=(Get-Content -LiteralPath $queue -Raw -Encoding utf8|ConvertFrom-Json -AsHashtable)[$Account]['文章']
$known=@{};foreach($row in $records){$known[$row['标题']]=$true}
$progress=Join-Path $PSScriptRoot ($Account+'-正文采集进度.json')
function Record($state,$row,$note){
   $json=[ordered]@{account=$Account;at=(Get-Date).ToString('o');state=$state;number=$row['序号'];title=$row['标题'];date=$row['日期'];note=$note}
   $temporary=$progress+'.pending'
   $json|ConvertTo-Json|Set-Content -LiteralPath $temporary -Encoding utf8
   [IO.File]::Move($temporary,$progress,$true)
}
foreach($row in $records){
    if($Through -gt 0 -and $row['序号'] -gt $Through){break}
    if($row['日期'] -lt '2025-01-01' -or $row['日期'] -gt '2026-12-31'){continue}
    if($row.Contains('原文')){continue}
    $title=$row['标题']
    $date=[datetime]::ParseExact($row['日期'],'yyyy-MM-dd',[Globalization.CultureInfo]::InvariantCulture).ToString('yyyy年M月d日')
    try{
        Record '定位原文' $row ''
        if(!(ExactDoc $title)){
            $profile=ExactDoc $Account
            if(!$profile){
                $docType=P $u::ControlTypeProperty $kind::Document
                $publisherControl=$null
                foreach($doc in $window.FindAll($scope,$docType)){
                    if(!$known.ContainsKey($doc.Current.Name)){continue}
                    $publisherControl=$doc.FindFirst($scope,[Windows.Automation.AndCondition]::new((P $u::ControlTypeProperty $kind::Button),(P $u::NameProperty $Account)))
                    if($publisherControl){break}
                }
                if(!$publisherControl){throw 'The dedicated reader is not on a verified public article or profile for this publisher.'}
                $publisherControl.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
                for($n=0;$n -lt 25 -and !$profile;$n++){Start-Sleep -Milliseconds 800;$profile=ExactDoc $Account}
                if(!$profile){throw 'The public publisher page did not open.'}
            }
            & (Join-Path $shared 'seek-publication.ps1') -Account $Account -Handle $Handle -Title $title
        }
        $result=& (Join-Path $shared 'read-publication.ps1') -Handle $Handle -Account $Account -Title $title -Date $date
        if(!$result.file){throw 'No verified local article was saved.'}
        $body=(Get-Content -LiteralPath $result.file -Raw -Encoding utf8|ConvertFrom-Json).text
        $hasObjects=$body.Contains([char]0xfffc)
        $afterDate=($body -split [regex]::Escape($date),2)[-1] -replace '[\uFFFC\s]',''
        if($hasObjects -and $afterDate.Length -lt 300){
            $assetDir=Join-Path $PSScriptRoot ('原文图集/'+$Account+'/'+$row['序号'])
            & (Join-Path $shared 'save-public-slides.ps1') -Handle $Handle -Title $title -Account $Account -OutDir $assetDir
        }
        & $python (Join-Path $shared 'update-queue.py')| Out-Null
        Record '已归档' $row $result.file
        Write-Output ('Archived '+$row['日期']+' '+$title)
        Start-Sleep -Seconds 3
    }catch{
        Record '需要恢复公开阅读窗口或核验原文' $row $_.Exception.Message
        throw
    }
}
