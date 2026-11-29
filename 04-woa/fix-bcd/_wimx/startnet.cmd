@echo off
setlocal enabledelayedexpansion
title TISSOT WOA AUTO INSTALL

set "LOG=W:\install.log"
set "ESDGUID={2b4b8bb8-2f44-4f82-824f-db40c8adc565}"
set "ESPGUID={4a99d0a3-1782-49d8-a62a-d73d366d2db2}"
set "PEGUID={d8cdfe38-a6e7-4517-8207-d6d3ff0a4329}"

echo === TISSOT AUTO INSTALL %date% %time% > "%LOG%"
mountvol W: \\?\Volume%ESDGUID%\ >> "%LOG%" 2>&1
mountvol S: \\?\Volume%ESPGUID%\ >> "%LOG%" 2>&1
mountvol P: \\?\Volume%PEGUID%\ >> "%LOG%" 2>&1
echo MOUNT W=!errorlevel! >> "%LOG%"
dir W:\ >> "%LOG%" 2>&1
wpeinit >> "%LOG%" 2>&1

if not exist W:\install.esd goto fail

echo == APPLY IMAGE == >> "%LOG%"
dism /Apply-Image /ImageFile:W:\install.esd /Index:6 /ApplyDir:W:\ >> "%LOG%" 2>&1
echo APPLY_RC=%errorlevel% >> "%LOG%"
if not exist W:\Windows\System32\winload.efi goto fail

echo == DRIVERS == >> "%LOG%"
dism /Image:W:\ /Add-Driver /Driver:W:\Drivers\components\QCOM /Recurse >> "%LOG%" 2>&1
echo DRIVER_RC=%errorlevel% >> "%LOG%"

echo == BCD == >> "%LOG%"
bcdboot W:\Windows /s S: /f UEFI >> "%LOG%" 2>&1
echo BCDBOOT_RC=%errorlevel% >> "%LOG%"
bcdedit /store S:\EFI\Microsoft\Boot\BCD /set {default} description "Windows 11 Pro ARM64 - Mi A1" >> "%LOG%" 2>&1
bcdedit /store S:\EFI\Microsoft\Boot\BCD /set {default} testsigning on >> "%LOG%" 2>&1
bcdedit /store S:\EFI\Microsoft\Boot\BCD /set {default} nointegritychecks on >> "%LOG%" 2>&1
bcdedit /store S:\EFI\Microsoft\Boot\BCD /set {default} recoveryenabled no >> "%LOG%" 2>&1
bcdedit /store S:\EFI\Microsoft\Boot\BCD /set {bootmgr} bootstatuspolicy IgnoreAllFailures >> "%LOG%" 2>&1
copy /Y S:\EFI\Microsoft\Boot\BCD P:\EFI\Microsoft\Boot\BCD >> "%LOG%" 2>&1
echo BCDCOPY_RC=%errorlevel% >> "%LOG%"

echo === DONE === >> "%LOG%"
wpeutil shutdown
exit /b 0

:fail
echo === FAILED === >> "%LOG%"
wpeutil shutdown
exit /b 1
