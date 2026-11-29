#!/usr/bin/env python3
"""Build a minimal tissot USB driver pack by mirroring the beryllium layout.

Only USB-related Qualcomm drivers are copied. No SDM845-only SoC drivers,
no audio/camera/RIL/apps. DriverUpdater binaries come from the same pack.
"""
import hashlib
import os
import shutil

SRC = r"C:\Users\Administrator\Downloads\beryllium-drivers"
DST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "driverpack")

BASE = r"components\QC845\Platform\PLATFORM.SOC_QC845.BASE\Source\Drivers"
FILES = [
    (BASE + r"\USB\qcusbc850.inf", "qcusbc850.inf"),
    (BASE + r"\USB\qcusbc850.sys", "qcusbc850.sys"),
    (BASE + r"\USB\qcusbc850.cat", "qcusbc850.cat"),
    (BASE + r"\USBHost\QcXhciFilter850.inf", "QcXhciFilter850.inf"),
    (BASE + r"\USBHost\QcXhciFilter850.sys", "QcXhciFilter850.sys"),
    (BASE + r"\USBHost\QcXhciFilter850.cat", "QcXhciFilter850.cat"),
    (BASE + r"\USBFn\usbdefaults.inf", "usbdefaults.inf"),
    (BASE + r"\USBFn\usbdefaults.cat", "usbdefaults.cat"),
    (BASE + r"\UsbNcmFn\UsbNcmFn.inf", "UsbNcmFn.inf"),
    (BASE + r"\UsbNcmFn\UsbNcmFn.sys", "UsbNcmFn.sys"),
    (BASE + r"\UsbNcmFn\UsbNcmFn.cat", "UsbNcmFn.cat"),
]

XML = """<FeatureManifest xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns="http://schemas.microsoft.com/embedded/2004/10/ImageUpdate" Revision="1" SchemaVersion="1.3">
    <Drivers>
        <BaseDriverPackages>
            <DriverPackageFile Path="$(mspackageroot)\\components\\QC845\\Platform\\PLATFORM.SOC_QC845.BASE\\Source\\Drivers\\USB" Name="qcusbc850.inf" ID="qcusbc850"/>
            <DriverPackageFile Path="$(mspackageroot)\\components\\QC845\\Platform\\PLATFORM.SOC_QC845.BASE\\Source\\Drivers\\USBFn" Name="usbdefaults.inf" ID="usbdefaults"/>
            <DriverPackageFile Path="$(mspackageroot)\\components\\QC845\\Platform\\PLATFORM.SOC_QC845.BASE\\Source\\Drivers\\USBHost" Name="QcXhciFilter850.inf" ID="QcXhciFilter850"/>
            <DriverPackageFile Path="$(mspackageroot)\\components\\QC845\\Platform\\PLATFORM.SOC_QC845.BASE\\Source\\Drivers\\UsbNcmFn" Name="UsbNcmFn.inf" ID="UsbNcmFn"/>
        </BaseDriverPackages>
    </Drivers>
    <AppX>
        <AppXPackages>
        </AppXPackages>
    </AppX>
</FeatureManifest>
"""

CMD = """@echo off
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
%~dp0\\tools\\DriverUpdater\\%PROCESSOR_ARCHITECTURE%\\DriverUpdater.exe -r %~sdp0 -d %~sdp0definitions\\Desktop\\ARM64\\Internal\\tissot-usb.xml -p %DrivePath%
pause
"""


def main():
    if os.path.isdir(DST):
        shutil.rmtree(DST)
    for rel, name in FILES:
        src = os.path.join(SRC, rel)
        dst = os.path.join(DST, os.path.dirname(rel), name)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    s = os.path.join(SRC, "tools", "DriverUpdater", "ARM64")
    d = os.path.join(DST, "tools", "DriverUpdater", "ARM64")
    if os.path.isdir(s):
        os.makedirs(d, exist_ok=True)
        for n in os.listdir(s):
            f = os.path.join(s, n)
            if os.path.isfile(f):
                shutil.copy2(f, os.path.join(d, n))
    for sub in ("Internal", "PE"):
        d = os.path.join(DST, "definitions", "Desktop", "ARM64", sub)
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "tissot-usb.xml"), "w", newline="\n").write(XML)
    open(os.path.join(DST, "OfflineUpdater.cmd"), "w", newline="\r\n").write(CMD)

    manifest = []
    for root, _, names in os.walk(DST):
        for n in names:
            p = os.path.join(root, n)
            h = hashlib.sha256(open(p, "rb").read()).hexdigest()
            manifest.append("%s  %s" % (h, os.path.relpath(p, DST).replace("\\", "/")))
    open(os.path.join(DST, "SHA256SUMS.txt"), "w", newline="\n").write("\n".join(sorted(manifest)) + "\n")
    print("driverpack:", DST)
    print("files:", len(manifest))


if __name__ == "__main__":
    main()
