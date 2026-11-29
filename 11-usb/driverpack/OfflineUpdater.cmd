@echo off
(NET FILE||(powershell -command Start-Process '%0' -Verb runAs -ArgumentList '%* '&EXIT /B))>NUL 2>&1
pushd "%~dp0" && cd %~dp0
for /f "delims=" %%a in ('powershell -command "Get-WmiObject -Class Win32_LogicalDisk | Where-Object {$_.VolumeName -eq 'WINTISSOT'} | Select-Object -ExpandProperty DeviceID"') do set "DrivePath=%%a"
if not [%DrivePath%]==[] goto start
echo Automatic WINTISSOT detection failed! Enter Drive Letter manually.
:sdisk
set /P DrivePath=Enter Drive letter of WINTISSOT ^(should be X:^):
if [%DrivePath%]==[] goto sdisk
if not "%DrivePath:~1,1%"==":" set DrivePath=%DrivePath%:
:start
if not exist "%DrivePath%\Windows\" echo Error! Selected Disk "%DrivePath%" doesn't have Windows installation. & pause & exit
%~dp0\tools\DriverUpdater\%PROCESSOR_ARCHITECTURE%\DriverUpdater.exe -r %~sdp0 -d %~sdp0definitions\Desktop\ARM64\Internal\tissot-usb.xml -p %DrivePath%
pause
