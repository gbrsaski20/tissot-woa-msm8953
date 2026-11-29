#!/usr/bin/env python3
"""Variant of patch_dsdt_qcom24bf.py that can rewrite both _HID and _CID.

The original script only changes _HID PNP0D40 -> QCOM24BF.  This wrapper reuses
its FV/LZMA/boot-image repacking code but replaces the DSDT patch step so we
can test other Qualcomm SDHCI IDs without duplicating the whole image parser.

Usage:
  patch_dsdt_ids.py SRC OUT [--hid QCOM2466] [--cid QCOM2466]

If --cid is omitted the current _CID is left untouched.
"""
import argparse
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_dsdt_qcom24bf as base


def patch_ids(dsdt, new_hid=None, new_cid=None):
    d = bytearray(dsdt)
    assert bytes(d[:4]) == b"DSDT", "not a DSDT"
    old_len = len(d)
    assert struct.unpack_from("<I", d, 4)[0] == old_len, "bad DSDT length"
    assert (sum(d) & 255) == 0, "bad DSDT checksum"

    delta = 0

    # Anchor on the SDC1 device so CPU _HID strings are never touched.
    dev = re.search(rb"\x5b\x82([\x40-\x7f])\x07SDC1", bytes(d))
    assert dev, "SDC1 Device PkgLength not found"
    dev_start = dev.start()
    # The SDC1 device is the last object in this tiny DSDT; searching to the
    # end avoids mis-decoding the two-byte AML PkgLength while still excluding
    # the CPU _HID entries that precede it.
    dev_end = len(d)

    if new_hid is not None:
        m = re.search(rb"\x08_HID\x0d([ -~]+)\x00", bytes(d[dev_start:dev_end]))
        assert m, "SDC1 _HID string not found"
        s, e = dev_start + m.start(), dev_start + m.end()
        old = m.group(1).decode("ascii")
        fresh = bytearray(b"\x08_HID\x0d" + new_hid.encode("ascii") + b"\x00")
        d[s:e] = fresh
        dd = len(new_hid) - len(old)
        delta += dd
        print("_HID %s -> %s (%+d)" % (old, new_hid, dd))

    if new_cid is not None:
        m = re.search(rb"\x08_CID\x0d([ -~]+)\x00", bytes(d[dev_start:dev_end]))
        assert m, "SDC1 _CID string not found"
        s, e = dev_start + m.start(), dev_start + m.end()
        old = m.group(1).decode("ascii")
        fresh = bytearray(b"\x08_CID\x0d" + new_cid.encode("ascii") + b"\x00")
        d[s:e] = fresh
        dd = len(new_cid) - len(old)
        delta += dd
        print("_CID %s -> %s (%+d)" % (old, new_cid, dd))

    if delta:
        # SDC1 Device PkgLength: 5b 82 <len> 07 'SDC1'
        dev = re.search(rb"\x5b\x82([\x40-\x7f])\x07SDC1", bytes(d))
        assert dev, "SDC1 Device PkgLength not found after edit"
        old = dev.group(1)[0]
        new = old + delta
        assert 0x40 <= new <= 0x7f, "SDC1 PkgLength carry not supported"
        d[dev.start(1)] = new
        print("SDC1 PkgLength %#x -> %#x" % (old, new))

        # _SB_ Scope PkgLength: 10 <len> 16 '_SB_'
        m = re.search(rb"\x10([\x40-\x7f])\x16_SB_", bytes(d))
        assert m, "_SB_ Scope PkgLength not found"
        old = m.group(1)[0]
        new = old + delta
        assert 0x40 <= new <= 0x7f, "_SB_ PkgLength carry not supported"
        d[m.start(1)] = new
        print("_SB_ PkgLength %#x -> %#x" % (old, new))

        struct.pack_into("<I", d, 4, len(d))
        d[9] = 0
        d[9] = (-sum(d)) & 255
        assert (sum(d) & 255) == 0, "patched DSDT checksum"

    return bytes(d)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--hid")
    ap.add_argument("--cid")
    args = ap.parse_args()

    base.patch_dsdt = lambda dsdt: patch_ids(dsdt, args.hid, args.cid)
    base.main.__globals__["sys"] = sys
    sys.argv = [sys.argv[0], args.src, args.out]
    base.main()


if __name__ == "__main__":
    main()
