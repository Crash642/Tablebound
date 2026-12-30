# Windows build (ADR-0010, docs/DEVELOPMENT.ru.md):
#   frontend build -> PyInstaller onedir -> self-test of the packaged exe -> manifest check -> Inno Setup installer.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File desktop\build.ps1 [-SkipInstaller] [-Stage <new dir>]
#                                                                            [-Compare <earlier manifest.json>]
# Prerequisites: desktop\.venv with backend\requirements.lock + desktop\requirements.txt; Node; Inno Setup 7.
#
# F21 (re-audit of 5b9ff77): every build happens in its OWN new staging folder — the Vite output, PyInstaller's work
# and dist folders and the installer all go there; nothing is reused from an earlier build and nothing in the
# developer's folders is cleaned or deleted. Before the installer is made, desktop\stage_check.py proves that the
# packaged client equals the clean Vite output file by file and that the content equals the git-tracked files, and
# writes the delivery's exact manifest (manifest.json). -Compare checks a second consecutive build against the first.
param([switch]$SkipInstaller, [string]$Stage = '', [string]$Compare = '')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
# The default staging folder sits under desktop\build\, which .gitignore already ignores (a new ignore line would
# collide with an owner's local edit of .gitignore on a fast-forward of main).
if (-not $Stage) { $Stage = Join-Path $PSScriptRoot ('build\stage-' + (Get-Date -Format 'yyyyMMdd-HHmmss')) }
if (Test-Path $Stage) { throw "staging folder $Stage already exists: give a new one (nothing is overwritten)" }
New-Item -ItemType Directory -Path $Stage | Out-Null
$Stage = (Resolve-Path $Stage).Path
$fe = Join-Path $Stage 'frontend-dist'
Write-Host "Staging: $Stage"

Push-Location (Join-Path $root 'frontend')
npx tsc -b
if ($LASTEXITCODE) { throw 'frontend typecheck failed' }
npx vite build --outDir $fe --emptyOutDir
if ($LASTEXITCODE) { throw 'frontend build failed' }
Pop-Location

# A release may bring its own clean Vite distribution, including the art revision marker.
# Keep both outputs. stage_check compares the actual input to the packaged files.
if ($env:TB_RC_CLIENT) {
  if (!(Test-Path -LiteralPath (Join-Path $env:TB_RC_CLIENT 'index.html'))) { throw 'Missing release client' }
  Move-Item -LiteralPath $fe -Destination (Join-Path $Stage 'independent-vite')
  Copy-Item -LiteralPath $env:TB_RC_CLIENT -Destination $fe -Recurse
}

Push-Location $PSScriptRoot
$env:TB_FRONTEND_DIST = $fe
& $py -m PyInstaller --noconfirm --clean --log-level WARN --distpath (Join-Path $Stage 'dist') --workpath (Join-Path $Stage 'work') tablebound.spec
$pyiExit = $LASTEXITCODE
Remove-Item Env:TB_FRONTEND_DIST
if ($pyiExit) { throw 'PyInstaller failed' }
$bundle = Join-Path $Stage 'dist\Tablebound'

# Self-test on a throw-away data dir: WebGL2 in both windows, content bundled, clean shutdown.
$data = Join-Path $Stage 'selftest-data'
$env:TABLETOP_DATA_DIR = $data
$p = Start-Process -FilePath (Join-Path $bundle 'Tablebound.exe') -ArgumentList '--selftest' -Wait -PassThru
Remove-Item Env:TABLETOP_DATA_DIR
Get-Content (Join-Path $data 'selftest.json')
if ($p.ExitCode -ne 0) { throw "self-test failed (exit $($p.ExitCode)), see $data" }

# F21: the delivery holds exactly the clean client and the tracked content (manifest of every file)
$checkArgs = @('stage_check.py', '--bundle', $bundle, '--frontend', $fe, '--content', (Join-Path $root 'backend\content'),
               '--manifest', (Join-Path $Stage 'manifest.json'))
if ($Compare) { $checkArgs += @('--compare', $Compare) }
& $py @checkArgs
if ($LASTEXITCODE) { throw 'the packaged files differ from the clean build (see above)' }

if (-not $SkipInstaller) {
  $iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
            "$env:ProgramFiles\Inno Setup 7\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
  if (-not $iscc) { throw 'Inno Setup 7 (ISCC.exe) not found' }
  & $iscc /Qp "/DSourceDir=$bundle" "/O$(Join-Path $Stage 'installer')" installer.iss
  if ($LASTEXITCODE) { throw 'Inno Setup failed' }
  Get-ChildItem (Join-Path $Stage 'installer\Tablebound-Setup-*.exe') | Select-Object Name, Length
}
Pop-Location
Write-Host "Done: $Stage"
