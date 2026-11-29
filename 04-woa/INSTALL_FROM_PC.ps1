#Requires -RunAsAdministrator
<#
  TISSOT / Xiaomi Mi A1 - apply Windows ARM64 to the phone's WIN partition.
  Run only after the phone is in USB mass-storage mode and Windows sees it
  as a ~58 GB removable/USB disk.

  The script identifies the phone by disk size and model, then finds:
    ESP  = GPT type c12a7328-f81f-11d2-ba4b-00a0c93ec93b
    WIN  = largest basic-data partition on that disk
  It formats only those two partitions, applies image index 6, injects the
  tissot-minimal driver set, and creates the UEFI boot entry.
#>

$ErrorActionPreference = 'Stop'

$Esd = 'C:\Users\Administrator\Downloads\22000.318.211104-1236.co_release_svc_refresh_CLIENTCONSUMER_RET_A64FRE_en-us.esd'
$Updater = 'C:\Users\Administrator\WorkBuddy AI\2026-11-25-21-51-48\tissot-uefi\tools\woa-tissot\OfflineUpdater.cmd'
$Dism = Join-Path $env:WINDIR 'System32\dism.exe'

if (-not (Test-Path $Esd)) { throw "ESD not found: $Esd" }

Write-Host '=== Disks visible to Windows ===' -ForegroundColor Cyan
Get-Disk | Sort-Object Number |
    Format-Table Number, FriendlyName, @{n='SizeGB';e={[math]::Round($_.Size/1GB,1)}}, BusType, PartitionStyle -AutoSize

# Phone: ~58 GB, USB, not the system disk.
$candidates = Get-Disk | Where-Object {
    $_.BusType -eq 'USB' -and
    $_.Size -gt 50GB -and $_.Size -lt 70GB -and
    -not $_.IsSystem -and -not $_.IsBoot
}

if ($candidates.Count -ne 1) {
    Write-Host 'Could not uniquely identify the phone disk.' -ForegroundColor Yellow
    Write-Host 'Expected one USB disk of about 58 GB (MMC RH64AB).'
    $candidates | Format-Table Number, FriendlyName, @{n='SizeGB';e={[math]::Round($_.Size/1GB,1)}} -AutoSize
    throw 'Aborting: select the disk manually if needed.'
}

$disk = $candidates[0]
Write-Host ("Phone disk: #{0} {1} ({2:N1} GB)" -f $disk.Number, $disk.FriendlyName, ($disk.Size/1GB)) -ForegroundColor Green

$parts = Get-Partition -DiskNumber $disk.Number
$esp = $parts | Where-Object { $_.GptType -eq '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}' } | Select-Object -First 1
$win = $parts | Where-Object { $_.GptType -eq '{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}' } |
       Sort-Object Size -Descending | Select-Object -First 1

if (-not $esp) { throw 'ESP partition not found on phone disk.' }
if (-not $win) { throw 'Windows (basic data) partition not found on phone disk.' }

Write-Host ("ESP: partition {0}, {1:N0} MB" -f $esp.PartitionNumber, ($esp.Size/1MB))
Write-Host ("WIN: partition {0}, {1:N1} GB" -f $win.PartitionNumber, ($win.Size/1GB))

if ($win.Size -lt 20GB) {
    throw 'WIN partition is smaller than 20 GB; refusing to apply the image.'
}

Write-Host ''
Write-Host 'THIS WILL ERASE THE ESP AND WIN PARTITIONS ON THE PHONE.' -ForegroundColor Red
$answer = Read-Host 'Type YES to continue'
if ($answer -cne 'YES') { Write-Host 'Aborted.'; return }

