#Requires -RunAsAdministrator
<#
.SYNOPSIS
  Enable the Windows features required for WSL2 (must run as Admin).
  Step 1 of docs/wsl-rocm-setup.md - works on this PC and the home PC.
  NOTE: keep this file ASCII-only so Windows PowerShell 5.1 parses it
  correctly regardless of file encoding (no BOM).
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File tools\wsl\Enable-WSL.ps1
#>
$ErrorActionPreference = 'Stop'
$log = Join-Path $PSScriptRoot 'enable-wsl.log'
function Log($msg) {
  $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg
  $line | Tee-Object -FilePath $log -Append | Out-Host
}

Log "=== Enable WSL2 features ==="
foreach ($f in 'Microsoft-Windows-Subsystem-Linux', 'VirtualMachinePlatform') {
  Log ("Enabling {0} ..." -f $f)
  $out = dism /online /enable-feature /featurename:$f /all /norestart 2>&1 | Out-String
  Log ($out.Trim())
}
$reboot = $false
foreach ($f in 'Microsoft-Windows-Subsystem-Linux', 'VirtualMachinePlatform') {
  $feat = Get-WindowsOptionalFeature -Online -FeatureName $f
  Log ("{0}: State={1} RestartNeeded={2}" -f $f, $feat.State, $feat.RestartNeeded)
  if ($feat.RestartNeeded) { $reboot = $true }
}
if (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') {
  Log "RebootPending flag present"
  $reboot = $true
}
if ($reboot) {
  Log "RESULT: REBOOT_REQUIRED=YES - restart Windows, then run Install-Distro.ps1"
} else {
  Log "RESULT: REBOOT_REQUIRED=NO - continue with Install-Distro.ps1"
}
