@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title TISSOT - resume after reboot

set "PT=%~dp0platform-tools\platform-tools"
set "OF=%~dp0OrangeFox-R12.0-Enchanted-tissot-msc.img"
set "PS1=%~dp0INSTALL_FROM_PC.ps1"

if not exist "%OF%" (
  echo ERROR: modded recovery not found:
  echo   %OF%
  pause
  exit /b 1
)

echo ======================================================================
echo  Menunggu HP di fastboot...
echo  (tahan power ~10 detik, lalu volume-down + power sampai fastboot)
echo ======================================================================
:waitfb
"%PT%\fastboot.exe" devices 2>nul | findstr /i fastboot >nul
if errorlevel 1 (
  timeout /t 2 /nobreak >nul
  goto waitfb
)
echo Terdeteksi di fastboot. Booting recovery mod...
"%PT%\fastboot.exe" boot "%OF%"
if errorlevel 1 (
  echo Gagal boot recovery. Cek kabel / coba lagi.
  pause
  exit /b 1
)

echo Menunggu ADB recovery...
:waitadb
"%PT%\adb.exe" devices 2>nul | findstr /i recovery >nul
if errorlevel 1 (
  timeout /t 2 /nobreak >nul
  goto waitadb
)
echo ADB recovery siap.

echo Mengaktifkan mass storage (eMMC)...
"%PT%\adb.exe" shell msc
timeout /t 6 /nobreak >nul

echo Menjalankan installer PowerShell...
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS1%"
pause
