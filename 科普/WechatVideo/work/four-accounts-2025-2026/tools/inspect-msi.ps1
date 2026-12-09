$msi='F:\codex\WechatVideo\work\four-accounts-2025-2026\tools\AccessibilityInsights-v1.1.2924.01.msi'
$inst=New-Object -ComObject WindowsInstaller.Installer
$db=$inst.OpenDatabase($msi,0)
foreach($sql in @('SELECT `Directory`,`Directory_Parent`,`DefaultDir` FROM `Directory`','SELECT `File`,`Component_`,`FileName` FROM `File`','SELECT `Component`,`Directory_` FROM `Component`')) {
 $view=$db.OpenView($sql);$view.Execute();while($r=$view.Fetch()){ $x=for($i=1;$i -le $r.FieldCount;$i++){$r.StringData($i)}; $x -join ' | ' };$view.Close()
}
