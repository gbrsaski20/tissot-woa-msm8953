#!/usr/bin/env python3
import subprocess

BASE = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\dsdt-touch-tissot.dsl"
IASL = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\iasl-win\iasl.exe"
MARK = r"Return (\WINA())"

src = open(BASE, encoding="utf-8").read()
parts = src.split(MARK)
assert len(parts) == 4

variants = {
    "dsdt-touch-ic13-gpio-nodep": [True, True, False],
    "dsdt-touch-full-nodep": [True, True, True],
}

for name, states in variants.items():
    out = parts[0]
    for i, enabled in enumerate(states):
        out += (MARK if enabled else "Return (Zero)") + parts[i + 1]
    out = out.replace('            Name (_DEP, Package (0x01) { \\_SB.GIO0 })\n', '')
    out = out.replace('            Name (_DEP, Package (0x02) { \\_SB.IC13, \\_SB.GIO0 })\n', '')
    dsl = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\%s.dsl" % name
    open(dsl, "w", encoding="utf-8", newline="\n").write(out)
    print("wrote", dsl)
    subprocess.run([IASL, "-p", dsl[:-4], dsl], check=True)
