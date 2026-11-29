<#
pull-oobe-logs.ps1 - tarik log OOBE dari partisi Windows ponsel lewat TWRP MSC.

Prasyarat: ponsel sudah di TWRP (adb jalan), image TWRP yang dipakai adalah
05-logs/twrp-msc-boot.img (punya /sbin/msc).

Contoh:
  .\pull-oobe-logs.ps1
  .\pull-oobe-logs.ps1 -DiskNumber 3 -PartitionNumber 53 -Letter X

Hasil disalin ke 05-logs\pull-<timestamp>\ dengan nama asli.
Tidak menulis apa pun ke ponsel.
#>
[CmdletBinding()]
param(
    [int]$DiskNumber = 3,
    [int]$PartitionNumber = 53,
    [string]$Letter = 'X',
    [string]$OutRoot = ''
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (-not $OutRoot) { $OutRoot = Join-Path $repo '05-logs' }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$dest = Join-Path $OutRoot "pull-$stamp"
New-Item -ItemType Directory -Force -Path $dest | Out-Null

function Say($m) { Write-Host "[pull] $m" }

# --- 1. pastikan adb melihat device -----------------------------------------
Say 'menunggu adb device...'
$ok = $false
for ($i = 0; $i -lt 40; $i++) {
    $dev = (& adb devices) 2>$null | Select-String -Pattern "`tdevice$"
    if ($dev) { $ok = $true; break }
    Start-Sleep -Seconds 3
}
if (-not $ok) { throw 'adb tidak menemukan device. Pastikan ponsel di TWRP dan MSC belum aktif.' }

# --- 2. nyalakan mass storage gadget ---------------------------------------
Say 'menyalakan /sbin/msc'
& adb shell "setsid /sbin/msc </dev/null >/dev/null 2>&1 &" 2>$null | Out-Null
Start-Sleep -Seconds 8

# --- 3. tunggu disk muncul -------------------------------------------------
Say "menunggu disk $DiskNumber muncul..."
$disk = $null
for ($i = 0; $i -lt 20; $i++) {
    $disk = Get-Disk -Number $DiskNumber -ErrorAction SilentlyContinue
    if ($disk) { break }
    Start-Sleep -Seconds 2
}
if (-not $disk) {
    Say 'disk tidak ditemukan. Disk yang ada:'
    Get-Disk | Select-Object Number, FriendlyName, @{n='GB';e={[math]::Round($_.Size/1GB,1)}} | Format-Table | Out-String | Write-Host
    throw "disk $DiskNumber tidak muncul"
}
Say ("disk {0}: {1} ({2} GB)" -f $disk.Number, $disk.FriendlyName, [math]::Round($disk.Size/1GB,1))

# --- 4. pasang drive letter ------------------------------------------------
$part = Get-Partition -DiskNumber $DiskNumber -PartitionNumber $PartitionNumber
if ($part.DriveLetter) {
    $Letter = [string]$part.DriveLetter
    Say "partisi sudah punya letter $Letter"
} else {
    $busy = Get-Partition | Where-Object { $_.DriveLetter -eq $Letter }
    if ($busy) {
        Say "letter $Letter dipakai disk $($busy.DiskNumber) part $($busy.PartitionNumber); melepas"
        Remove-PartitionAccessPath -DiskNumber $busy.DiskNumber -PartitionNumber $busy.PartitionNumber -AccessPath "$Letter`:\" -ErrorAction SilentlyContinue
    }
    Set-Partition -DiskNumber $DiskNumber -PartitionNumber $PartitionNumber -NewDriveLetter $Letter
    Say "letter $Letter dipasang"
}

$win = "$Letter`:\Windows"

# --- 5. tarik berkas -------------------------------------------------------
$files = @(
    'Windows\ntbtlog.txt',
    'Windows\Panther\setupact.log',
    'Windows\Panther\setuperr.log',
    'Windows\Panther\UnattendGC\setupact.log',
    'Windows\Panther\UnattendGC\setuperr.log',
    'Windows\System32\config\SYSTEM',
    'Windows\System32\Sysprep\ActionFiles\Specialize.xml'
)

foreach ($rel in $files) {
    $src = "$Letter`:\" + $rel
    if (-not (Test-Path -LiteralPath $src)) { Say "TIDAK ADA  $rel"; continue }
    $name = ($rel -replace '\\', '_')
    try {
        Copy-Item -LiteralPath $src -Destination (Join-Path $dest $name) -Force
        $len = (Get-Item -LiteralPath (Join-Path $dest $name)).Length
        $mt = (Get-Item -LiteralPath $src).LastWriteTime
        Say ("OK  {0,-42} {1,10} B  mtime {2}" -f $rel, $len, $mt)
    } catch {
        Say "GAGAL     $rel -> $($_.Exception.Message)"
    }
}

# --- 6. lepas letter -------------------------------------------------------
Remove-PartitionAccessPath -DiskNumber $DiskNumber -PartitionNumber $PartitionNumber -AccessPath "$Letter`:\" -ErrorAction SilentlyContinue
Say "letter $Letter dilepas"

Say "selesai: $dest"
Get-ChildItem -LiteralPath $dest | Select-Object Name, Length, LastWriteTime | Format-Table | Out-String | Write-Host
