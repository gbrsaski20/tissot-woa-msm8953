@echo off
setlocal
set LOG=C:\Windows\woa-diag.txt
set WL=HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon

echo ===== WOA BOOT DIAG ===== > "%LOG%"
echo date=%DATE% time=%TIME% >> "%LOG%"
whoami >> "%LOG%" 2>&1

echo --- create account --- >> "%LOG%"
net user woa woa /add >> "%LOG%" 2>&1
echo net_user=%ERRORLEVEL% >> "%LOG%"
net localgroup administrators woa /add >> "%LOG%" 2>&1
echo localgroup=%ERRORLEVEL% >> "%LOG%"
net user woa >> "%LOG%" 2>&1

echo --- autologon --- >> "%LOG%"
reg add "%WL%" /v AutoAdminLogon /t REG_SZ /d 1 /f >> "%LOG%" 2>&1
reg add "%WL%" /v DefaultUserName /t REG_SZ /d woa /f >> "%LOG%" 2>&1
reg add "%WL%" /v DefaultPassword /t REG_SZ /d woa /f >> "%LOG%" 2>&1
reg add "%WL%" /v DefaultDomainName /t REG_SZ /d "%COMPUTERNAME%" /f >> "%LOG%" 2>&1
echo autologon_rc=%ERRORLEVEL% >> "%LOG%"

echo --- finish setup state --- >> "%LOG%"
reg add "HKLM\SYSTEM\Setup" /v SetupPhase /t REG_DWORD /d 0 /f >> "%LOG%" 2>&1
reg add "HKLM\SYSTEM\Setup" /v SetupType /t REG_DWORD /d 0 /f >> "%LOG%" 2>&1
reg add "HKLM\SYSTEM\Setup" /v SetupShutdownRequired /t REG_DWORD /d 0 /f >> "%LOG%" 2>&1
reg add "HKLM\SYSTEM\Setup" /v SystemSetupInProgress /t REG_DWORD /d 0 /f >> "%LOG%" 2>&1
reg add "HKLM\SYSTEM\Setup" /v OOBEInProgress /t REG_DWORD /d 0 /f >> "%LOG%" 2>&1
reg add "HKLM\SYSTEM\Setup" /v CmdLine /t REG_SZ /d "" /f >> "%LOG%" 2>&1
reg add "HKLM\SYSTEM\Setup\Status\SysprepStatus" /v GeneralizationState /t REG_DWORD /d 7 /f >> "%LOG%" 2>&1
reg add "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Setup\State" /v ImageState /t REG_SZ /d IMAGE_STATE_COMPLETE /f >> "%LOG%" 2>&1
echo state_rc=%ERRORLEVEL% >> "%LOG%"

echo --- readback Setup --- >> "%LOG%"
reg query "HKLM\SYSTEM\Setup" >> "%LOG%" 2>&1
reg query "HKLM\SYSTEM\Setup\Status\SysprepStatus" >> "%LOG%" 2>&1
reg query "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Setup\State" >> "%LOG%" 2>&1

echo --- heartbeat --- >> "%LOG%"
set i=0
:loop
set /a i+=1
echo hb %i% %TIME% >> "%LOG%"
ping -n 31 127.0.0.1 >nul
if %i% lss 6 goto loop
echo --- end --- >> "%LOG%"
endlocal
