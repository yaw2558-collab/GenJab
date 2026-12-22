<# อัปเดต sd-cli (stable-diffusion.cpp) สำหรับ GenJab
 - ดาวน์โหลดบิลด์ Vulkan (+ ROCm) ของรุ่นที่ระบุจาก GitHub releases
 - แตกไฟล์ลง sdcli-<รุ่น>/ และ sdcli-rocm-<รุ่น>/ ข้างสคริปต์นี้
   (generate.py เจอโฟลเดอร์ใหม่อัตโนมัติ ไม่ต้องแก้โค้ด)
 - รีเฟรช sdcli-help.txt จากบิลด์ Vulkan ตัวใหม่
วิธีใช้: คลิกขวา > Run with PowerShell (ต้องรันที่เน็ตออกถึง github.com ได้)
ตัวอย่าง: .\update-sdcli.ps1                 (รุ่นดีฟอลต์ล่าสุดที่เทสมา)
           .\update-sdcli.ps1 -Tag master-1158-b3319c0 -Force
#>
param(
    [string]$Tag = "master-1158-b3319c0",
    [string]$RocmRuntime = "10.1.0",
    [switch]$VulkanOnly,
    [switch]$Force
)
$ErrorActionPreference = "Stop"
$Base = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($Tag -notmatch "^master-(\d+)-([0-9a-f]+)$") { throw "Tag ไม่ถูกฟอร์แมต: $Tag (เช่น master-1158-b3319c0)" }
$Num, $Sha = $Matches[1], $Matches[2]
$RelUrl = "https://github.com/leejet/stable-diffusion.cpp/releases/tag/$Tag"

function Get-SdZip([string]$Asset, [string]$DestDir) {
    $dl = Join-Path $DestDir "dl"
    New-Item -ItemType Directory $dl -Force | Out-Null
    $zip = Join-Path $dl $Asset
    if (-not (Test-Path $zip)) {
        $url = "https://github.com/leejet/stable-diffusion.cpp/releases/download/$Tag/$Asset"
        Write-Host "ดาวน์โหลด $Asset ..."
        try {
            Invoke-WebRequest -Uri $url -OutFile $zip
        } catch {
            throw "โหลดไม่ได้: $url`nตรวจชื่อไฟล์ที่ $RelUrl (โดยเฉพาะเลข ROCm runtime) แล้วลองใหม่ด้วย -RocmRuntime"
        }
    } else {
        Write-Host "มี $zip แล้ว — ข้ามการดาวน์โหลด"
    }
    return $zip
}

function Install-SdZip([string]$ZipPath, [string]$EngineDir) {
    $bin = Join-Path $EngineDir "bin"
    if ((Test-Path $bin) -and -not $Force) {
        throw "$EngineDir มีอยู่แล้ว — ลบโฟลเดอร์เดิมก่อน หรือรันใหม่ด้วย -Force"
    }
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("genjab-sdcli-" + [IO.Path]::GetRandomFileName())
    Expand-Archive -Path $ZipPath -DestinationPath $tmp -Force
    if (Test-Path (Join-Path $tmp "bin\sd-cli.exe")) { $src = Join-Path $tmp "bin" }
    elseif (Test-Path (Join-Path $tmp "sd-cli.exe")) { $src = $tmp }
    else {
        $found = Get-ChildItem $tmp -Recurse -Filter "sd-cli.exe" | Select-Object -First 1
        if (-not $found) { throw "ใน $ZipPath ไม่มี sd-cli.exe" }
        $src = $found.DirectoryName
    }
    New-Item -ItemType Directory $bin -Force | Out-Null
    Copy-Item (Join-Path $src "*") $bin -Recurse -Force
    Remove-Item $tmp -Recurse -Force
    $cli = Join-Path $bin "sd-cli.exe"
    Write-Host "ตรวจ: $cli"
    & $cli --help 2>&1 | Select-Object -First 2
}

$vulkanAsset = "sd-master-$Sha-bin-win-vulkan-x64.zip"
$vulkanDir = Join-Path $Base "sdcli-$Num"
Install-SdZip (Get-SdZip $vulkanAsset $vulkanDir) $vulkanDir
& (Join-Path $vulkanDir "bin\sd-cli.exe") --help 2>&1 | Out-File (Join-Path $Base "sdcli-help.txt") -Encoding utf8
Write-Host "รีเฟรช sdcli-help.txt แล้ว"

if (-not $VulkanOnly) {
    $rocmAsset = "sd-master-$Sha-bin-win-rocm-$RocmRuntime-x64.zip"
    Install-SdZip (Get-SdZip $rocmAsset (Join-Path $Base "sdcli-rocm-$Num")) (Join-Path $Base "sdcli-rocm-$Num")
    Write-Host "หมายเหตุ: สาย ROCm ต้องลง HIP SDK ก่อนถึงรันได้ (เครื่องนี้มี 7.2 แล้ว)"
}
Write-Host "เสร็จ — เปิด GenJab เมนู engine จะมี Alt ($Num) / ROCm ให้เลือกเอง"
