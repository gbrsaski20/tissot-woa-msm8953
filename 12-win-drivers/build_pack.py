#!/usr/bin/env python3
r"""Build a Windows-side USB driver pack for tissot without touching boot.img.

Priority is USB host mode:
  - qcusbc850.inf/.sys/.cat  : Qualcomm Type-C/PD controller (ACPI\QCOM02D0)
  - QcXhciFilter850.*        : xHCI host filter (URS\QCOM0304&HOST,
                               URS\QCOM0305&HOST, ACPI\QCOM2430)

USBFN/device-mode files are bundled as optional but are NOT installed by the
default scripts. DriverUpdater runtime is kept for offline image servicing.
"""
import hashlib
import os
import re
import shutil
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DST = os.path.join(ROOT, "12-win-drivers", "driverpack")
ZIP_PATH = os.path.join(ROOT, "12-win-drivers", "tissot-usb-driverpack.zip")
BERYLLIUM = r"C:\Users\Administrator\Downloads\beryllium-drivers"
BASE = r"components\QC845\Platform\PLATFORM.SOC_QC845.BASE\Source\Drivers"

HOST_FILES = [
    (BASE + r"\USB\qcusbc850.inf", "qcusbc850.inf"),
    (BASE + r"\USB\qcusbc850.sys", "qcusbc850.sys"),
    (BASE + r"\USB\qcusbc850.cat", "qcusbc850.cat"),
    (BASE + r"\USBHost\QcXhciFilter850.inf", "QcXhciFilter850.inf"),
    (BASE + r"\USBHost\QcXhciFilter850.sys", "QcXhciFilter850.sys"),
    (BASE + r"\USBHost\QcXhciFilter850.cat", "QcXhciFilter850.cat"),
]

OPTIONAL_FILES = [
    (BASE + r"\USBFn\usbdefaults.inf", "usbdefaults.inf"),
    (BASE + r"\USBFn\usbdefaults.cat", "USBDefaults.cat"),
    (BASE + r"\UsbNcmFn\UsbNcmFn.inf", "UsbNcmFn.inf"),
    (BASE + r"\UsbNcmFn\UsbNcmFn.sys", "UsbNcmFn.sys"),
    (BASE + r"\UsbNcmFn\usbncmfn.cat", "UsbNcmFn.cat"),
]

XML = """<FeatureManifest xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns="http://schemas.microsoft.com/embedded/2004/10/ImageUpdate" Revision="1" SchemaVersion="1.3">
    <Drivers>
        <BaseDriverPackages>
{host}
        </BaseDriverPackages>
    </Drivers>
    <AppX>
        <AppXPackages>
        </AppXPackages>
    </AppX>
</FeatureManifest>
"""

REG = r"""Windows Registry Editor Version 5.00

; RoleSwitchMode: 1 = HOST, 2 = DEVICE (USB Mode Control V9.4 behavior).
; Instance IDs are dynamic, so use registry\enable-usb-host.ps1 instead of
; importing this file directly.
;
; Example shapes:
; [HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Enum\URS\QCOM0304&HOST\<instance>\Device Parameters]
; "RoleSwitchMode"=dword:00000001
;
; [HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Enum\ACPI\QCOM2430\<instance>\Device Parameters]
; "RoleSwitchMode"=dword:00000001
"""

PS1 = r"""$ids = @('QCOM02D0','QCOM0304','QCOM0305','QCOM2430','QCOM0597','QCOM1A8B','QCOM0497','QCOM0897')
$base = 'HKLM:\SYSTEM\CurrentControlSet\Enum'
$script:updated = 0

Get-ChildItem -Path $base -ErrorAction SilentlyContinue | ForEach-Object {
    Get-ChildItem -Path $_.PSPath -ErrorAction SilentlyContinue |
        Where-Object { $ids -contains $_.PSChildName } |
        ForEach-Object {
            Get-ChildItem -Path $_.PSPath -Recurse -ErrorAction SilentlyContinue |
                Where-Object { $_.PSChildName -eq 'Device Parameters' } |
                ForEach-Object {
                    New-ItemProperty -Path $_.PSPath -Name RoleSwitchMode `
                        -PropertyType DWord -Value 1 -Force | Out-Null
                    Write-Host "HOST: $($_.PSPath)"
                    $script:updated++
                }
        }
}

$pattern = '(' + ($ids -join '|') + ')'
Get-PnpDevice -ErrorAction SilentlyContinue |
    Where-Object { $_.InstanceId -match $pattern } |
    ForEach-Object {
        Write-Host "RESTART: $($_.InstanceId)"
        pnputil /restart-device "$($_.InstanceId)" | Out-Null
    }

Write-Host "Updated $script:updated RoleSwitchMode key(s)."
if ($script:updated -eq 0) {
    Write-Warning 'No Qualcomm USB Device Parameters keys were found. Windows may not have enumerated the USB controller.'
}
"""

