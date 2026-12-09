Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$UI=[Windows.Automation.AutomationElement]
$Desc=[Windows.Automation.TreeScope]::Descendants
$CT=[Windows.Automation.ControlType]
$paidNotice=(Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $PSScriptRoot 'paid-notice.regex')).Trim()
function PublicProperty($property,$value){[Windows.Automation.PropertyCondition]::new($property,$value)}
function FindPublisherPage([string]$publisher,[switch]$AllowSearch){
    $ids=@(Get-Process Weixin,WeChatAppEx -ErrorAction SilentlyContinue|ForEach-Object Id)
    $windows=$UI::RootElement.FindAll([Windows.Automation.TreeScope]::Children,[Windows.Automation.Condition]::TrueCondition)
    $labels=@($publisher)
    if($AllowSearch){$labels+=($publisher+' - 搜一搜')}
    foreach($name in $labels){foreach($window in $windows){
        if($window.Current.ProcessId -notin $ids -or $window.Current.ClassName -ne 'Chrome_WidgetWin_0'){continue}
        $doc=ReaderDocument $window $name
        $vp=$null;$uri=$null
        if(!$doc -or !$doc.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$vp) -or ![uri]::TryCreate($vp.Current.Value,[UriKind]::Absolute,[ref]$uri)){continue}
        $path=if($name -eq $publisher){'/SubscriptionProfile/profile.html'}else{'/Search/app.html'}
        if(($uri.Host -eq 'resourceid' -and $uri.AbsolutePath -eq $path) -or $uri.Host -match '(^|\.)weixin\.qq\.com$'){return $window}
    }}
}
function OpenPublisherFromHome([string]$publisher){
    if($publisher -notin '跨境白皮书','检验检疫与跨境电商'){return}
    $open=FindPublisherPage $publisher -AllowSearch
    if($open){return $open}
    $ids=@(Get-Process Weixin,WeChatAppEx -ErrorAction SilentlyContinue|ForEach-Object Id)
    $windows=$UI::RootElement.FindAll([Windows.Automation.TreeScope]::Children,[Windows.Automation.Condition]::TrueCondition)
    foreach($candidate in $windows){
        if($candidate.Current.ProcessId -notin $ids){continue}
        if($candidate.Current.ClassName -eq 'mmui::MainWindow'){$homeWindow=$candidate}
        if($candidate.Current.ClassName -eq 'Chrome_WidgetWin_0' -and (ReaderDocument $candidate $publisher)){return $candidate}
    }
    if(!$homeWindow){return}
    $field=$homeWindow.FindFirst($Desc,[Windows.Automation.AndCondition]::new((PublicProperty $UI::NameProperty '搜索'),(PublicProperty $UI::ClassNameProperty 'mmui::XValidatorTextEdit')))
    if(!$field -or !$field.Current.IsEnabled){return}
    $field.SetFocus()
    $value=$field.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern)
    $value.SetValue($publisher)
    $walk=[Windows.Automation.TreeWalker]::ControlViewWalker
    $clicked=$false
    for($i=0;$i -lt 9 -and !$clicked;$i++){
        Start-Sleep -Milliseconds 250
        $headers=$homeWindow.FindAll($Desc,[Windows.Automation.AndCondition]::new((PublicProperty $UI::ControlTypeProperty $CT::ListItem),(PublicProperty $UI::NameProperty '搜索网络结果')))
        foreach($header in $headers){
            $row=$walk.GetNextSibling($header)
            if(!$row -or $row.Current.Name -cne $publisher -or $row.Current.ClassName -ne 'mmui::XTableCell'){
                $row=$null
                $items=$homeWindow.FindAll($Desc,(PublicProperty $UI::ControlTypeProperty $CT::ListItem))
                for($j=0;$j -lt $items.Count-1;$j++){
                    if(![Windows.Automation.Automation]::Compare($items[$j],$header)){continue}
                    $following=$items[$j+1]
                    if($following.Current.Name -ceq $publisher -and $following.Current.ClassName -eq 'mmui::XTableCell'){$row=$following}
                    break
                }
                if(!$row){continue}
            }
            $row.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
            $clicked=$true
            break
        }
    }
    if(!$clicked){return}
    for($i=0;$i -lt 20;$i++){
        Start-Sleep -Milliseconds 450
        $open=FindPublisherPage $publisher -AllowSearch
        if($open){return $open}
    }
}
function ReaderDocument($reader,[string]$label){
    $rule=PublicProperty $UI::ControlTypeProperty $CT::Document
    $hit=$reader.FindFirst($Desc,[Windows.Automation.AndCondition]::new($rule,(PublicProperty $UI::NameProperty $label)))
    if($hit){return $hit}
    $expected=$label.Normalize() -replace '[\s\u200b]+',''
    foreach($candidate in $reader.FindAll($Desc,$rule)){
        if(($candidate.Current.Name.Normalize() -replace '[\s\u200b]+','') -ceq $expected){return $candidate}
    }
}
function PublicAddress($document){
    $pattern=$null
    if(!$document -or !$document.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$pattern)){return}
    $uri=$null
    if(![uri]::TryCreate($pattern.Current.Value,[UriKind]::Absolute,[ref]$uri) -or $uri.Host -ne 'mp.weixin.qq.com'){return}
    if($uri.AbsolutePath -match '^/s/[a-zA-Z0-9_-]+$'){return ('https://mp.weixin.qq.com'+$uri.AbsolutePath)}
    if($uri.AbsolutePath -ne '/s'){return}
    $fields=@{}
    foreach($kv in $uri.Query.TrimStart('?').Split('&')){
        $p=$kv.Split('=',2)
        if($p.Count -eq 2 -and $p[0] -in '__biz','mid','idx','sn'){$fields[$p[0]]=$p[1]}
    }
    if($fields.Count -eq 4){return ('https://mp.weixin.qq.com/s?'+(('__biz','mid','idx','sn'|ForEach-Object {$_+'='+$fields[$_]}) -join '&'))}
}
function ReaderShowsChallenge($reader){
    if(!$reader){return $false}
    foreach($doc in $reader.FindAll($Desc,(PublicProperty $UI::ControlTypeProperty $CT::Document))){
        $vp=$null;$uri=$null
        if(!$doc.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$vp) -or ![uri]::TryCreate($vp.Current.Value,[UriKind]::Absolute,[ref]$uri)){continue}
        if($uri.Host -eq 'resourceid' -and $uri.AbsolutePath -in '/Search/app.html','/SubscriptionProfile/profile.html'){
            foreach($t in $doc.FindAll($Desc,(PublicProperty $UI::ControlTypeProperty $CT::Text))){
                if($t.Current.Name -match '^(?:当前环境异常|请完成安全验证|请进行安全验证|请求过于频繁|访问过于频繁|操作过于频繁|操作频繁)(?:[，,。\s]*请稍后(?:再试|重试))?[。！]?$'){return $true}
            }
            continue
        }
        if($uri.Host -notmatch '(^|\.)weixin\.qq\.com$'){continue}
        if($uri.AbsolutePath -match 'captcha|/verify(?:/|$)' -or $doc.Current.Name -match '^(安全验证|微信安全验证|环境异常|访问过于频繁|请完成安全验证)$'){return $true}
    }
    return $false
}
function PublicBack($reader){
    $back=$reader.FindFirst($Desc,[Windows.Automation.AndCondition]::new((PublicProperty $UI::ControlTypeProperty $CT::Button),(PublicProperty $UI::NameProperty '点按该按钮可后退，点按上下文菜单可查看历史记录')))
    if(!$back -or !$back.Current.IsEnabled){return $false}
    $back.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    return $true
}
function CloseSourceTab($reader,[string]$label,[string]$knownAddress){
    if((PublicAddress (ReaderDocument $reader $label)) -ne $knownAddress -or !$knownAddress){return $false}
    $tabs=$reader.FindAll($Desc,(PublicProperty $UI::ClassNameProperty 'Tab'))
    if($tabs.Count -le 1){return $false}
    $buttons=@(foreach($tab in $tabs){
        $b=$tab.FindFirst($Desc,[Windows.Automation.AndCondition]::new((PublicProperty $UI::NameProperty '关闭'),(PublicProperty $UI::ClassNameProperty 'ImageButton')))
        if($b){$b}
    })
    if($buttons.Count -ne 1){return $false}
    $buttons[0].GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    return $true
}
function ReadForward($reader,[string]$file,[switch]$AlreadyOpened){
    $post=Get-Content -LiteralPath $file -Raw -Encoding utf8 | ConvertFrom-Json -AsHashtable
    $wrapper=$post['url']
    $cardLabel=''
    $title=$post['title']
    if(!$AlreadyOpened){
        $page=ReaderDocument $reader $title
        if((PublicAddress $page) -ne $wrapper){throw 'The exact source publication is not open.'}
        $card=$null
        foreach($link in $page.FindAll($Desc,(PublicProperty $UI::ControlTypeProperty $CT::Hyperlink))){
            if($link.Current.ClassName -match '(^|\s)original_panel(\s|$)'){$card=$link;break}
        }
        if(!$card){return $false}
        $cardLabel=$card.Current.Name
        $title=($cardLabel -split '\s+，\s+',2)[0].Trim()
        if(!$title){throw 'Forwarded article card has no title'}
        $card.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    }
    $address=$null
    for($i=0;$i -lt 30;$i++){
        $page=ReaderDocument $reader $title
        $address=PublicAddress $page
        if($address -and $address -ne $wrapper){break}
        Start-Sleep -Milliseconds 800
    }
    if(!$address -or $address -eq $wrapper){throw 'Forwarded public article did not open.'}
    $docText=$page.GetCurrentPattern([Windows.Automation.TextPattern]::Pattern).DocumentRange.GetText(-1)
    if($docText -match '当前环境异常|请完成安全验证|请求过于频繁'){throw 'Public reader requests verification.'}
    $locked=$docText -match $paidNotice
    $docText=($docText -split '(?m)^\s*(?:阅读|閱讀)\s*[\d.,，萬万+]+\s*$',2)[0].Trim()
    $time=[regex]::Match($docText,'\d{4}年\d{1,2}月\d{1,2}日\s+\d{1,2}:\d{2}')
    $creator=$null
    foreach($button in $page.FindAll($Desc,(PublicProperty $UI::ControlTypeProperty $CT::Button))){
        if($button.Current.ClassName -match '^wx_tap_link' -and $button.Current.Name){$creator=$button.Current.Name;break}
    }
    if(!$time.Success -or !$creator -or !$docText.Contains($title)){throw 'Forwarded author, title or publication time was not confirmed.'}
    if($locked){
        $post['origin']=[ordered]@{title=$title;publisher=$creator;published=$time.Value;url=$address;text=($title+[Environment]::NewLine+$time.Value);access='paid'}
    }else{
        $post['origin']=[ordered]@{title=$title;publisher=$creator;published=$time.Value;url=$address;text=$docText;card=$cardLabel}
    }
    $post.Remove('forwardPending')
    $temporary=$file+'.origin-pending'
    $post | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $temporary -Encoding utf8
    [IO.File]::Move($temporary,$file,$true)
    if((CloseSourceTab $reader $title $address) -or (PublicBack $reader)){
        for($i=0;$i -lt 20;$i++){
            Start-Sleep -Milliseconds 500
            if((PublicAddress (ReaderDocument $reader $post['title'])) -eq $wrapper){break}
        }
    }
    return $true
}
