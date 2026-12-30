# Start Tablebound locally: backend serves API, WebSocket and the built frontend.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\run.ps1 [-Open]
param([switch]$Open, [int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw "Не найдено окружение Python. Запустите start.bat (или scripts\setup.ps1)." }
if (-not (Test-Path (Join-Path $root 'frontend\dist\index.html'))) { throw 'Интерфейс не собран. Запустите start.bat (или scripts\setup.ps1).' }
$busy = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Host "Порт $Port уже занят — возможно, Tablebound уже запущен. Открываю его."
    Start-Process "http://127.0.0.1:$Port/"
    exit 0
}
# The living scenes of the campaigns are in the sources; the sound is not (hundreds of megabytes): it is put into data\sound once by
# tools\scene\witches_audio.py install <the delivery> --root data\sound
$stage = Join-Path $root 'tools\scene\stage'
if (-not $env:TABLETOP_STAGE_DIR -and (Test-Path $stage)) { $env:TABLETOP_STAGE_DIR = $stage }
$data = if ($env:TABLETOP_DATA_DIR) { $env:TABLETOP_DATA_DIR } else { Join-Path $root 'data' }
if (-not $env:TABLETOP_AUDIO_DIR -and (Test-Path (Join-Path $data 'sound\active.json'))) { $env:TABLETOP_AUDIO_DIR = Join-Path $data 'sound' }
$url = "http://127.0.0.1:$Port/"
Write-Host "Tablebound: $url  (закройте это окно, чтобы остановить)"
if ($Open) {
    # open the browser once the server answers
    Start-Job -ArgumentList $url -ScriptBlock {
        param($u)
        for ($i = 0; $i -lt 60; $i++) {
            try { Invoke-WebRequest "$($u)api/health" -UseBasicParsing -TimeoutSec 1 | Out-Null; Start-Process $u; return } catch { Start-Sleep -Milliseconds 500 }
        }
    } | Out-Null
}
& $py -m uvicorn app.main:create_app --factory --app-dir (Join-Path $root 'backend') --host 127.0.0.1 --port $Port --log-level warning
