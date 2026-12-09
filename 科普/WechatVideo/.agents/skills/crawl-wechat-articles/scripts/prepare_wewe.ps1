param(
  [Parameter(Mandatory = $true)]
  [string]$Repo,
  [string]$SourceUrl = 'https://github.com/cooderl/wewe-rss.git'
)

$ErrorActionPreference = 'Stop'
$Repo = [IO.Path]::GetFullPath($Repo)
$SkillRoot = Split-Path $PSScriptRoot -Parent
$PatchFile = Join-Path $SkillRoot 'references\wewe-rss-2.6.1-headless.patch'

if (-not (Test-Path -LiteralPath $Repo)) {
  New-Item -ItemType Directory -Force (Split-Path $Repo -Parent) | Out-Null
  git clone $SourceUrl $Repo
}

$PackageJson = Join-Path $Repo 'package.json'
if (-not (Test-Path -LiteralPath $PackageJson)) {
  throw "不是 WeWe RSS 项目：$Repo"
}

Push-Location $Repo
try {
  git apply --check $PatchFile 2>$null
  if ($LASTEXITCODE -eq 0) {
    git apply $PatchFile
    Write-Host '已应用历史分页与空页重试兼容补丁。'
  } else {
    git apply --reverse --check $PatchFile 2>$null
    if ($LASTEXITCODE -eq 0) {
      Write-Host '兼容补丁已经存在。'
    } else {
      throw '补丁无法应用；请确认项目版本接近 WeWe RSS 2.6.1。'
    }
  }

  $env:DATABASE_URL = 'file:../data/wewe-rss.db'
  $env:DATABASE_TYPE = 'sqlite'
  corepack prepare pnpm@8.15.9 --activate
  corepack pnpm install --frozen-lockfile

  $DataDir = Join-Path $Repo 'apps\server\data'
  New-Item -ItemType Directory -Force $DataDir | Out-Null
  $Prisma = Join-Path $Repo 'apps\server\node_modules\.bin\prisma.CMD'
  $Schema = Join-Path $Repo 'apps\server\prisma-sqlite\schema.prisma'
  & $Prisma migrate deploy --schema $Schema
  corepack pnpm --filter server build
  & $Prisma generate --schema $Schema

  Write-Host "无图形界面后端已准备完成：$Repo"
} finally {
  Pop-Location
}
