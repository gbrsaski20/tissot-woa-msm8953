#!/usr/bin/env python3
"""
Self-test untuk check-hive-offline.py.

Membangun hive regf sintetis minimal yang meniru struktur:
    ROOT
      Select            -> Current = 1 (DWORD)
      ControlSet001
        Services
          qcpep         -> Start=0, Type=1, ImagePath=\\SystemRoot\\system32\\drivers\\qcpep.sys

Lalu menjalankan parser pada hive itu dan memeriksa hasilnya.
Dipakai karena hive SYSTEM asli terkunci saat Windows berjalan.
"""

import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PARSER = os.path.join(HERE, "check-hive-offline.py")


class Builder:
    def __init__(self):
        self.cells = bytearray()

    def alloc(self, payload):
        """Kembalikan offset relatif (dari awal hbins) untuk payload ini."""
        off = 0x20 + len(self.cells)
        size = 4 + len(payload)
        size = (size + 7) & ~7
        self.cells += struct.pack("<i", -size) + payload
        pad = size - 4 - len(payload)
        if pad:
            self.cells += b"\x00" * pad
        return off

    def sz(self, text):
        """Return raw REG_SZ bytes; alokasi cell dilakukan saat vk dibuat."""
        return text.encode("utf-16-le") + b"\x00\x00"

    def dword(self, val):
        return struct.pack("<I", val)

    def nk(self, name, flags, parent, children, values):
        """children: list of offset; values: list of (name, type, raw|inline_dword)"""
        sublist = 0
        if children:
            body = b"lf" + struct.pack("<H", len(children))
            for c in children:
                body += struct.pack("<II", c, 0)
            sublist = self.alloc(body)

        vallist = 0
        if values:
            voffs = []
            for vname, vtype, vdata in values:
                if vtype == 4:
                    payload = (b"vk" + struct.pack("<H", len(vname))
                               + struct.pack("<I", 0x80000004)
                               + vdata
                               + struct.pack("<I", vtype)
                               + struct.pack("<H", 0) + struct.pack("<H", 0)
                               + vname.encode("latin-1"))
                else:
                    doff = self.alloc(vdata)
                    payload = (b"vk" + struct.pack("<H", len(vname))
                               + struct.pack("<I", len(vdata))
                               + struct.pack("<I", doff)
                               + struct.pack("<I", vtype)
                               + struct.pack("<H", 0) + struct.pack("<H", 0)
                               + vname.encode("latin-1"))
                voffs.append(self.alloc(payload))
            vallist = self.alloc(b"".join(struct.pack("<I", v) for v in voffs))

        nb = name.encode("latin-1")
        payload = (b"nk"
                   + struct.pack("<H", flags)
                   + b"\x00" * 8                       # timestamp
                   + struct.pack("<I", 0)              # access
                   + struct.pack("<I", parent)
                   + struct.pack("<I", len(children))
                   + struct.pack("<I", 0)              # volatile subkeys
                   + struct.pack("<I", sublist)
                   + struct.pack("<I", 0)              # volatile sublist
                   + struct.pack("<I", len(values))
                   + struct.pack("<I", vallist)
                   + struct.pack("<I", 0)              # security
                   + struct.pack("<I", 0)              # class
                   + struct.pack("<I", 0)              # max subkey name
                   + struct.pack("<I", 0)              # max subkey class
                   + struct.pack("<I", 0)              # max value name
                   + struct.pack("<I", 0)              # max value data
                   + struct.pack("<I", 0)              # workvar
                   + struct.pack("<H", len(nb))
                   + struct.pack("<H", 0)              # class len
                   + nb)
        return self.alloc(payload)

    def build(self, root_off):
        # header hbin HARUS tepat 0x20 byte: sig(4) + offset(4) + size(4) + 20 nol
        hbin = (b"hbin" + struct.pack("<I", 0)
                + struct.pack("<I", 0x20 + len(self.cells))
                + b"\x00" * 20)
        hbins = hbin + bytes(self.cells)

        hdr = bytearray(0x1000)
        hdr[0:4] = b"regf"
        struct.pack_into("<II", hdr, 0x04, 1, 1)
        struct.pack_into("<I", hdr, 0x14, 1)          # major
        struct.pack_into("<I", hdr, 0x18, 5)          # minor
        struct.pack_into("<I", hdr, 0x1C, 0)          # file type: primary
        struct.pack_into("<I", hdr, 0x20, 1)          # file format
        struct.pack_into("<I", hdr, 0x24, root_off)   # root cell
        struct.pack_into("<I", hdr, 0x28, len(hbins)) # hbins size
        struct.pack_into("<I", hdr, 0x2C, 1)          # clustering
        struct.pack_into("<I", hdr, 0x1FC, 0)         # checksum (tidak dicek)
        return bytes(hdr) + hbins


def build_hive():
    b = Builder()

    img = b.sz("\\SystemRoot\\system32\\drivers\\qcpep.sys")
    qcpep = b.nk("qcpep", 0x20, 0, [],
                 [("Start", 4, b.dword(0)),
                  ("Type", 4, b.dword(1)),
                  ("ImagePath", 1, img)])

    services = b.nk("Services", 0x20, 0, [qcpep], [])
    cs = b.nk("ControlSet001", 0x20, 0, [services], [])
    sel = b.nk("Select", 0x20, 0, [], [("Current", 4, b.dword(1))])
    root = b.nk("TISSOT", 0x24, 0, [sel, cs], [])

    return b.build(root)


def main():
    data = build_hive()
    tmp = os.path.join(tempfile.gettempdir(), "_selftest_SYSTEM.hive")
    with open(tmp, "wb") as f:
        f.write(data)
    print("hive sintetis: %s (%d bytes)" % (tmp, len(data)))
    print()

    r = subprocess.run([sys.executable, PARSER, tmp],
                       capture_output=True, text=True)
    print(r.stdout)
    if r.returncode != 0:
        print(r.stderr)
        return 1

    checks = {
        "Select\\Current = 1": "Select\\Current = 1" in r.stdout,
        "Control set 001": "Control set   : ControlSet001" in r.stdout,
        "service qcpep FOUND": "FOUND    qcpep" in r.stdout,
        "Start=0x00000000": "Start=0x00000000 (0)" in r.stdout,
        "ImagePath terbaca": "qcpep.sys" in r.stdout,
        "QCOM0237 tidak ada": ("MISSING  Enum\\ACPI\\QCOM0237" in r.stdout
                              or "Enum\\ACPI tidak ditemukan" in r.stdout),
    }
    print("=" * 62)
    ok = True
    for name, passed in checks.items():
        print(("PASS  " if passed else "FAIL  ") + name)
        ok = ok and passed
    print("=" * 62)
    print("HASIL:", "SEMUA PASS" if ok else "ADA YANG GAGAL")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
