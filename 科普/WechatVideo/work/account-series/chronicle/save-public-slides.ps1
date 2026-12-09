param([Parameter(Mandatory)][long]$Handle,[Parameter(Mandatory)][string]$Title,[Parameter(Mandatory)][string]$Account,[Parameter(Mandatory)][string]$OutDir)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class PublicSlideWindow {
  [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left,Top,Right,Bottom; }
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd,IntPtr dc,uint flags);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hwnd,out Rect rect);
  [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
}
'@
[void][PublicSlideWindow]::SetThreadDpiAwarenessContext([IntPtr](-4))
$u=[Windows.Automation.AutomationElement]
$s=[Windows.Automation.TreeScope]::Descendants
$w=$u::FromHandle([IntPtr]$Handle)
function P($p,$v){[Windows.Automation.PropertyCondition]::new($p,$v)}
$rule=[Windows.Automation.AndCondition]::new((P $u::ControlTypeProperty ([Windows.Automation.ControlType]::Document)),(P $u::NameProperty $Title))
function GetPublicDocument{
    $d=$w.FindFirst($s,$rule)
    if(!$d -or !$d.FindFirst($s,(P $u::NameProperty $Account))){throw 'Exact public article and publisher are required'}
    return $d
}
$dir=New-Item -ItemType Directory -Force -Path $OutDir
$doc=GetPublicDocument
$images=@($doc.FindAll($s,(P $u::ControlTypeProperty ([Windows.Automation.ControlType]::Image)))|Where-Object {$_.Current.BoundingRectangle.Width -gt 450 -and $_.Current.BoundingRectangle.Height -gt 300})
for($i=0;$i -lt $images.Count;$i++){
    $doc=GetPublicDocument
    $el=$images[$i]
    $el.GetCurrentPattern([Windows.Automation.ScrollItemPattern]::Pattern).ScrollIntoView()
    Start-Sleep -Milliseconds 700
    $r=$el.Current.BoundingRectangle
    $view=$doc.Current.BoundingRectangle
    if($r.Top -lt ($view.Top-2) -or $r.Bottom -gt ($view.Bottom+2)){throw "Slide $i does not fit the public reading viewport"}
    $bounds=[PublicSlideWindow+Rect]::new()
    [void][PublicSlideWindow]::GetWindowRect([IntPtr]$Handle,[ref]$bounds)
    $bmp=[Drawing.Bitmap]::new($bounds.Right-$bounds.Left,$bounds.Bottom-$bounds.Top)
    $g=[Drawing.Graphics]::FromImage($bmp)
    $dc=$g.GetHdc()
    try{$ok=[PublicSlideWindow]::PrintWindow([IntPtr]$Handle,$dc,2)}finally{$g.ReleaseHdc($dc);$g.Dispose()}
    if(!$ok){$bmp.Dispose();throw 'Native capture of the article window failed'}
    $region=[Drawing.Rectangle]::new([int]($r.Left-$bounds.Left),[int]($r.Top-$bounds.Top),[int]$r.Width,[int]$r.Height)
    $crop=$bmp.Clone($region,[Drawing.Imaging.PixelFormat]::Format24bppRgb)
    try{$path=Join-Path $dir.FullName ('slide-{0:00}.png' -f ($i+1));$crop.Save($path,[Drawing.Imaging.ImageFormat]::Png)}finally{$crop.Dispose();$bmp.Dispose()}
}
Write-Output ("Captured {0} displayed article slides" -f $images.Count)
