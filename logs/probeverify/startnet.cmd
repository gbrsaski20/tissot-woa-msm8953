@echo off
setlocal enabledelayedexpansion
title TISSOT WOA AUTO INSTALL - PROBE

rem ==========================================================================
rem  Diagnostic build. Every step is printed to the CONSOLE (nothing hidden
rem  in a log), wpeinit is skipped, and no brute-force loops are used.
rem  Purpose: find out exactly where the previous build stopped and whether
rem  Windows PE can see the eMMC at all.
rem ==========================================================================

echo ============================================================
echo  TISSOT WinPE PROBE - every step is visible
echo ============================================================
echo.

echo [1/6] wpeinit DITEMPATKAN NETWORK SAJA - dilewati
echo.

echo [2/6] diskpart: list disk / list volume
> X:\dp0.txt echo list disk
>> X:\dp0.txt echo list volume
diskpart /s X:\dp0.txt
echo RC_DISKPART_LIST=%errorlevel%
echo.

echo [3/6] diskpart: assign W=p53 S=p52 P=p51
> X:\dp1.txt echo select disk 0
>> X:\dp1.txt echo select partition 53
>> X:\dp1.txt echo assign letter=W
>> X:\dp1.txt echo select partition 52
>> X:\dp1.txt echo assign letter=S
>> X:\dp1.txt echo select partition 51
>> X:\dp1.txt echo assign letter=P
diskpart /s X:\dp1.txt
echo RC_DISKPART_ASSIGN=%errorlevel%
echo.

echo [4/6] cek isi per letter
for %%d in (W S P) do (
  echo --- %%d: ---
  dir %%d:\ 2>&1
)
echo.

echo [5/6] cek file kunci
if exist W:\install.esd echo FOUND W:\install.esd
if exist S:\EFI\Microsoft\Boot\bootmgfw.efi echo FOUND S:\bootmgfw.efi
if exist P:\sources\boot.wim echo FOUND P:\boot.wim
echo.

echo [6/6] selesai probe.
echo Jika tidak ada DISK/VOLUME di langkah 2, WinPE tidak punya driver eMMC.
echo Jangan matikanHP kalau DISM mulai jalan.
echo.
cmd.exe
