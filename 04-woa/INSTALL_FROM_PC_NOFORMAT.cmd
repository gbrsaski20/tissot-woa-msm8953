@echo off
setlocal EnableExtensions EnableDelayedExpansion
(NET FILE||(powershell -command Start-Process '%0' -Verb runAs -ArgumentList '%* '&EXIT /B))>NUL 2>&1
cd /d "%~dp0"
title TISSOT - install Windows ARM64 dari PC (TANPA format)

set "ESD=C:\Users\Administrator\Downloads\22000.318.211104-1236.co_release_svc_refresh_CLIENTCONSUMER_RET_A64FRE_en-us.esd"
set "DRV=%~dp0..\full\tools\woa-tissot\components\QCOM"
set "DP=%TEMP%\tissot_install_noformat_diskpart.txt"

echo ======================================================================
echo  TISSOT / Xiaomi Mi A1 - INSTALL WINDOWS ARM64 DARI PC
echo  Mode: TANPA format partisi (p52 FAT32, p53 NTFS sudah benar)
echo ======================================================================
echo.
echo  PERINGATAN: skrip ini akan MENIMPA isi p53 dengan Windows.
echo  Pastikan ESD sumber di PC masih ada, dan backup penting sudah dibuat.
echo.
echo  SYARAT:
echo   1. HP di OrangeFox recovery, sudah jalankan: adb shell msc
echo   2. PC mendeteksi disk HP
echo.
pause

if not exist "%ESD%" (
  echo ERROR: ESD tidak ditemukan: %ESD%
  pause
  exit /b 1
)
if not exist "%DRV%" (
  echo ERROR: folder driver tidak ditemukan: %DRV%
  pause
  exit /b 1
)

echo.
echo --- Langkah 1: daftar disk ---
echo     Catat NOMOR DISK HP (sekitar 32 GB / removable). Salah pilih = BAHAYA.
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
echo  Cari: p52 = FAT32 ~489 MB (ESP), p53 = NTFS ~28 GB (WIN).
echo  JANGAN lanjut kalau ragu.
echo.
set /p ESPNUM="Nomor partisi ESP (p52): "
set /p WINNUM="Nomor partisi WIN (p53): "
if not defined ESPNUM goto :abort
if not defined WINNUM goto :abort

echo.
echo --- Langkah 2: verifikasi partisi (TANPA format) ---
>  "%DP%" echo select disk %DISKNUM%
>> "%DP%" echo select partition %ESPNUM%
>> "%DP%" echo detail partition
>> "%DP%" echo select partition %WINNUM%
>> "%DP%" echo detail partition
diskpart /s "%DP%"
echo.
set /p CONFIRM="Kedua partisi di atas benar? Ketik YA: "
if /I not "%CONFIRM%"=="YA" goto :abort

echo.
echo --- Langkah 3: assign letter S: (ESP) dan W: (WIN) ---
>  "%DP%" echo select disk %DISKNUM%
>> "%DP%" echo select partition %ESPNUM%
>> "%DP%" echo assign letter=S
>> "%DP%" echo select partition %WINNUM%
>> "%DP%" echo assign letter=W
diskpart /s "%DP%"

if not exist S:\EFI (
  echo PERINGATAN: S:\EFI tidak ada. ESP mungkin salah partisi.
)
if not exist W:\install.esd (
  echo INFO: W:\install.esd tidak ada - akan pakai ESD dari PC. OK.
)

echo.
echo --- Langkah 4: apply image index 6 (10-30 menit) ---
dism /Apply-Image /ImageFile:"%ESD%" /Index:6 /ApplyDir:W:\
if errorlevel 1 (
  echo ERROR: DISM apply gagal.
  goto :cleanup
)

echo.
echo --- Langkah 5: inject driver QCOM ---
dism /Image:W:\ /Add-Driver /Driver:"%DRV%" /Recurse
echo DRIVER_RC=%errorlevel%

echo.
echo --- Langkah 6: bcdboot + bcdedit ---
bcdboot W:\Windows /s S: /f UEFI
if errorlevel 1 echo PERINGATAN: bcdboot gagal.
bcdedit /store S:\EFI\Microsoft\BOOT\BCD /set "{default}" testsigning on
bcdedit /store S:\EFI\Microsoft\BOOT\BCD /set "{default}" nointegritychecks on
bcdedit /store S:\EFI\Microsoft\BOOT\BCD /set "{default}" recoveryenabled no
bcdedit /store S:\EFI\Microsoft\BOOT\BCD /set "{bootmgr}" bootstatuspolicy IgnoreAllFailures
bcdedit /store S:\EFI\Microsoft\BOOT\BCD /set "{default}" description "Windows 11 Pro ARM64 - Mi A1"

echo.
echo --- Verifikasi akhir ---
if exist W:\Windows\System32\winload.efi echo OK: winload.efi ada
if exist S:\EFI\Microsoft\Boot\bootmgfw.efi echo OK: bootmgfw.efi ada

:cleanup
echo.
echo --- Langkah 7: lepas letter ---
>  "%DP%" echo select volume W
>> "%DP%" echo remove letter=W
>> "%DP%" echo select volume S
>> "%DP%" echo remove letter=S
diskpart /s "%DP%" >nul 2>&1

echo.
echo SELESAI dari sisi PC. Sekarang:
echo   1. cabut mass storage / reboot HP ke fastboot
echo   2. fastboot boot C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix54-usb-vbus.img
echo   3. di boot menu pilih Windows Boot Manager
echo.
pause
exit /b 0

:abort
echo DIBATALKAN. Tidak ada yang diubah.
pause
exit /b 1