ONLINE = """@echo off
(NET FILE||(powershell -command Start-Process '%0' -Verb runAs -ArgumentList '%* '&EXIT /B))>NUL 2>&1
pushd "%~dp0"
echo Installing Qualcomm USB host drivers...
pnputil /add-driver "components\\tissot\\QualcommUSB850\\*.inf" /install
echo.
echo Applying RoleSwitchMode=1 ...
powershell -ExecutionPolicy Bypass -File "%~dp0registry\\enable-usb-host.ps1"
echo.
echo Done. Now run collect-usb-diag.cmd and send diagnostics\\usb-report.txt.
pause
"""

OFFLINE = """@echo off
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
if not exist "%DrivePath%\\Windows\\" echo Error! Selected Disk "%DrivePath%" doesn't have Windows installation. & pause & exit
%~dp0\\tools\\DriverUpdater\\ARM64\\DriverUpdater.exe -r %~sdp0 -d %~sdp0definitions\\Desktop\\ARM64\\Internal\\tissot-win.xml -p %DrivePath%
pause
"""

DIAG = """@echo off
(NET FILE||(powershell -command Start-Process '%0' -Verb runAs -ArgumentList '%* '&EXIT /B))>NUL 2>&1
pushd "%~dp0"
if not exist "%~dp0diagnostics" mkdir "%~dp0diagnostics"
set "OUT=%~dp0diagnostics\\usb-report.txt"
> "%OUT%" echo ==== tissot USB diagnostics ====
>> "%OUT%" echo Date: %DATE% %TIME%
>> "%OUT%" echo.
>> "%OUT%" echo ---- pnputil /enum-devices /class USB ----
>> "%OUT%" pnputil /enum-devices /class USB
>> "%OUT%" echo.
>> "%OUT%" echo ---- pnputil /enum-drivers (Qualcomm/xHCI) ----
>> "%OUT%" pnputil /enum-drivers
>> "%OUT%" echo.
>> "%OUT%" echo ---- PnP entities matching USB/QCOM/xHCI ----
>> "%OUT%" powershell -NoProfile -Command "Get-CimInstance Win32_PnPEntity | Where-Object { $_.Name -match 'usb|qcom|xhci' -or $_.DeviceID -match 'QCOM|USB|URS' } | Select-Object Status,Name,DeviceID | Format-Table -AutoSize"
>> "%OUT%" echo.
>> "%OUT%" echo ---- Enum\\ACPI Qualcomm keys ----
>> "%OUT%" reg query HKLM\\SYSTEM\\CurrentControlSet\\Enum\\ACPI /f QCOM /s 2>>"%OUT%"
>> "%OUT%" echo.
>> "%OUT%" echo ---- Enum\\URS Qualcomm keys ----
>> "%OUT%" reg query HKLM\\SYSTEM\\CurrentControlSet\\Enum\\URS /f QCOM /s 2>>"%OUT%"
>> "%OUT%" echo.
>> "%OUT%" echo ---- USBFN control keys ----
>> "%OUT%" reg query HKLM\\SYSTEM\\CurrentControlSet\\Control\\USBFN /s 2>>"%OUT%"
>> "%OUT%" echo.
>> "%OUT%" echo ==== end ====
echo Report: "%OUT%"
notepad "%OUT%"
pause
"""

README = """tissot Windows USB driver pack
=============================

Scope
-----
- boot.img is NOT modified. Keep boot-tissot-debug-keyfix55-dsdt-qcom24bf.img.
- Host mode first: qcusbc850 (Type-C/PD) and QcXhciFilter850 (xHCI host filter).
- USBFN/device-mode files are in optional\\UsbFunction and are NOT installed by
  the default scripts. Their catalogs are community/test-signed; the two host
  catalogs above are valid Qualcomm-signed.

Install in running Windows (recommended)
----------------------------------------
1. Copy this whole folder to the phone, e.g. C:\\tissot-usb-driverpack.
2. Run install-online.cmd. It self-elevates to admin.
3. Plug in a USB OTG keyboard or hub.
4. Run collect-usb-diag.cmd and send diagnostics\\usb-report.txt.

Offline injection (optional)
----------------------------
Run OfflineUpdater.cmd when the WINTISSOT Windows volume is available. It
injects only the host drivers listed in definitions\\Desktop\\ARM64\\Internal\\
tissot-win.xml.

Important limitation
--------------------
Drivers can only bind to devices that firmware/ACPI exposes. The offline
registry from the current keyfix55 image showed only ACPI\\QCOM24BF and no USB
controller node. If the diagnostic report contains no URS\\QCOM03xx or
ACPI\\QCOM2430 device, the remaining blocker is firmware/ACPI, not this pack.

Do not replace boot.img with any rebuilt USB DSDT variant; those were parked
after boot failures.

SHA256SUMS.txt was generated after all other files. To verify on Windows:
  certutil -hashfile <file> SHA256
"""


