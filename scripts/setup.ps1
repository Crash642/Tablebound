# One-time (and idempotent) setup: Python environment from the lock file + frontend build.
# Safe to run again: it skips what is already up to date. Needs internet only for the first install.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$venv = Join-Path $root 'backend\.venv'
$py = Join-Path $venv 'Scripts\python.exe'
$lock = Join-Path $root 'backend\requirements.lock'
$stamp = Join-Path $venv '.lock-hash'

function Find-Python {
    foreach ($c in @(@('py', '-3'), @('python'))) {
        try {
            $v = & $c[0] $c[1..9] -c 'import sys; print(sys.version_info >= (3, 12))' 2>$null
            if ($v -eq 'True') { return $c }
        } catch { }
    }
    return $null
}

if (-not (Test-Path $py)) {
    $sys = Find-Python
    if (-not $sys) {
        throw 'Не найден Python 3.12 или новее. Установите его с python.org (галочка «Add python.exe to PATH») и запустите снова.'
    }
    Write-Host 'Создаю окружение Python…'
    & $sys[0] $sys[1..9] -m venv $venv
}
$hash = (Get-FileHash $lock -Algorithm SHA256).Hash
if (-not (Test-Path $stamp) -or (Get-Content $stamp -Raw).Trim() -ne $hash) {
    Write-Host 'Устанавливаю зависимости Python (нужен интернет, один раз)…'
    & $py -m pip install --disable-pip-version-check -q -r $lock
    if ($LASTEXITCODE -ne 0) { throw 'Не удалось установить зависимости Python.' }
    Set-Content $stamp $hash
}

$dist = Join-Path $root 'frontend\dist\index.html'
$src = Join-Path $root 'frontend\src'
$needBuild = -not (Test-Path $dist)
if (-not $needBuild) {
    $built = (Get-Item $dist).LastWriteTime
    $needBuild = [bool](Get-ChildItem $src -Recurse -File | Where-Object { $_.LastWriteTime -gt $built } | Select-Object -First 1)
}
if ($needBuild) {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        throw 'Нужна сборка интерфейса, но Node.js не найден. Установите Node.js LTS с nodejs.org и запустите снова.'
    }
    Write-Host 'Собираю интерфейс…'
    Push-Location (Join-Path $root 'frontend')
    try {
        if (-not (Test-Path 'node_modules')) { npm ci --no-audit --no-fund; if ($LASTEXITCODE -ne 0) { throw 'npm ci не удался' } }
        npm run build; if ($LASTEXITCODE -ne 0) { throw 'Сборка интерфейса не удалась' }
    } finally { Pop-Location }
}
Write-Host 'Готово.'
