#!/usr/bin/env python3
"""SYSTEM-oobe = SYSTEM-clean + SetupType=2, CmdLine left as oobe\\windeploy.exe.

Why: the 06:21 boot had SetupType=0 and produced a black screen with no OOBE
at all. The 07:12 boot had SetupType=2 and OOBE actually started drawing. So
SetupType=2 is what makes winlogon run windeploy. Everything else stays
byte-identical to the hive that winload accepted.

One byte changes: the inline REG_DWORD payload of SetupType.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reg_set_dword import BASE, Hive  # noqa: E402

LOGS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "05-logs")
SRC = os.path.join(LOGS, "SYSTEM-clean")
DST = os.path.join(LOGS, "SYSTEM-oobe")


def find_value(h, keypath, name):
    k = h.find_key(keypath)
    if k is None:
        raise SystemExit("key not found: " + keypath)
    for voff, vname in h.value_offsets(k):
        if vname.lower() == name.lower():
            return voff
    raise SystemExit("value not found")


def main():
    d = bytearray(open(SRC, "rb").read())
    h = Hive(d)
    voff = find_value(h, "Setup", "SetupType")
    vtype, dsz, doff, old = h.read(voff)
    if vtype != 4:
        raise SystemExit("SetupType not REG_DWORD")
    struct.pack_into("<I", d, BASE + voff + 4 + 8, 2)
    print("SetupType %r -> 2" % struct.unpack("<I", old)[0])
    open(DST, "wb").write(bytes(d))

    dd = open(DST, "rb").read()
    a = open(SRC, "rb").read()
    diff = [i for i in range(len(a)) if a[i] != dd[i]]
    print("differing bytes vs SYSTEM-clean:", len(diff), [hex(i) for i in diff])
    h = Hive(dd)
    for name in ("CmdLine", "SetupType"):
        voff = find_value(h, "Setup", name)
        vtype, dsz, doff, raw = h.read(voff)
        if vtype == 1:
            print("  %-10s %r" % (name, raw.decode("utf-16-le").rstrip("\x00")))
        else:
            print("  %-10s %r" % (name, struct.unpack("<I", raw)[0]))
    print("wrote", DST)


if __name__ == "__main__":
    main()
