# G0.P packaging spike build (docs/PACKAGING_SPIKE.md):
#   frontend build -> PyInstaller onedir -> self-test of the packaged exe -> Inno Setup installer.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File desktop\build.ps1 [-SkipInstaller]
# Prerequisites: desktop\.venv with backend\requirements.lock + desktop\requirements.txt; Node; Inno Setup 7.
param([switch]$SkipInstaller)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'

Push-Location (Join-Path $root 'frontend')
npm run build
if ($LASTEXITCODE) { throw 'frontend build failed' }
Pop-Location

Push-Location $PSScriptRoot
& $py -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build tablebound.spec
if ($LASTEXITCODE) { throw 'PyInstaller failed' }

# Self-test on a throw-away data dir: WebGL2 in both windows, content bundled, clean shutdown.
$data = Join-Path $env:TEMP ("tablebound-selftest-" + [guid]::NewGuid())
$env:TABLETOP_DATA_DIR = $data
$p = Start-Process -FilePath 'dist\Tablebound\Tablebound.exe' -ArgumentList '--selftest' -Wait -PassThru
Remove-Item Env:TABLETOP_DATA_DIR
Get-Content (Join-Path $data 'selftest.json')
if ($p.ExitCode -ne 0) { throw "self-test failed (exit $($p.ExitCode)), see $data" }

if (-not $SkipInstaller) {
  $iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
            "$env:ProgramFiles\Inno Setup 7\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
  if (-not $iscc) { throw 'Inno Setup 7 (ISCC.exe) not found' }
  & $iscc /Qp installer.iss
  if ($LASTEXITCODE) { throw 'Inno Setup failed' }
  Get-ChildItem dist\Tablebound-Setup-*.exe | Select-Object Name, Length
}
Pop-Location
