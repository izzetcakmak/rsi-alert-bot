# RSI uyari botunu baslatir (otomatik baslangic / elle yeniden baslatma icin).
# Onceki instance'lari kapatir (cift bildirim olmasin), sonra detached baslatir.
$ErrorActionPreference = 'SilentlyContinue'
$dir = $PSScriptRoot
if (-not $dir) { $dir = 'C:\Users\Monster\rsi-alert-bot' }
Set-Location $dir

# Calisan alert_bot.py instance'larini kapat
Get-CimInstance Win32_Process -Filter "name='python.exe'" |
    Where-Object { $_.CommandLine -match 'alert_bot\.py' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Seconds 1

Start-Process python -ArgumentList 'alert_bot.py' -WorkingDirectory $dir `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $dir 'out.log') `
    -RedirectStandardError  (Join-Path $dir 'err.log')
