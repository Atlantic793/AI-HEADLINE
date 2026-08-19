# 每天 10:00 早报；错过则开机后补跑。听回复会在后台另开进程，不拖住任务计划。
$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

python main.py
$code = $LASTEXITCODE

Start-Process -FilePath "python" -ArgumentList "watch.py" -WorkingDirectory $root -WindowStyle Hidden

if ($code -ne 0) {
    Write-Error "main.py 退出码 $code"
}
exit $code
