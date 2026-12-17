$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
$Host.UI.RawUI.WindowTitle = "观析 · 安装依赖"
Set-Location $PSScriptRoot

Write-Host ""
Write-Host "  观析 · 首次安装" -ForegroundColor Cyan
Write-Host "  需要 Python 3.11 / 3.12，并保持网络可用。"
Write-Host ""

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $base = $null
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m venv .venv
        if ($LASTEXITCODE -eq 0) { $base = "py" }
    }
    if (-not $base -and (Get-Command python -ErrorAction SilentlyContinue)) {
        & python -m venv .venv
        if ($LASTEXITCODE -eq 0) { $base = "python" }
    }
    if (-not (Test-Path $python)) {
        Write-Host "  创建 Python 环境失败。请先安装 Python 3.11 或 3.12。" -ForegroundColor Red
        Read-Host "按 Enter 关闭"
        exit 1
    }
}

& $python -m pip install --upgrade pip -i https://pypi.tuna.tsinghua.edu.cn/simple
& $python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "  依赖安装失败，请检查网络后重试。" -ForegroundColor Red
    Read-Host "按 Enter 关闭"
    exit 1
}

Write-Host ""
Write-Host "  安装完成。现在可以双击「启动.bat」运行观析。" -ForegroundColor Green
Write-Host ""
Read-Host "按 Enter 关闭"
