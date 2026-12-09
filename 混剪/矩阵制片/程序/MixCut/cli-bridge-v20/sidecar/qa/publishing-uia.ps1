function Find-Control([string] $Id) {
    $processFilter = New-Object System.Windows.Automation.PropertyCondition($automation::ProcessIdProperty,[int]$app.Id)
    $controlFilter = New-Object System.Windows.Automation.PropertyCondition($automation::AutomationIdProperty,$Id)
    foreach ($window in $automation::RootElement.FindAll($tree::Children,$processFilter)) {
        $control = $window.FindFirst($tree::Descendants,$controlFilter)
        if ($null -ne $control -and !$control.Current.IsOffscreen) { return $control }
    }
}

function Wait-For([scriptblock] $Probe, [string] $What, [int] $Seconds=45) {
    $until = [DateTime]::UtcNow.AddSeconds($Seconds)
    do {
        if ($app.HasExited) { throw "Application exited while waiting for $What" }
        try { $value = & $Probe; if ($value) {return $value} }
        catch [System.Windows.Automation.ElementNotAvailableException] {}
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $until)
    throw "Timed out waiting for $What"
}

function Invoke-Control($Element) {
    $Element.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
}
