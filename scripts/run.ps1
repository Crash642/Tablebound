# Start Tabletop Engine locally: backend serves API, WebSocket and the built frontend.
# Usage: powershell -ExecutionPolicy Bypass -File scripts\run.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw "Не найдено виртуальное окружение: $py. См. README, раздел «Установка»." }
if (-not (Test-Path (Join-Path $root 'frontend\dist\index.html'))) {
    Write-Warning 'Нет frontend\dist — выполните: cd frontend; npm ci; npm run build'
}
Write-Host 'Tabletop Engine: http://127.0.0.1:8000/gm  (проектор: /display)'
& $py -m uvicorn app.main:create_app --factory --app-dir (Join-Path $root 'backend') --host 127.0.0.1 --port 8000
