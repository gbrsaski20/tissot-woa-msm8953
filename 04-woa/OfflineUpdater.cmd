@echo off
(NET FILE||(powershell -command Start-Process '%0' -Verb runAs -ArgumentList '%* '&EXIT /B))>NUL 2>&1
pushd "%~dp0" && cd /d "%~dp0"
set "ARCH=%PROCESSOR_ARCHITECTURE%"
if not exist "%~dp0tools\DriverUpdater\%ARCH%\DriverUpdater.exe" set "ARCH=AMD64"
for /f "delims=" %%a in ('powershell -command "Get-WmiObject -Class Win32_LogicalDisk | Where-Object {$_.VolumeName -eq 'WINTISSOT'} | Select-Object -ExpandProperty DeviceID"') do set "DrivePath=%%a"
if not [%DrivePath%]==[] goto start
if [%DrivePath%]==[] echo Automatic WINTISSOT detection failed. Enter Drive Letter manually.
:sdisk
set /P DrivePath=Enter Drive letter of WINTISSOT ^(should be X:^):
if [%DrivePath%]==[] goto sdisk
if not "%DrivePath:~1,1%"==":" set DrivePath=%DrivePath%:
:start
if not exist "%DrivePath%\Windows\" echo Error! Selected Disk "%DrivePath%" doesn't have any Windows installation. ^& pause ^& exit
"%~dp0tools\DriverUpdater\%ARCH%\DriverUpdater.exe" -r "%~sdp0" -d "%~sdp0definitions\Desktop\ARM64\Internal\tissot-minimal.xml" -p "%DrivePath%"
pause
