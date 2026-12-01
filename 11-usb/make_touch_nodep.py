#!/usr/bin/env python3
import subprocess

BASE = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\dsdt-touch-tissot.dsl"
IASL = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\iasl-win\iasl.exe"
MARK = r"Return (\WINA())"

src = open(BASE, encoding="utf-8").read()
parts = src.split(MARK)
assert len(parts) == 4

# GIO0 hidden, IC13 active, TSC1 hidden.
out = parts[0] + "Return (Zero)" + parts[1] + MARK + parts[2] + "Return (Zero)" + parts[3]

# Remove dependency on a hidden GIO0.  Keep the devices otherwise identical.
out = out.replace('            Name (_DEP, Package (0x01) { \\_SB.GIO0 })\n', '')
out = out.replace('            Name (_DEP, Package (0x02) { \\_SB.IC13, \\_SB.GIO0 })\n', '')

dsl = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\dsdt-touch-ic13-nodep.dsl"
open(dsl, "w", encoding="utf-8", newline="\n").write(out)
print("wrote", dsl)
subprocess.run([IASL, "-p", dsl[:-4], dsl], check=True)
