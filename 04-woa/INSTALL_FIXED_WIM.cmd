@echo off
setlocal EnableExtensions EnableDelayedExpansion
(NET FILE||(powershell -command Start-Process '%0' -Verb runAs -ArgumentList '%* '&EXIT /B))>NUL 2>&1
cd /d "%~dp0"
title TISSOT - pasang boot.wim dengan startnet.cmd yang benar

set "NEW=%~dp0winpe\boot-startnet-fixed.wim"
set "BAK=%~dp0backup-tissot-20261127\boot.wim.before-startnet-fix"
set "DP=%TEMP%\tissot_wim_diskpart.txt"

echo ======================================================================
echo  TISSOT / Xiaomi Mi A1 - ganti sources\boot.wim di p52 (ESP)
echo ======================================================================
echo.
echo  Skrip ini HANYA menyalin satu file. TIDAK format, TIDAK hapus partisi.
echo.
echo  SYARAT:
echo   1. HP sudah di OrangeFox recovery
echo   2. Di recovery sudah dijalankan:  adb shell msc
echo   3. PC mendeteksi disk HP (muncul di Disk Management)
echo.
echo  Yang akan dilakukan:
echo   - backup boot.wim lama ke PC (%BAK%)
echo   - salin winpe\boot-startnet-fixed.wim ke  ESP:\sources\boot.wim
echo.
pause

if not exist "%NEW%" (
  echo ERROR: file baru tidak ada: %NEW%
  pause
  exit /b 1
)

echo.
echo --- Langkah 1: daftar disk ---
echo     Catat NOMOR DISK HP (biasanya disk removable / ~32 GB).
echo.
diskpart
echo.
set /p DISKNUM="Nomor disk HP: "
if not defined DISKNUM goto :abort

>  "%DP%" echo select disk %DISKNUM%
>> "%DP%" echo list partition
>> "%DP%" echo list volume
diskpart /s "%DP%"
echo.
echo  Cari partisi FAT32 sekitar 480-512 MB (label ESPTISSOT) = p52.
echo  JANGAN lanjut kalau ragu - salah disk merusak data PC.
echo.
set /p ESPNUM="Nomor partisi ESP (p52): "
if not defined ESPNUM goto :abort

echo.
echo --- Langkah 2: verifikasi ukuran partisi ESP ---
>  "%DP%" echo select disk %DISKNUM%
>> "%DP%" echo select partition %ESPNUM%
>> "%DP%" echo detail partition
diskpart /s "%DP%"
echo.
set /p CONFIRM="Partisi di atas benar FAT32 ~480-512 MB? Ketik YA: "
if /I not "%CONFIRM%"=="YA" goto :abort

echo.
echo --- Langkah 3: mount ESP sebagai S: ---
>  "%DP%" echo select disk %DISKNUM%
>> "%DP%" echo select partition %ESPNUM%
>> "%DP%" echo assign letter=S
diskpart /s "%DP%"

if not exist S:\sources\boot.wim (
  echo ERROR: S:\sources\boot.wim tidak ditemukan.
  echo        Mungkin nomor partisi salah, atau HP belum masuk MSC mode.
  goto :cleanup
)

echo.
echo --- Langkah 4: backup boot.wim lama ke PC ---
if not exist "%~dp0backup-tissot-20261127" md "%~dp0backup-tissot-20261127"
if not exist "%BAK%" copy /Y S:\sources\boot.wim "%BAK%"
if errorlevel 1 (
  echo ERROR: backup gagal. Tidak melanjutkan.
  goto :cleanup
)
echo Backup OK: %BAK%

echo.
echo --- Langkah 5: salin boot.wim baru ---
copy /Y "%NEW%" S:\sources\boot.wim
if errorlevel 1 (
  echo ERROR: copy gagal. Yang lama masih ada di backup.
  goto :cleanup
)
echo Copy OK.

echo.
echo --- Verifikasi ---
dir S:\sources\boot.wim
fc /B "%NEW%" S:\sources\boot.wim
if errorlevel 1 echo PERINGATAN: fc beda - cek lagi.

:cleanup
echo.
echo --- Langkah 6: lepas letter S: ---
>  "%DP%" echo select volume S
>> "%DP%" echo remove letter=S
diskpart /s "%DP%" >nul 2>&1

echo.
echo SELESAI. Sekarang:
echo   1. Matikan MSC di recovery (atau reboot ke fastboot)
echo   2. fastboot boot C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix54-usb-vbus.img
echo   3. WinPE harus langsung menjalankan install TANPA perlu mengetik
echo.
pause
exit /b 0

:abort
echo Dibatalkan. Tidak ada yang diubah.
pause
exit /b 1
