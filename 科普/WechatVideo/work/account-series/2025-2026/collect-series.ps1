param([long]$Handle=985284)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'public-reader.ps1')
$shared=Join-Path (Split-Path $PSScriptRoot) 'chronicle'
. (Join-Path $PSScriptRoot '../../project-tools.ps1')
$python=$projectPython
$queue=Join-Path $PSScriptRoot '公众号制作队列.json'
$cooldowns=@{}
$missed=Join-Path $PSScriptRoot '待复查发布页.json'
if(Test-Path -LiteralPath $missed){$cooldowns=Get-Content -Raw -Encoding utf8 -LiteralPath $missed | ConvertFrom-Json -AsHashtable}
$progress=Join-Path $PSScriptRoot '采集运行.json'
$accounts=@('跨境白皮书','检验检疫与跨境电商')
if(Test-Path -LiteralPath $progress){
    $prior=Get-Content -LiteralPath $progress -Encoding utf8 -Raw|ConvertFrom-Json
    if($prior.account -in $accounts){$accounts=@($prior.account)+@($accounts|Where-Object {$_ -ne $prior.account})}
}
$lastPublicSearch=[datetime]::MinValue
function WriteData($file,$data){
    $temp=$file+'.collector-pending'
    $data | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $temp -Encoding utf8
    [IO.File]::Move($temp,$file,$true)
}
function Status($stage,$reason=''){WriteData $progress ([ordered]@{at=(Get-Date).ToString('o');state=$stage;account=$account;number=$row['序号'];title=$row['标题'];detail=$reason;pid=$PID})}
function CurrentReader {
    $ids=@(Get-Process Weixin,WeChatAppEx -ErrorAction SilentlyContinue|ForEach-Object Id)
    try{$win=$UI::FromHandle([IntPtr]$Handle);if($win.Current.ProcessId -in $ids -and $win.Current.ClassName -eq 'Chrome_WidgetWin_0'){return $win}}catch{}
    $windows=$UI::RootElement.FindAll([Windows.Automation.TreeScope]::Children,[Windows.Automation.Condition]::TrueCondition)
    foreach($candidate in $windows){
        if($candidate.Current.ProcessId -in $ids -and $candidate.Current.ClassName -eq 'mmui::LoginWindow'){
            throw 'Waiting for desktop WeChat sign-in.'
        }
    }
    foreach($candidate in $windows){
        if($candidate.Current.ProcessId -notin $ids -or $candidate.Current.ClassName -ne 'Chrome_WidgetWin_0'){continue}
        foreach($a in $accounts){
            if(ReaderDocument $candidate $a){$script:Handle=$candidate.Current.NativeWindowHandle;return $candidate}
            foreach($doc in $candidate.FindAll($Desc,(PublicProperty $UI::ControlTypeProperty $CT::Document))){
                if(!(PublicAddress $doc)){continue}
                $by=$doc.FindFirst($Desc,[Windows.Automation.AndCondition]::new((PublicProperty $UI::ControlTypeProperty $CT::Button),(PublicProperty $UI::NameProperty $a)))
                if($by){$script:Handle=$candidate.Current.NativeWindowHandle;return $candidate}
            }
        }
    }
    # Use the signed-in client's public search control when a previous reader was closed.
    if($lastPublicSearch -lt (Get-Date).AddMinutes(-3)){
        $fresh=OpenPublisherFromHome $account
        if($fresh){$script:Handle=$fresh.Current.NativeWindowHandle;return $fresh}
        foreach($candidate in $windows){
            if($candidate.Current.ProcessId -notin $ids -or $candidate.Current.ClassName -notmatch 'MainWindow'){continue}
            $button=$candidate.FindFirst($Desc,[Windows.Automation.AndCondition]::new((PublicProperty $UI::ControlTypeProperty $CT::Button),(PublicProperty $UI::NameProperty '搜一搜')))
            if(!$button -or !$button.Current.IsEnabled){continue}
            $script:lastPublicSearch=Get-Date
            $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
            Start-Sleep -Seconds 2
            break
        }
    }
    foreach($candidate in $UI::RootElement.FindAll([Windows.Automation.TreeScope]::Children,[Windows.Automation.Condition]::TrueCondition)){
        if($candidate.Current.ProcessId -notin $ids -or $candidate.Current.ClassName -notmatch 'Chrome_WidgetWin'){continue}
        $resultPage=ReaderDocument $candidate ($account+' - 搜一搜')
        if($resultPage){$script:Handle=$candidate.Current.NativeWindowHandle;return $candidate}
        $search=ReaderDocument $candidate '搜一搜'
        if(!$search){continue}
        $addressPattern=$null
        if(!$search.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$addressPattern)){continue}
        $searchUri=$null
        if(![uri]::TryCreate($addressPattern.Current.Value,[UriKind]::Absolute,[ref]$searchUri) -or $searchUri.Host -notmatch '(^|\.)weixin\.qq\.com$'){continue}
        $field=$search.FindFirst($Desc,(PublicProperty $UI::ControlTypeProperty $CT::Edit))
        if(!$field){continue}
        $field.SetFocus()
        $setter=$null
        if(!$field.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$setter)){continue}
        $setter.SetValue($account)
        Start-Sleep -Milliseconds 250
        if(!('PublicReaderForeground' -as [type])){Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class PublicReaderForeground { [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow(); }'}
        if($setter.Current.Value -ne $account -or [PublicReaderForeground]::GetForegroundWindow().ToInt64() -ne $candidate.Current.NativeWindowHandle -or ![Windows.Automation.Automation]::Compare($UI::FocusedElement,$field)){continue}
        Add-Type -AssemblyName System.Windows.Forms
        [Windows.Forms.SendKeys]::SendWait('{ENTER}')
        Start-Sleep -Seconds 2
        if(ReaderDocument $candidate ($account+' - 搜一搜')){$script:Handle=$candidate.Current.NativeWindowHandle;return $candidate}
    }
    throw 'Waiting for the dedicated public reader.'
}
function SwitchPublisher($win,$target,$batches){
    if(ReaderDocument $win $target){return}
    if(!(ReaderDocument $win ($target+' - 搜一搜'))){
        $fresh=OpenPublisherFromHome $target
        if($fresh){$script:Handle=$fresh.Current.NativeWindowHandle;$win=$fresh;if(ReaderDocument $win $target){return}}
    }
    foreach($a in $accounts){
        if(ReaderDocument $win $a){
            & (Join-Path $shared 'search-account.ps1') -Handle $Handle -Account $a -Title $target | Out-Null
            break
        }
        foreach($doc in $win.FindAll($Desc,(PublicProperty $UI::ControlTypeProperty $CT::Document))){
            if(!(PublicAddress $doc)){continue}
            $normalized=$doc.Current.Name -replace '[\s\u200b]+',''
            if($normalized -notin @($batches[$a]['文章']|ForEach-Object {$_['标题'] -replace '[\s\u200b]+',''})){continue}
            $button=$doc.FindFirst($Desc,[Windows.Automation.AndCondition]::new((PublicProperty $UI::ControlTypeProperty $CT::Button),(PublicProperty $UI::NameProperty $a)))
            if(!$button){continue}
            $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
            Start-Sleep -Milliseconds 1500
            if($a -eq $target -and (ReaderDocument $win $target)){return}
            if(ReaderDocument $win $a){& (Join-Path $shared 'search-account.ps1') -Handle $Handle -Account $a -Title $target | Out-Null;break}
        }
        if(ReaderDocument $win ($target+' - 搜一搜')){break}
    }
    $search=ReaderDocument $win ($target+' - 搜一搜')
    if(!$search){throw 'Waiting for a verified publisher profile or public search window.'}
    for($t=0;$t -lt 24;$t++){
        if(ReaderShowsChallenge $win){throw 'Official verification shown, stopped'}
        $search=ReaderDocument $win ($target+' - 搜一搜')
        if(!$search){$found=FindPublisherPage $target;if($found){$script:Handle=$found.Current.NativeWindowHandle;return};break}
        $card=@($search.FindAll($Desc,(PublicProperty $UI::ControlTypeProperty $CT::Button))|Where-Object {$_.Current.Name -match ('^'+[regex]::Escape($target)+'\s+公众号\s+账号描述')}|Select-Object -First 1)
        if($card.Count){
            $card[0].GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
            for($i=0;$i -lt 26;$i++){Start-Sleep -Milliseconds 500;$found=FindPublisherPage $target;if($found){$script:Handle=$found.Current.NativeWindowHandle;return}}
            break
        }
        Start-Sleep -Milliseconds 500
    }
    throw 'The exact public account did not open.'
}
$lock=$null
try{$lock=[IO.File]::Open((Join-Path $PSScriptRoot 'collect.lock'),'OpenOrCreate','ReadWrite','None')}catch{exit 0}
$env:PYTHONUTF8='1'
$row=@{};$account=''
try{
    while($true){
        $processed=0;$outstanding=0
        & $python (Join-Path $shared 'update-queue.py') | Out-Null
        $batches=Get-Content -Raw -Encoding utf8 -LiteralPath $queue | ConvertFrom-Json -AsHashtable
        foreach($account in $accounts){
            $pending=@($batches[$account]['文章']|Where-Object {!$_.Contains('内容原文') -and $_['状态'] -ne '付费跳过'})
            $outstanding+=$pending.Count
            foreach($row in @($pending | Where-Object {
                $k=$account+'|'+$_['日期']+'|'+$_['标题']
                !$cooldowns.Contains($k) -or [DateTimeOffset]::Parse($cooldowns[$k]).LocalDateTime -lt (Get-Date).AddHours(-5)
            }|Select-Object -First 14)){
                $key=$account+'|'+$row['日期']+'|'+$row['标题']
                $win=$null
                try{
                    $win=CurrentReader
                    if(ReaderShowsChallenge $win){throw 'Official verification shown, stopped'}
                    Status '读取公开文章'
                    $title=$row['标题']
                    if(!(ReaderDocument $win $title)){SwitchPublisher $win $account $batches
                        $win=$UI::FromHandle([IntPtr]$Handle)
                        & (Join-Path $shared 'seek-publication.ps1') -Account $account -Title $title -Handle $Handle | Out-Null}
                    $date=[datetime]::ParseExact($row['日期'],'yyyy-MM-dd',$null).ToString('yyyy年M月d日')
                    $res=& (Join-Path $shared 'read-publication.ps1') -Account $account -Title $title -Handle $Handle -Date $date
                    if(!$res.file){throw 'Expected publication was not archived.'}
                    $body=Get-Content -Raw -Encoding utf8 -LiteralPath $res.file | ConvertFrom-Json
                    $after=($body.text -split [regex]::Escape($date),2)[-1] -replace '[\s\uFFFC]',''
                    $paid=$body.access -eq 'paid' -or $body.text -match $paidNotice
                    if(!$paid -and ($body.forwardPending -or $after.Length -lt 310 -or $body.text -match '分享一篇文章')){
                        if(!(ReadForward $win $res.file)){
                            if($body.forwardPending){throw 'Waiting to confirm the forwarded original.'}
                            $assetDir=Join-Path $PSScriptRoot ('原文图集/'+$account+'/'+$row['序号'])
                            try{
                                & (Join-Path $shared 'save-public-slides.ps1') -Handle $Handle -Title $title -Account $account -OutDir $assetDir | Out-Null
                                & (Join-Path $PSScriptRoot 'read-image-text.ps1') -Folder $assetDir -Post $res.file
                            }catch{
                                if((PublicAddress (ReaderDocument $win $title)) -ne $body.url){throw}
                                Status '原图待复查' $_.Exception.Message
                            }
                        }
                    }
                    if((PublicAddress (ReaderDocument $win $title)) -eq $body.url){$null=CloseSourceTab $win $title $body.url}
                    & $python (Join-Path $shared 'update-queue.py') | Out-Null
                    $cooldowns[$key]=(Get-Date).ToString('o');WriteData $missed $cooldowns
                    Status '已记录发布页和可读正文'
                    $processed++
                    Start-Sleep -Seconds 2
                }catch{
                    $reason=$_.Exception.Message
                    $challenge=$reason -match 'verification|rate limit|过于频繁'
                    if(!$challenge -and $win){try{$challenge=ReaderShowsChallenge $win}catch{}}
                    if($challenge){Status '等待微信公开阅读验证' $reason;return}
                    Status '等待恢复' $reason
                    Start-Sleep -Seconds 15
                    break
                }
            }
        }
        if(!$outstanding){Status '全部正文已归档';break}
        if(!$processed){Start-Sleep -Seconds 45}
    }
}finally{$lock.Dispose()}
