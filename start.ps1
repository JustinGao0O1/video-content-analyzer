param([switch]$OpenBrowser)
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
$Host.UI.RawUI.WindowTitle = "观析 GUANXI"
Set-Location $PSScriptRoot

$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:HF_ENDPOINT = "https://hf-mirror.com"
$env:HF_HUB_DISABLE_XET = "1"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host ""
    Write-Host "  未找到本地 Python 环境。" -ForegroundColor Yellow
    Write-Host "  请先双击「安装依赖.bat」完成首次安装。"
    Write-Host ""
    Read-Host "按 Enter 关闭"
    exit 1
}

Write-Host ""
Write-Host "  观析 · 双平台视频内容工作台" -ForegroundColor Cyan
Write-Host "  正在启动本地服务…"
Write-Host "  界面地址：http://127.0.0.1:8765"
if ($OpenBrowser) {
    Write-Host "  浏览器将自动打开。"
} else {
    Write-Host "  服务启动后，双击「打开界面.bat」即可进入。"
}
Write-Host "  关闭此窗口即可停止软件。"
Write-Host ""

if ($OpenBrowser) {
    & $python run.py
} else {
    & $python run.py --no-browser
}
Write-Host ""
Read-Host "服务已停止。按 Enter 关闭"
