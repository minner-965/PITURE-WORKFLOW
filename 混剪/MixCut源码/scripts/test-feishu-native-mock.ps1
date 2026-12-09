$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('mixcut-feishu-mock-' + [guid]::NewGuid().ToString('N'))
$work = Join-Path $testRoot 'workspace'
$app = Join-Path $testRoot 'app'
$mock = Join-Path $work '矩阵制片/content'
$runtime = Join-Path $work 'WechatVideo/_kit/runtime'
New-Item -ItemType Directory -Force -Path $mock,$runtime,$app | Out-Null
$junction = Join-Path $runtime 'python'
New-Item -ItemType Junction -Path $junction -Target 'F:/codex/WechatVideo/_kit/runtime/python' | Out-Null
$source = @"
import sys,json
p=json.loads(sys.stdin.readline());op=p['action']
if op=='v2-feishu-save' and p.get('app_id')=='reject': print(json.dumps({'error':'invalid config'}))
elif op=='v2-feishu-save': print(json.dumps({'result':{'ok':True,'has_secret':p.get('has_secret'),'python_received_secret':'app_secret' in p}}))
elif op in ('v2-feishu-test','v2-feishu-row'): print(json.dumps({'result':{'ok':True,'secret_is_original':p.get('app_secret')=='fake-first'}}))
else: print(json.dumps({'result':{'settings':{'enabled':False},'conflicts':[]}}))
"@
[IO.File]::WriteAllText((Join-Path $mock 'studio.py'),$source,[Text.UTF8Encoding]::new($false))
$cli='F:/codex/WHFactory/project/work/mixcut-windows-main/src/MixCut.CliBridge/bin/Debug/net8.0-windows/MixCut.CliBridge.exe'
$env:MIXCUT_MATRIX_WORKSPACE=$work
$env:MIXCUT_DATA_ROOT=$app
$env:DOTNET_ROOT="F:/codex/WHFactory/project/work/sdk"
try {
 $first = '{"action":"v2-feishu-save","app_id":"ok","app_secret":"fake-first"}' | & $cli --feishu-review | ConvertFrom-Json
 if (!$first.result.ok -or !$first.result.has_secret -or $first.result.python_received_secret) { throw ('save protocol failed: '+($first | ConvertTo-Json -Compress)) }
 $invalid = '{"action":"v2-feishu-save","app_id":"reject","app_secret":"fake-second"}' | & $cli --feishu-review | ConvertFrom-Json
 if (!$invalid.error) { throw 'invalid settings accepted' }
 $again = '{"action":"v2-feishu-test"}' | & $cli --feishu-review | ConvertFrom-Json
 if (!$again.result.secret_is_original) { throw 'failed settings changed secret' }
 $row = '{"action":"v2-feishu-row","variant_id":"fake"}' | & $cli --feishu-review | ConvertFrom-Json
 if (!$row.result.secret_is_original) { throw 'row did not receive secret via stdin' }
 $status = '{"action":"v2-feishu-status"}' | & $cli --feishu-review | ConvertFrom-Json
 if ($status.result.settings.enabled) { throw 'default should be off' }
 Write-Output 'PASS isolated CLI stdin/DPAPI: no plaintext on save, failed save preserves old secret, default off'
} finally {
 Remove-Item Env:MIXCUT_MATRIX_WORKSPACE -ErrorAction SilentlyContinue
 Remove-Item Env:MIXCUT_DATA_ROOT -ErrorAction SilentlyContinue
 Remove-Item Env:DOTNET_ROOT -ErrorAction SilentlyContinue
 if ((Resolve-Path -LiteralPath $testRoot).Path.StartsWith([IO.Path]::GetTempPath(),[StringComparison]::OrdinalIgnoreCase)) {
  Remove-Item -LiteralPath $junction -Force
  Remove-Item -LiteralPath $testRoot -Recurse -Force
 }
}
