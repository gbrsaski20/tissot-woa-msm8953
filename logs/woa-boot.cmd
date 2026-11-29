@echo off
setlocal
set LOG=C:\Windows\woa-diag.txt
set PS=powershell -NoProfile -ExecutionPolicy Bypass -Command

echo ===== WOA BOOT DIAG ===== > "%LOG%"
echo date=%DATE% time=%TIME% >> "%LOG%"
echo. >> "%LOG%"

echo --- whoami --- >> "%LOG%"
whoami >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- HKLM\SYSTEM\Setup --- >> "%LOG%"
reg query "HKLM\SYSTEM\Setup" /s >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- HKLM\SYSTEM\Select --- >> "%LOG%"
reg query "HKLM\SYSTEM\Select" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- disks --- >> "%LOG%"
%PS% "Get-Disk | Select-Object Number,FriendlyName,@{n='GB';e={[math]::Round($_.Size/1GB,2)}},BusType,OperationalStatus,PartitionStyle | Format-Table -AutoSize | Out-String -Width 200" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- partitions --- >> "%LOG%"
%PS% "Get-Partition | Select-Object DiskNumber,PartitionNumber,DriveLetter,@{n='GB';e={[math]::Round($_.Size/1GB,3)}},Type | Sort-Object DiskNumber,PartitionNumber | Format-Table -AutoSize | Out-String -Width 200" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- volumes --- >> "%LOG%"
%PS% "Get-Volume | Select-Object DriveLetter,FileSystemLabel,FileSystem,@{n='GB';e={[math]::Round($_.Size/1GB,2)}} | Format-Table -AutoSize | Out-String -Width 200" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- video controllers --- >> "%LOG%"
%PS% "Get-CimInstance Win32_VideoController | Select-Object Name,VideoProcessor,CurrentHorizontalResolution,CurrentVerticalResolution,Status | Format-List | Out-String -Width 200" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- desktop monitors --- >> "%LOG%"
%PS% "Get-CimInstance Win32_DesktopMonitor | Select-Object Name,ScreenWidth,ScreenHeight,Status | Format-List | Out-String -Width 200" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- problem devices --- >> "%LOG%"
%PS% "Get-PnpDevice | Where-Object { $_.Status -ne 'OK' } | Select-Object Status,Class,FriendlyName,InstanceId | Format-Table -AutoSize | Out-String -Width 220" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- storage and usb services --- >> "%LOG%"
reg query "HKLM\SYSTEM\CurrentControlSet\Services\sdbus" >> "%LOG%" 2>&1
reg query "HKLM\SYSTEM\CurrentControlSet\Services\sdstor" >> "%LOG%" 2>&1
reg query "HKLM\SYSTEM\CurrentControlSet\Services\Ufx01000" >> "%LOG%" 2>&1
reg query "HKLM\SYSTEM\CurrentControlSet\Services\usbhub3" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- services running --- >> "%LOG%"
%PS% "Get-Service | Where-Object {$_.Status -eq 'Running'} | Select-Object Name | Format-Wide -Column 4 | Out-String -Width 200" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- automatic services NOT running --- >> "%LOG%"
%PS% "Get-Service | Where-Object {$_.StartType -eq 'Automatic' -and $_.Status -ne 'Running'} | Select-Object Name,Status | Format-Table -AutoSize | Out-String -Width 120" >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- create account --- >> "%LOG%"
net user woa woa /add >> "%LOG%" 2>&1
echo net_user_errorlevel=%ERRORLEVEL% >> "%LOG%"
net localgroup administrators woa /add >> "%LOG%" 2>&1
echo localgroup_errorlevel=%ERRORLEVEL% >> "%LOG%"
net user woa >> "%LOG%" 2>&1
echo. >> "%LOG%"

echo --- heartbeat start --- >> "%LOG%"
set i=0
:loop
set /a i+=1
echo heartbeat %i% %TIME% >> "%LOG%"
ping -n 31 127.0.0.1 >nul
if %i% lss 10 goto loop
echo --- idle finished --- >> "%LOG%"
endlocal
