@echo off
(NET FILE||(powershell -command Start-Process '%0' -Verb runAs -ArgumentList '%* '&EXIT /B))>NUL 2>&1
pushd "%~dp0" && cd /d "%~dp0"
cls
echo This will install tissot-minimal drivers on the device where this window runs.
choice /C:yn /M:"Press Y to confirm, N to decline."
IF ERRORLEVEL ==2 exit
IF ERRORLEVEL ==1 GOTO install
:install
set "ARCH=%PROCESSOR_ARCHITECTURE%"
if not exist "%~dp0tools\DriverUpdater\%ARCH%\DriverUpdater.exe" set "ARCH=ARM64"
"%~dp0tools\DriverUpdater\%ARCH%\DriverUpdater.exe" -r "%~sdp0" -d "%~sdp0definitions\Desktop\ARM64\Internal\tissot-minimal.xml"
pause