def cp(src, dst):
    if not os.path.isfile(src):
        raise RuntimeError("Missing source file: %s" % src)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)


def decode_inf(path):
    raw = open(path, "rb").read()
    for enc in ("utf-16-le", "utf-8-sig", "latin-1"):
        try:
            text = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if "[Version]" in text:
            return text
    raise RuntimeError("Cannot decode INF: %s" % path)


def validate_driver_dir(d):
    names = os.listdir(d)
    lower = {n.lower() for n in names}
    infs = [n for n in names if n.lower().endswith(".inf")]
    if not infs:
        raise RuntimeError("No INF files in %s" % d)
    for inf in infs:
        text = decode_inf(os.path.join(d, inf))
        m = re.search(r"(?im)^CatalogFile\s*=\s*(.+)$", text)
        if m:
            cat = m.group(1).strip().strip('"')
            if cat.lower() not in lower:
                raise RuntimeError("Missing catalog %s for %s" % (cat, inf))
        for dep in re.findall(r"(?i)\b([A-Za-z0-9_.-]+\.sys)\b", text):
            if dep.lower() not in lower:
                raise RuntimeError("Missing dependency %s for %s" % (dep, inf))
    return infs


def write(path, text, newline="\n"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline=newline) as f:
        f.write(text)


def make_zip():
    if os.path.exists(ZIP_PATH):
        os.remove(ZIP_PATH)
    parent = os.path.dirname(DST)
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for r, _, names in os.walk(DST):
            for n in names:
                p = os.path.join(r, n)
                z.write(p, os.path.relpath(p, parent).replace("\\", "/"))
    return ZIP_PATH


def main():
    if os.path.isdir(DST):
        shutil.rmtree(DST)

    host = os.path.join(DST, "components", "tissot", "QualcommUSB850")
    optional = os.path.join(DST, "optional", "UsbFunction")
    for rel, name in HOST_FILES:
        cp(os.path.join(BERYLLIUM, rel), os.path.join(host, name))
    for rel, name in OPTIONAL_FILES:
        cp(os.path.join(BERYLLIUM, rel), os.path.join(optional, name))

    host_infs = validate_driver_dir(host)
    validate_driver_dir(optional)

    src_tools = os.path.join(ROOT, "11-usb", "driverpack", "tools", "DriverUpdater", "ARM64")
    dst_tools = os.path.join(DST, "tools", "DriverUpdater", "ARM64")
    if os.path.isdir(src_tools):
        shutil.copytree(src_tools, dst_tools)

    host_xml = "\n".join(
        '            <DriverPackageFile Path="$(mspackageroot)\\components\\tissot\\QualcommUSB850" Name="%s" ID="%s"/>' %
        (inf, inf.rsplit(".", 1)[0].lower()) for inf in host_infs)
    for sub in ("Internal", "PE"):
        d = os.path.join(DST, "definitions", "Desktop", "ARM64", sub)
        write(os.path.join(d, "tissot-win.xml"), XML.format(host=host_xml))

    write(os.path.join(DST, "registry", "enable-usb-host.reg"), REG, "\r\n")
    write(os.path.join(DST, "registry", "enable-usb-host.ps1"), PS1, "\r\n")
    write(os.path.join(DST, "install-online.cmd"), ONLINE, "\r\n")
    write(os.path.join(DST, "OfflineUpdater.cmd"), OFFLINE, "\r\n")
    write(os.path.join(DST, "collect-usb-diag.cmd"), DIAG, "\r\n")
    write(os.path.join(DST, "README.txt"), README, "\r\n")

    manifest = []
    total = 0
    for r, _, names in os.walk(DST):
        for n in names:
            p = os.path.join(r, n)
            total += os.path.getsize(p)
            h = hashlib.sha256(open(p, "rb").read()).hexdigest()
            manifest.append("%s  %s" % (h, os.path.relpath(p, DST).replace("\\", "/")))
    write(os.path.join(DST, "SHA256SUMS.txt"), "\n".join(sorted(manifest)) + "\n")

    zpath = make_zip()
    print("driverpack:", DST)
    print("files:", len(manifest))
    print("size MB:", round(total / 1048576, 1))
    print("zip:", zpath, round(os.path.getsize(zpath) / 1048576, 1), "MB")


if __name__ == "__main__":
    main()
