#!/usr/bin/env python3
import subprocess

BASE = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\dsdt-touch-ic13-gpio-nodep.dsl"
IASL = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\iasl-win\iasl.exe"

src = open(BASE, encoding="utf-8").read()
old = "                    Memory32Fixed (ReadWrite, 0x01000000, 0x00100000)\n"
new = (
    "                    Memory32Fixed (ReadWrite, 0x01000000, 0x00300000)\n"
    "                    Interrupt (ResourceConsumer, Level, ActiveHigh, Exclusive, , )\n"
    "                    { 0xF0 }\n"
)
assert old in src, "GIO0 _CRS block not found"
out = src.replace(old, new)

dsl = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\dsdt-touch-gpio-fixed.dsl"
open(dsl, "w", encoding="utf-8", newline="\n").write(out)
print("wrote", dsl)
subprocess.run([IASL, "-p", dsl[:-4], dsl], check=True)
