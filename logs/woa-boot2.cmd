@echo off
setlocal
set LOG=C:\Windows\woa-diag2.txt
set PS=powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command

echo ===== WOA DIAG 2 ===== > "%LOG%"
echo date=%DATE% %TIME% >> "%LOG%"
whoami >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- disks --- >> "%LOG%"
%PS% "Get-Disk | Select-Object Number,FriendlyName,SerialNumber,@{n='GB';e={[math]::Round($_.Size/1GB,2)}},BusType,OperationalStatus,PartitionStyle,HealthStatus | Format-Table -AutoSize | Out-String -Width 220" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- partitions --- >> "%LOG%"
%PS% "Get-Partition | Select-Object DiskNumber,PartitionNumber,DriveLetter,@{n='GB';e={[math]::Round($_.Size/1GB,3)}},Type | Sort-Object DiskNumber,PartitionNumber | Format-Table -AutoSize | Out-String -Width 200" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- volumes --- >> "%LOG%"
%PS% "Get-Volume | Select-Object DriveLetter,FileSystemLabel,FileSystem,@{n='GB';e={[math]::Round($_.Size/1GB,2)}} | Format-Table -AutoSize | Out-String -Width 160" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- USB controllers (CIM) --- >> "%LOG%"
%PS% "Get-CimInstance Win32_USBController | Select-Object Name,DeviceID,Status,ConfigManagerErrorCode | Format-List | Out-String -Width 220" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- USB hubs (CIM) --- >> "%LOG%"
%PS% "Get-CimInstance Win32_USBHub | Select-Object Name,DeviceID,Status | Format-List | Out-String -Width 220" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- video controller --- >> "%LOG%"
%PS% "Get-CimInstance Win32_VideoController | Select-Object Name,VideoProcessor,CurrentHorizontalResolution,CurrentVerticalResolution,Status,ConfigManagerErrorCode | Format-List | Out-String -Width 220" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- problem devices --- >> "%LOG%"
%PS% "Get-PnpDevice | Where-Object { $_.Status -ne 'OK' } | Select-Object Status,Class,FriendlyName,InstanceId | Format-Table -AutoSize | Out-String -Width 240" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- USB class devices --- >> "%LOG%"
%PS% "Get-PnpDevice -Class USB -ErrorAction SilentlyContinue | Select-Object Status,FriendlyName,InstanceId | Format-Table -AutoSize | Out-String -Width 240" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- storage / display classes --- >> "%LOG%"
%PS% "Get-PnpDevice -Class SCSIAdapter,HDC,Display,System -ErrorAction SilentlyContinue | Select-Object Status,Class,FriendlyName,InstanceId | Format-Table -AutoSize | Out-String -Width 240" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- services of interest --- >> "%LOG%"
for %%S in (usbhub3 usbxhci Ufx01000 usbccgp usbvideo sdbus sdstor disk BasicDisplay BasicRender) do reg query "HKLM\SYSTEM\CurrentControlSet\Services\%%S" /v Start >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- ACPI enum (device ids Windows sees) --- >> "%LOG%"
%PS% "Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Enum\ACPI' -ErrorAction SilentlyContinue | Select-Object -ExpandProperty PSChildName | Out-String -Width 200" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- done --- >> "%LOG%"
endlocal
