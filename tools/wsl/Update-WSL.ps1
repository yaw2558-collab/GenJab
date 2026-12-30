# Update the WSL engine package (needs admin). Run when the GPU adapter
# is missing inside WSL (/dev/dxg exists but rocminfo sees no gfx1151).
# NOTE: keep this file ASCII-only (Windows PowerShell 5.1 + no BOM).
$ErrorActionPreference = 'Stop'
$log = Join-Path $PSScriptRoot 'wsl-update.log'
function Log($msg) {
  $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg
  $line | Tee-Object -FilePath $log -Append | Out-Host
}
Log "=== wsl --update (elevated) ==="
wsl --update 2>&1 | Out-String | ForEach-Object { Log $_.Trim() }
Log "--- wsl --version ---"
$ver = ((wsl --version 2>&1 | Out-String) -replace "`0", "").Trim()
Log $ver
if ($ver -match "not installed") { Log "RESULT: FAILED - WSL package still missing"; exit 1 }
Log "RESULT: OK - next: wsl --shutdown, then re-run setup-rocm.sh"
