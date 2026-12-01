#!/usr/bin/env python3
"""Generate incremental touch-DSDT variants from the full touch DSL.

Order of _STA(\WINA()) occurrences in the base file:
  1. GIO0
  2. IC13
  3. TSC1
"""
import subprocess

BASE = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\dsdt-touch-tissot.dsl"
IASL = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\iasl-win\iasl.exe"
MARK = r"Return (\WINA())"

variants = {
    "dsdt-touch-ic13-only": [False, True, False],
    "dsdt-touch-ic13-gpio": [True, True, False],
}

src = open(BASE, encoding="utf-8").read()
parts = src.split(MARK)
assert len(parts) == 4, "expected three _STA(WINA) occurrences"

for name, states in variants.items():
    out = parts[0]
    for i, enabled in enumerate(states):
        out += (MARK if enabled else "Return (Zero)") + parts[i + 1]
    dsl = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\%s.dsl" % name
    open(dsl, "w", encoding="utf-8", newline="\n").write(out)
    print("wrote", dsl)
    subprocess.run([IASL, "-p", dsl[:-4], dsl], check=True)
