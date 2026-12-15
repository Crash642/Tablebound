# Targeted A-06 check in the real WebView2 window (docs/PACKAGING_SPIKE.md#a-06-в-webview2).
# Separate from the general WebGL2 self-test: starts desktop/launcher.py with a throw-away data
# dir and a remote-debugging port, runs e2e/webview2/a06.spec.ts against it over CDP, stops it.
#   powershell -ExecutionPolicy Bypass -File desktop\check_webview2_a06.ps1 [-NoGpu]
# Prerequisites: desktop\.venv, frontend built (npm run build), e2e dependencies installed.
param([switch]$NoGpu, [int]$CdpPort = 9351)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$data = Join-Path $env:TEMP ("tablebound-wv2-" + [guid]::NewGuid())
New-Item -ItemType Directory $data | Out-Null
$wvArgs = "--remote-debugging-port=$CdpPort" + $(if ($NoGpu) { ' --disable-gpu' } else { '' })
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS = $wvArgs
$env:TABLETOP_DATA_DIR = $data
$proc = Start-Process -FilePath (Join-Path $PSScriptRoot '.venv\Scripts\python.exe') `
  -ArgumentList '-W', 'ignore', (Join-Path $PSScriptRoot 'launcher.py') -PassThru
Remove-Item Env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS, Env:TABLETOP_DATA_DIR
try {
  $log = Join-Path $data 'launcher.log'
  $base = $null
  for ($i = 0; $i -lt 120 -and -not $base; $i++) {
    Start-Sleep -Milliseconds 500
    if (Test-Path $log) {
      $m = Select-String -Path $log -Pattern 'backend on (http://127\.0\.0\.1:\d+)' | Select-Object -Last 1
      if ($m) {
        try { Invoke-WebRequest "http://127.0.0.1:$CdpPort/json/version" -UseBasicParsing | Out-Null; $base = $m.Matches[0].Groups[1].Value }
        catch { }
      }
    }
  }
  if (-not $base) { throw 'launcher or WebView2 debugging port did not start' }
  Push-Location (Join-Path $root 'e2e')
  $env:TB_BASE = $base; $env:TB_CDP = "http://127.0.0.1:$CdpPort"
  npx playwright test -c playwright.webview2.config.ts
  $code = $LASTEXITCODE
  Pop-Location
  exit $code
} finally {
  # stop the launcher and its WebView2 processes (identified by our data dir / process tree)
  Get-CimInstance Win32_Process | Where-Object {
    $_.ProcessId -eq $proc.Id -or $_.ParentProcessId -eq $proc.Id -or ($_.CommandLine -and $_.CommandLine.Contains($data))
  } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
