param(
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
$log = Join-Path $LogDir "enum-check-$stamp.txt"
$lines = New-Object System.Collections.Generic.List[string]
$key = "HKLM\TISSOT_OFFLINE"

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

    $cs = "$key\ControlSet00$current"
    Add-Line "Offline control set: ControlSet00$current"

    Add-Line ""
    Add-Line "== ENUMERATED ACPI DEVICES =="
    $enumRoot = "$cs\Enum\ACPI"
    foreach ($hwid in @("QCOM0220", "QCOM0217", "FTTS8719", "QCOM24BF", "QCOM02D0", "QCOM2430")) {
        $path = Join-Path $enumRoot $hwid
        if (Test-Path -LiteralPath $path) {
            $instances = @(Get-ChildItem -LiteralPath $path -ErrorAction SilentlyContinue)
            Add-Line ("FOUND    {0}  instances={1}" -f $hwid, $instances.Count)
            foreach ($i in $instances) {
                $drv = (Get-ItemProperty -LiteralPath $i.PSPath -Name Driver -ErrorAction SilentlyContinue).Driver
                Add-Line ("         {0}  Driver={1}" -f $i.PSChildName, $drv)
            }
        } else {
            Add-Line ("MISSING  {0}" -f $hwid)
        }
    }

    Add-Line ""
    Add-Line "== ENUMERATED URS DEVICES =="
    $ursRoot = "$cs\Enum\URS"
    foreach ($hwid in @("QCOM0304", "QCOM0305")) {
        $path = Join-Path $ursRoot $hwid
        if (Test-Path -LiteralPath $path) {
            $instances = @(Get-ChildItem -LiteralPath $path -ErrorAction SilentlyContinue)
            Add-Line ("FOUND    {0}  instances={1}" -f $hwid, $instances.Count)
        } else {
            Add-Line ("MISSING  {0}" -f $hwid)
        }
    }

    Add-Line ""
    Add-Line "== DRIVER SERVICES =="
    foreach ($svc in @("qci2c", "qcgpio", "FocalTechTouch", "qcusbc", "QcXhciFilter")) {
        $path = Join-Path "$cs\Services" $svc
        if (Test-Path -LiteralPath $path) {
            $start = (Get-ItemProperty -LiteralPath $path -Name Start -ErrorAction SilentlyContinue).Start
            Add-Line ("FOUND    {0}  Start={1}" -f $svc, $start)
        } else {
            Add-Line ("MISSING  {0}" -f $svc)
        }
    }
}
finally {
    if ($loaded) {
        & reg.exe unload $key 2>&1 | ForEach-Object { Add-Line $_ }
    }
}

Set-Content -LiteralPath $log -Value $lines -Encoding UTF8
Add-Line "Saved: $log"
