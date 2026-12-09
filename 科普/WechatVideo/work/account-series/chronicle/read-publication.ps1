param([Parameter(Mandatory)][long]$Handle,[Parameter(Mandatory)][string]$Account,[Parameter(Mandatory)][string]$Title,[Parameter(Mandatory)][string]$Date)
$ErrorActionPreference='Stop'
if($Account -notin '检验检疫与跨境电商','跨境白皮书' -or [string]::IsNullOrWhiteSpace($Title)){throw 'Invalid publisher or publication title'}
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$u=[Windows.Automation.AutomationElement]
$scope=[Windows.Automation.TreeScope]::Descendants
function Prop($p,$v){[Windows.Automation.PropertyCondition]::new($p,$v)}
$docType=Prop $u::ControlTypeProperty ([Windows.Automation.ControlType]::Document)
$articleRule=[Windows.Automation.AndCondition]::new($docType,(Prop $u::NameProperty $Title))
$profileRule=[Windows.Automation.AndCondition]::new($docType,(Prop $u::NameProperty $Account))
$w=$u::FromHandle([IntPtr]$Handle)
function FindTarget{
    $doc=$w.FindFirst($scope,$articleRule)
    if($doc){return $doc}
    $expected=$Title.Normalize() -replace '[\s\u200B]+',''
    foreach($candidate in $w.FindAll($scope,$docType)){
        if(($candidate.Current.Name.Normalize() -replace '[\s\u200B]+','') -ceq $expected){return $candidate}
    }
    $ids=@(Get-Process Weixin,WeChat,WeChatAppEx -ErrorAction SilentlyContinue | ForEach-Object Id)
    foreach($window in $u::RootElement.FindAll([Windows.Automation.TreeScope]::Children,[Windows.Automation.Condition]::TrueCondition)){
        if($window.Current.ProcessId -notin $ids){continue}
        $doc=$window.FindFirst($scope,$articleRule)
        if($doc){return $doc}
    }
}
$article=FindTarget
if(!$article){
    $profile=$w.FindFirst($scope,$profileRule)
    if(!$profile){throw 'Exact publisher profile is not open'}
    $matchesByTitle=@($profile.FindAll($scope,[Windows.Automation.AndCondition]::new((Prop $u::ControlTypeProperty ([Windows.Automation.ControlType]::Text)),(Prop $u::NameProperty $Title))))
    $node=$matchesByTitle | Select-Object -First 1
    if($matchesByTitle.Count -gt 1){
        $node=$null
        $seenDate=''
        foreach($entry in $profile.FindAll($scope,(Prop $u::ControlTypeProperty ([Windows.Automation.ControlType]::Text)))){
            $label=$entry.Current.Name
            if($label -match '^(今天|昨天|前天|星期.|周.|(\d{4}年)?\d{1,2}月\d{1,2}日)$'){$seenDate=$label}
            if($label -eq $Title -and $seenDate -eq $Date){$node=$entry;break}
        }
    }
    if(!$node){throw 'Exact title not loaded on this public profile'}
    $card=[Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($node)
    if($card.Current.ControlType -ne [Windows.Automation.ControlType]::Group -or $card.Current.ClassName -notmatch 'article[-_]item'){throw 'This is not a publication card'}
    $card.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
}
for($i=0;$i -lt 32 -and !$article;$i++){Start-Sleep -Milliseconds 950;$article=FindTarget}
if(!$article){throw 'The exact public article did not open'}
$tp=$article.GetCurrentPattern([Windows.Automation.TextPattern]::Pattern)
$content=$tp.DocumentRange.GetText(-1)
if($content -match '当前环境异常|请完成安全验证|请求过于频繁'){throw 'Official verification shown, stopped'}
if(!$content.Contains($Account) -or !(($content.Normalize() -replace '[\s\u200B]+','').Contains(($Title.Normalize() -replace '[\s\u200B]+',''))) -or !$content.Contains($Date)){throw 'Public publisher, title or date was not confirmed'}
$paidNotice=(Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path (Split-Path $PSScriptRoot) '2025-2026/paid-notice.regex')).Trim()
$paid=$content -match $paidNotice
$content=($content -split '(?m)^\s*(?:阅读|閱讀)\s*[\d.,，萬万+]+\s*$',2)[0].Trim()
$raw=$article.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).Current.Value
$uri=$null
if(![Uri]::TryCreate($raw,[UriKind]::Absolute,[ref]$uri) -or $uri.Host -ne 'mp.weixin.qq.com'){throw 'Public source URL was not confirmed'}
if($uri.AbsolutePath -match '^/s/[A-Za-z0-9_-]+$'){$url='https://mp.weixin.qq.com'+$uri.AbsolutePath}
elseif($uri.AbsolutePath -eq '/s'){
    $parts=@{}
    foreach($entry in $uri.Query.TrimStart('?').Split('&')){
       $pair=$entry.Split('=',2)
       if($pair.Count -eq 2 -and $pair[0] -in '__biz','mid','idx','sn'){$parts[$pair[0]]=$pair[1]}
    }
    if($parts.Count -ne 4){throw 'Public article identity is incomplete'}
    $url='https://mp.weixin.qq.com/s?'+(('__biz','mid','idx','sn'|ForEach-Object {$_+'='+$parts[$_]}) -join '&')
}else{throw 'Unrecognized public article address'}
$localTitle=$Title
foreach($bad in [IO.Path]::GetInvalidFileNameChars()){$localTitle=$localTitle.Replace($bad,'＿')}
$localTitle=$localTitle.TrimEnd(' ','.')
if($localTitle.Length -gt 90){$localTitle=$localTitle.Substring(0,90)}
$folder=Join-Path (Split-Path $PSScriptRoot) '正文'
$file=Join-Path $folder ($localTitle+'.json')
$collision=$false
if(Test-Path -LiteralPath $file){
    $prior=Get-Content -LiteralPath $file -Raw -Encoding utf8|ConvertFrom-Json
    $collision=($prior.account -ne $Account -or $prior.url -ne $url)
}
if($localTitle -ne $Title -or $collision){
    $bytes=[Text.Encoding]::UTF8.GetBytes($Account+'|'+$Date+'|'+$Title+'|'+$uri.AbsolutePath)
    $hash=[Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).Substring(0,10)
    $file=Join-Path $folder ($localTitle+'-'+$hash+'.json')
}
$json=[ordered]@{account=$Account;title=$Title;date=$Date;url=$url;text=$content.Trim()}
if($paid){
    $published=[regex]::Match($content,[regex]::Escape($Date)+'\s+\d{1,2}:\d{2}')
    if(!$published.Success){throw 'Paid publication time was not confirmed.'}
    $json.access='paid'
    $json.text=$Title+[Environment]::NewLine+$published.Value
}else{
    $links=$article.FindAll($scope,(Prop $u::ControlTypeProperty ([Windows.Automation.ControlType]::Hyperlink)))
    foreach($link in $links){
        if($link.Current.ClassName -match '(^|\s)original_panel(\s|$)'){$json.forwardPending=$true;break}
    }
}
$staged=$file+'.pending'
$json|ConvertTo-Json -Depth 4|Set-Content -LiteralPath $staged -Encoding utf8
[IO.File]::Move($staged,$file,$true)
[pscustomobject]@{title=$Title;date=$Date;chars=$content.Length;url=$url;file=$file}
