#!/usr/bin/env python3
"""Print the OOBE-relevant state of an offline SYSTEM hive.

Usage: oobe_state.py <hive>

Also validates the hive base block: sequence numbers (dirty flag) and the
0x1FC checksum, because a dirty hive with no LOG files gives 0xc000014c.
"""
import struct
import sys

sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
from reg_set_dword import Hive  # noqa: E402

WANTED = [
    ("Setup", "SetupPhase"),
    ("Setup", "SetupType"),
    ("Setup", "OOBEInProgress"),
    ("Setup", "SystemSetupInProgress"),
    ("Setup", "SetupShutdownRequired"),
    ("Setup", "CmdLine"),
    ("Setup", "SystemPartition"),
    ("Setup", "WorkingDirectory"),
    ("Setup", "CloneTag"),
    ("Setup\\Status\\SysprepStatus", "GeneralizationState"),
    ("Setup\\Status\\ChildCompletion", "setup.exe"),
    ("Setup\\Status\\ChildCompletion", "windeploy.exe"),
]


def as_int(raw, vtype):
    if vtype == 4 and len(raw) == 4:
        return struct.unpack("<I", raw)[0]
    if vtype == 1:
        return raw.decode("utf-16-le", "replace").rstrip("\x00")
    if vtype == 2:
        return raw.decode("utf-16-le", "replace").rstrip("\x00")
    return raw.hex()


def main():
    path = sys.argv[1]
    d = open(path, "rb").read()
    h = Hive(d)

    seq1 = struct.unpack_from("<I", d, 4)[0]
    seq2 = struct.unpack_from("<I", d, 8)[0]
    stored = struct.unpack_from("<I", d, 0x1FC)[0]
    x = 0
    for i in range(0, 0x1FC, 4):
        x ^= struct.unpack_from("<I", d, i)[0]
    print("hive      : %s (%d B)" % (path, len(d)))
    print("sequence  : %d / %d  -> %s"
          % (seq1, seq2, "CLEAN" if seq1 == seq2 else "DIRTY (needs LOG replay)"))
    print("checksum  : stored %#010x  computed %#010x  -> %s"
          % (stored, x, "OK" if stored == x else "MISMATCH"))
    print()

    for keypath, name in WANTED:
        k = h.find_key(keypath)
        if k is None:
            print("%-40s <key missing>" % name)
            continue
        hit = None
        for voff, vname in h.value_offsets(k):
            if vname.lower() == name.lower():
                hit = voff
                break
        if hit is None:
            print("%-40s <absent>" % name)
            continue
        vtype, dsz, doff, raw = h.read(hit)
        print("%-40s %r" % (name, as_int(raw, vtype)))


if __name__ == "__main__":
    main()
