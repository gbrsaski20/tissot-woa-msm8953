#!/usr/bin/env python3
"""Patch Setup\\CmdLine in a SYSTEM hive IN PLACE, without allocating cells.

Basis is 05-logs/SYSTEM-clean (byte-identical file that booted to
"Loading... Please wait"), so nothing about the hive structure changes: only
bytes inside existing cells are rewritten. A winreg round-trip was tried first
and winload rejected the result with 0xc000000f, so this avoids that path.

New command must be no longer than the existing value (38 bytes = 18 UTF-16
chars + NUL).  'oobe\\windeploy.exe' is 18 chars; 'cmd /c oobe\\w.cmd' is 17.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reg_set_dword import BASE, Hive  # noqa: E402

LOGS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "05-logs")
SRC = os.path.join(LOGS, "SYSTEM-clean")
DST = os.path.join(LOGS, "SYSTEM-cmdline")

NEW_CMDLINE = "cmd /c oobe\\w.cmd"
NEW_SETUPTYPE = 2


def find_value(h, keypath, name):
    k = h.find_key(keypath)
    if k is None:
        raise SystemExit("key not found: " + keypath)
    for voff, vname in h.value_offsets(k):
        if vname.lower() == name.lower():
            return voff
    raise SystemExit("value not found: %s\\%s" % (keypath, name))


def main():
    d = bytearray(open(SRC, "rb").read())
    h = Hive(d)

    # --- CmdLine ---------------------------------------------------------
    voff = find_value(h, "Setup", "CmdLine")
    vtype, dsz, doff, old = h.read(voff)
    if vtype != 1:
        raise SystemExit("CmdLine is not REG_SZ (type %d)" % vtype)
    if dsz & 0x80000000 or doff == 0:
        raise SystemExit("CmdLine data is inline, unexpected")
    new = NEW_CMDLINE.encode("utf-16-le") + b"\x00\x00"
    if len(new) > dsz:
        raise SystemExit("new command needs %d B but cell holds %d B" % (len(new), dsz))

    old_str = old.decode("utf-16-le").rstrip("\x00")
    data_abs = BASE + doff + 4          # skip the cell size field
    d[data_abs:data_abs + len(new)] = new
    # keep the remainder of the old data zeroed
    for i in range(data_abs + len(new), data_abs + dsz):
        d[i] = 0
    struct.pack_into("<I", d, BASE + voff + 4 + 4, len(new))

    print("CmdLine   %r -> %r  (%d -> %d B in cell of %d B)"
          % (old_str, NEW_CMDLINE, dsz, len(new), dsz))

    # --- SetupType (inline REG_DWORD) ------------------------------------
    h = Hive(d)
    voff = find_value(h, "Setup", "SetupType")
    vtype, dsz, doff, old = h.read(voff)
    if vtype != 4:
        raise SystemExit("SetupType is not REG_DWORD")
    struct.pack_into("<I", d, BASE + voff + 4 + 8, NEW_SETUPTYPE)
    print("SetupType %r -> %r" % (struct.unpack("<I", old)[0], NEW_SETUPTYPE))

    open(DST, "wb").write(bytes(d))

    # --- re-verify -------------------------------------------------------
    h = Hive(open(DST, "rb").read())
    for key, name in (("Setup", "CmdLine"), ("Setup", "SetupType")):
        voff = find_value(h, key, name)
        vtype, dsz, doff, raw = h.read(voff)
        if vtype == 1:
            print("verify %-10s %r" % (name, raw.decode("utf-16-le").rstrip("\x00")))
        else:
            print("verify %-10s %r" % (name, struct.unpack("<I", raw)[0]))

    dd = open(DST, "rb").read()
    seq1, seq2 = struct.unpack_from("<I", dd, 4)[0], struct.unpack_from("<I", dd, 8)[0]
    x = 0
    for i in range(0, 0x1FC, 4):
        x ^= struct.unpack_from("<I", dd, i)[0]
    stored = struct.unpack_from("<I", dd, 0x1FC)[0]
    print("sequence  %d / %d  checksum %#x / %#x  size %d"
          % (seq1, seq2, stored, x, len(dd)))
    print("wrote", DST)


if __name__ == "__main__":
    main()
