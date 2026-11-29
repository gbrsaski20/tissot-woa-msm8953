@echo off
setlocal EnableExtensions
(NET FILE||(powershell -command Start-Process '%0' -Verb runAs -ArgumentList '%* '&EXIT /B))>NUL 2>&1
cd /d "%~dp0"
title TISSOT - install Windows ARM dari PC (mass storage)

set "ESD=C:\Users\Administrator\Downloads\22000.318.211104-1236.co_release_svc_refresh_CLIENTCONSUMER_RET_A64FRE_en-us.esd"
set "UPDATER=C:\Users\Administrator\WorkBuddy AI\2026-11-25-21-51-48\tissot-uefi\tools\woa-tissot\OfflineUpdater.cmd"
set "DP=%TEMP%\tissot_install_diskpart.txt"

echo ======================================================================
echo  TISSOT / Xiaomi Mi A1 - INSTALL WINDOWS ARM DARI PC
echo ======================================================================
echo.
echo  SYARAT SEBELUM SCRIPT INI:
echo   1. SUDAH backup fsc, fsg, modemst1, modemst2, boot.img
echo   2. SUDAH partisi di OrangeFox: esp 512MB, pe 2GB, win sisa
echo      (userdata 30GB, esp 30-30.5GB, pe 30.5-32.5GB, win 32.5GB-akhir)
echo   3. HP di recovery OrangeFox, sudah jalankan: adb shell msc
echo   4. PC mendeteksi disk HP (cek di Disk Management / diskpart)
echo.
echo  PERINGATAN: script ini AKAN FORMAT partisi ESP dan WIN di disk pilihan.
echo  Salah memilih disk = data PC bisa hilang. Baca setiap prompt.
echo.
pause

if not exist "%ESD%" (
  echo ERROR: file ESD tidak ditemukan:
  echo   %ESD%
  pause
  exit /b 1
)

echo.
echo --- Langkah 1: lihat daftar disk di PC ---
echo     Ketik: list disk  lalu catat nomor disk HP, lalu ketik: exit
echo.
diskpart
echo.
set /p DISKNUM="Masukkan NOMOR DISK HP (dari 'list disk' di atas): "
if "%DISKNUM%"=="" goto :abort

echo.
echo --- Langkah 2: lihat partisi di disk %DISKNUM% ---
>  "%DP%" echo select disk %DISKNUM%
>> "%DP%" echo list partition
>> "%DP%" echo exit
diskpart /s "%DP%"
echo.
echo Cari nomor partisi ESP (sekitar 512MB, FAT32) dan WIN (NTFS, terbesar).
echo Jangan lanjut kalau ragu.
echo.
set /p ESPNUM="Nomor partisi ESP: "
set /p WINNUM="Nomor partisi WIN: "
if "%ESPNUM%"=="" goto :abort
if "%WINNUM%"=="" goto :abort

echo.
echo ======================================================================
echo  AKAN DIFORMAT:
echo    Disk %DISKNUM%, partisi %ESPNUM% -^> S: (ESPTISSOT, FAT32)
echo    Disk %DISKNUM%, partisi %WINNUM% -^> W: (WINTISSOT, NTFS)
echo ======================================================================
set /p CONFIRM="Ketik YA (huruf besar) untuk lanjut: "
if /I not "%CONFIRM%"=="YA" goto :abort

>  "%DP%" echo select disk %DISKNUM%
>> "%DP%" echo select partition %ESPNUM%
>> "%DP%" echo format quick fs=fat32 label="ESPTISSOT"
>> "%DP%" echo assign letter=S
>> "%DP%" echo select partition %WINNUM%
>> "%DP%" echo format quick fs=ntfs label="WINTISSOT"
>> "%DP%" echo assign letter=W
>> "%DP%" echo exit
diskpart /s "%DP%"
if errorlevel 1 (
  echo ERROR saat diskpart. Jangan lanjut.
  pause
  exit /b 1
)

echo.
echo --- Langkah 3: apply Windows 11 Pro (index 6) ke W: ---
echo     Ini bisa memakan waktu 10-30 menit. Jangan cabut kabel.
echo.
dism /Apply-Image /ImageFile:"%ESD%" /index:6 /ApplyDir:W:\
if errorlevel 1 (
  echo ERROR saat DISM Apply-Image. Jangan lanjut.
  pause
  exit /b 1
)

echo.
echo --- Langkah 4: inject driver tissot-minimal ---
echo.
if exist "%UPDATER%" (
  call "%UPDATER%"
) else (
  echo ERROR: updater tidak ditemukan:
  echo   %UPDATER%
  echo Lanjut manual nanti dengan DISM /Add-Driver.
)

echo.
echo --- Langkah 5: bcdboot + bcdedit ---
echo.
bcdboot W:\Windows /s S: /f UEFI
if errorlevel 1 (
  echo bcdboot gagal. Coba ganti huruf ESP di diskpart lalu ulangi bcdboot.
  pause
)
bcdedit /store S:\EFI\Microsoft\BOOT\BCD /set "{default}" testsigning on
bcdedit /store S:\EFI\Microsoft\BOOT\BCD /set "{default}" nointegritychecks on
bcdedit /store S:\EFI\Microsoft\BOOT\BCD /set "{default}" recoveryenabled no
bcdedit /store S:\EFI\Microsoft\BOOT\BCD /set "{default}" bootstatuspolicy IgnoreAllFailures

echo.
echo ======================================================================
echo  SELESAI dari sisi PC.
echo  Lanjut: cabut mass storage, boot HP ke UEFI:
echo    fastboot boot boot-tissot-debug-keyfix41-bootmenu.img
echo  lalu pilih Windows Boot Manager di menu.
echo ======================================================================
pause
exit /b 0

:abort
echo.
echo DIBATALKAN. Tidak ada yang diubah.
pause
exit /b 1
