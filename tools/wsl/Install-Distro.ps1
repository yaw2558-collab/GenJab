# Install Ubuntu 24.04 on WSL2 and create the default user (no admin needed).
# Step 2 of docs/wsl-rocm-setup.md. Run AFTER the reboot from Enable-WSL.ps1.
# NOTE: keep this file ASCII-only (Windows PowerShell 5.1 + no BOM).
param([string]$Username = "", [string]$Distro = "")
$ErrorActionPreference = 'Stop'
$log = Join-Path $PSScriptRoot 'install-distro.log'
function Log($msg) {
  $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg
  $line | Tee-Object -FilePath $log -Append | Out-Host
}
if ($Username -eq "") {
  $Username = ($env:USERNAME.ToLower() -replace '[^a-z0-9_]', '')
  if ($Username -eq "") { $Username = "dev" }
}

Log "=== Install WSL distro (user=$Username) ==="
Log "Updating WSL..."
wsl --update 2>&1 | Out-String | ForEach-Object { Log $_.Trim() }
wsl --set-default-version 2 2>&1 | Out-String | ForEach-Object { Log $_.Trim() }

$candidates = @()
if ($Distro -ne "") { $candidates += $Distro }
$candidates += 'Ubuntu-24.04', 'Ubuntu'
$installed = $null
foreach ($d in $candidates) {
  $list = ((wsl --list --quiet 2>$null | Out-String) -replace "`0", "")
  if ($list -match ("(?m)^" + [regex]::Escape($d) + "\s*$")) {
    Log ("Distro already installed: {0}" -f $d)
    $installed = $d
    break
  }
  Log ("Trying: wsl --install -d {0} ..." -f $d)
  wsl --install -d $d --no-launch 2>&1 | Out-String | ForEach-Object { Log $_.Trim() }
  $list = ((wsl --list --quiet 2>$null | Out-String) -replace "`0", "")
  if ($list -match ("(?m)^" + [regex]::Escape($d) + "\s*$")) {
    $installed = $d
    break
  }
}
if ($installed -eq $null) { Log "RESULT: FAILED - no distro installed"; exit 1 }
Log ("Using distro: {0}" -f $installed)

Log "Creating user (idempotent)..."
wsl -d $installed -u root bash -c "id $Username 2>/dev/null || useradd -m -s /bin/bash $Username" 2>&1 | Out-String | ForEach-Object { Log $_.Trim() }
wsl -d $installed -u root bash -c "for g in sudo render video; do getent group `$g >/dev/null || groupadd `$g; done; usermod -aG sudo,render,video $Username && echo '$Username ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/$Username && chmod 440 /etc/sudoers.d/$Username && printf '[user]\ndefault=$Username\n' > /etc/wsl.conf" 2>&1 | Out-String | ForEach-Object { Log $_.Trim() }
wsl --terminate $installed 2>&1 | Out-Null
$who = ((wsl -d $installed whoami 2>&1 | Out-String) -replace "`0", "").Trim()
Log ("whoami in distro: {0}" -f $who)
wsl -d $installed bash -c "cat /etc/os-release | head -3; uname -r; ls -la /dev/dxg" 2>&1 | Out-String | ForEach-Object { Log $_.Trim() }
if ($who -eq $Username) {
  Log ("RESULT: OK - distro={0} user={1}. Next: run setup-rocm.sh inside WSL (see guide)." -f $installed, $Username)
} else {
  Log "RESULT: FAILED - default user mismatch"; exit 1
}