# Free letters S: and W: if they are taken by something else.
foreach ($letter in 'S','W') {
    $existing = Get-Partition | Where-Object { $_.DriveLetter -eq $letter }
    if ($existing) {
        Write-Host "Drive $letter`: is already in use; removing its letter from the phone disk only."
        if ($existing.DiskNumber -eq $disk.Number) {
            Remove-PartitionAccessPath -DiskNumber $disk.Number -PartitionNumber $existing.PartitionNumber -AccessPath "$letter`:\" -ErrorAction SilentlyContinue
        } else {
            throw "Drive letter $letter`: is used by another disk. Free it and rerun."
        }
    }
}

Write-Host 'Formatting ESP as FAT32...' -ForegroundColor Cyan
Format-Volume -Partition $esp -FileSystem FAT32 -NewFileSystemLabel 'ESPTISSOT' -Confirm:$false -Force | Out-Null
Add-PartitionAccessPath -DiskNumber $disk.Number -PartitionNumber $esp.PartitionNumber -AssignDriveLetter -ErrorAction SilentlyContinue | Out-Null
$esp = Get-Partition -DiskNumber $disk.Number -PartitionNumber $esp.PartitionNumber
if (-not $esp.DriveLetter) { Set-Partition -DiskNumber $disk.Number -PartitionNumber $esp.PartitionNumber -NewDriveLetter 'S' }
elseif ($esp.DriveLetter -ne 'S') { Set-Partition -DiskNumber $disk.Number -PartitionNumber $esp.PartitionNumber -NewDriveLetter 'S' }
$espLetter = (Get-Partition -DiskNumber $disk.Number -PartitionNumber $esp.PartitionNumber).DriveLetter

Write-Host 'Formatting WIN as NTFS...' -ForegroundColor Cyan
Format-Volume -Partition $win -FileSystem NTFS -NewFileSystemLabel 'WINTISSOT' -Confirm:$false -Force | Out-Null
Add-PartitionAccessPath -DiskNumber $disk.Number -PartitionNumber $win.PartitionNumber -AssignDriveLetter -ErrorAction SilentlyContinue | Out-Null
$win = Get-Partition -DiskNumber $disk.Number -PartitionNumber $win.PartitionNumber
if (-not $win.DriveLetter) { Set-Partition -DiskNumber $disk.Number -PartitionNumber $win.PartitionNumber -NewDriveLetter 'W' }
elseif ($win.DriveLetter -ne 'W') { Set-Partition -DiskNumber $disk.Number -PartitionNumber $win.PartitionNumber -NewDriveLetter 'W' }
$winLetter = (Get-Partition -DiskNumber $disk.Number -PartitionNumber $win.PartitionNumber).DriveLetter

Write-Host ("Applying image to {0}:\ ..." -f $winLetter) -ForegroundColor Cyan
& $Dism /Apply-Image /ImageFile:"$Esd" /index:6 /ApplyDir:"$winLetter`:\"
if ($LASTEXITCODE -ne 0) { throw "DISM failed with $LASTEXITCODE" }

Write-Host 'Injecting tissot-minimal drivers...' -ForegroundColor Cyan
if (Test-Path $Updater) {
    & cmd.exe /c "`"$Updater`""
} else {
    Write-Warning "OfflineUpdater not found: $Updater"
}

Write-Host 'Creating UEFI boot entry...' -ForegroundColor Cyan
& bcdboot "$winLetter`:\Windows" /s "$espLetter`:" /f UEFI
if ($LASTEXITCODE -ne 0) { throw "bcdboot failed with $LASTEXITCODE" }

$bcd = "$espLetter`:\EFI\Microsoft\BOOT\BCD"
& bcdedit /store $bcd /set '{default}' testsigning on
& bcdedit /store $bcd /set '{default}' nointegritychecks on
& bcdedit /store $bcd /set '{default}' recoveryenabled no
& bcdedit /store $bcd /set '{default}' bootstatuspolicy IgnoreAllFailures

Write-Host ''
Write-Host 'DONE. Reboot the phone to UEFI:' -ForegroundColor Green
Write-Host '  fastboot boot boot-tissot-debug-keyfix41-bootmenu.img'
Write-Host 'and choose Windows Boot Manager.'
