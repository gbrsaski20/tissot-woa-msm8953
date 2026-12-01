param(
    [ValidateSet("Disable", "Enable")]
    [string]$Action = "Disable",
    [string]$Image = "A:\",
    [string]$LogDir = "C:\Users\Administrator\Desktop\tissot-uefi-backup\12-win-drivers\logs"
)

$ErrorActionPreference = "Stop"

$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$p = New-Object Security.Principal.WindowsPrincipal($id)
if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run this script from an elevated PowerShell."
}

$hive = Join-Path $Image "Windows\System32\config\SYSTEM"
if (-not (Test-Path $hive)) {
    throw "SYSTEM hive not found: $hive"
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$log = Join-Path $LogDir "focaltech-$($Action.ToLower())-$stamp.txt"
$lines = New-Object System.Collections.Generic.List[string]
$key = "HKLM\TISSOT_FT"

function Add-Line([string]$s) {
    Write-Host $s
    $lines.Add($s)
}

$loaded = $false
try {
    & reg.exe load $key $hive 2>&1 | ForEach-Object { Add-Line $_ }
    if ($LASTEXITCODE -ne 0) {
        throw "reg load failed with exit code $LASTEXITCODE"
    }
    $loaded = $true

    $selectKey = "$key\Select"
    $current = 1
    if (Test-Path $selectKey) {
        $cur = (Get-ItemProperty -LiteralPath $selectKey -Name Current -ErrorAction SilentlyContinue).Current
        if ($cur) { $current = [int]$cur }
    }

    $svc = "$key\ControlSet00$current\Services\FocalTechTouch"
    if (-not (Test-Path -LiteralPath $svc)) {
        throw "FocalTechTouch service key not found: $svc"
    }

    $before = (Get-ItemProperty -LiteralPath $svc -Name Start -ErrorAction SilentlyContinue).Start
    $value = if ($Action -eq "Disable") { 4 } else { 3 }
    Set-ItemProperty -LiteralPath $svc -Name Start -Value $value -Type DWord
    $after = (Get-ItemProperty -LiteralPath $svc -Name Start -ErrorAction SilentlyContinue).Start

    Add-Line "ControlSet : ControlSet00$current"
    Add-Line "Service    : FocalTechTouch"
    Add-Line "Start      : $before -> $after"
    if ($Action -eq "Disable") {
        Add-Line "Meaning    : 4 = SERVICE_DISABLED"
    } else {
        Add-Line "Meaning    : 3 = SERVICE_DEMAND_START"
    }
}
finally {
    if ($loaded) {
        & reg.exe unload $key 2>&1 | ForEach-Object { Add-Line $_ }
    }
}

Set-Content -LiteralPath $log -Value $lines -Encoding UTF8
Add-Line "Saved: $log"
