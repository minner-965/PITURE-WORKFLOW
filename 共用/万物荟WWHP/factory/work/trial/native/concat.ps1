param(
    [Parameter(Mandatory=$true)] [string] $List,
    [Parameter(Mandatory=$true)] [string] $Output
)
$ErrorActionPreference='Stop'
$work=(Resolve-Path "$PSScriptRoot/../..").Path
& "$work/sdk-ranged/dotnet.exe" exec --runtimeconfig "$PSScriptRoot/TrialConcat.runtimeconfig.json" --depsfile "$work/publish/MixCut.deps.json" "$work/publish/TrialConcat.dll" $List $Output
exit $LASTEXITCODE
