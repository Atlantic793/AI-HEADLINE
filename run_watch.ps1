# 开机后盯微信回复，直到当天 23:59。Obsidian / Wechatian 需要开着。
$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

python watch.py

if ($LASTEXITCODE -ne 0) {
    Write-Error "watch.py 退出码 $LASTEXITCODE"
}
