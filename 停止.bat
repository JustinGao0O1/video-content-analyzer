@echo off
chcp 65001 >nul
powershell -NoProfile -Command "$c=Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue; if($c){$c.OwningProcess|Sort-Object -Unique|ForEach-Object{Stop-Process -Id $_ -Force}; Write-Host 'Guanxi service stopped.'}else{Write-Host 'No running Guanxi service on port 8765.'}"
pause
