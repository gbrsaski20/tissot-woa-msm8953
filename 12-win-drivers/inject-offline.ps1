param(
    [string]$Image = "A:\",
    [string]$Stage = "C:\Users\Administrator\Desktop\tissot-uefi-backup\12-win-drivers\offline-inject",
    [string]$LogDir = "C:\Users\Administrator\Desktop\tissot-uefi-backup\12-win-drivers\logs"
)

$ErrorActionPreference = "Stop"

function Assert-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Run this script from an elevated PowerShell."
    }
}

Assert-Admin

if (-not (Test-Path (Join-Path $Image "Windows\System32\winload.efi"))) {
    throw "Offline Windows image not found on $Image. Mount WINTISSOT as $Image first."
}

if (-not (Test-Path $Stage)) {
    throw "Driver staging folder not found: $Stage"
}

$expected = @(
    "FocalTechTouch.inf", "FocalTechTouch.sys", "FocalTechTouch.cat",
    "qci2c850.inf", "qci2c850.sys", "qci2c850.cat",
    "qcgpio850.inf", "qcgpio.sys", "qcgpio.cat",
    "qcusbc850.inf", "qcusbc850.sys", "qcusbc850.cat",
    "QcXhciFilter850.inf", "QcXhciFilter850.sys", "QcXhciFilter850.cat"
)
foreach ($f in $expected) {
    if (-not (Test-Path (Join-Path $Stage $f))) {
        throw "Missing staged driver file: $f"
    }
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$addLog = Join-Path $LogDir "dism-add-drivers-$stamp.log"
$listLog = Join-Path $LogDir "dism-get-drivers-$stamp.txt"
$dism = Join-Path $env:WINDIR "System32\dism.exe"

Write-Host "Offline image : $Image"
Write-Host "Driver stage  : $Stage"
Write-Host "Adding touch + USB host drivers (unsigned/test-signed forced)..."

$dismArgs = @("/Image:$Image", "/Add-Driver", "/Driver:$Stage", "/Recurse", "/ForceUnsigned")
& $dism @dismArgs 2>&1 | Tee-Object -FilePath $addLog
$addExit = $LASTEXITCODE

$dismListArgs = @("/Image:$Image", "/Get-Drivers", "/Format:Table")
& $dism @dismListArgs 2>&1 | Tee-Object -FilePath $listLog

if ($addExit -ne 0) {
    throw "DISM /Add-Driver failed with exit code $addExit. See $addLog"
}

$repo = Join-Path $Image "Windows\System32\DriverStore\FileRepository"
$missing = @()
foreach ($infName in @("FocalTechTouch.inf", "qci2c850.inf", "qcgpio850.inf", "qcusbc850.inf", "QcXhciFilter850.inf")) {
    $base = [IO.Path]::GetFileNameWithoutExtension($infName)
    $hit = Get-ChildItem -LiteralPath $repo -Filter "$base*.inf" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $hit) {
        $missing += $infName
    } else {
        Write-Host "INSTALLED $infName -> $($hit.Name)"
    }
}

if ($missing.Count -gt 0) {
    throw "DriverStore verification failed. Missing: $($missing -join ', '). See $listLog"
}

Write-Host "OK: all 5 driver packages present in offline DriverStore. qcpep intentionally excluded."
Write-Host "Log: $addLog"
Write-Host "Log: $listLog"
