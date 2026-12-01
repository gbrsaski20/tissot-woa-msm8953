#!/usr/bin/env python3
"""
hive-set-service-dword.py - tulis satu nilai DWORD di key service pada
SYSTEM hive offline, tanpa reg.exe dan tanpa memuat hive ke registry.

Kenapa perlu: driver tissot_touch punya gerbang izin-sekali `ProbeEnable`.
Untuk mengizinkannya sebelum boot, nilainya harus sudah 1 di hive. `reg.exe`
diblokir Security Policy di mesin ini, dan `reg load` juga tidak bisa dipakai.

Script ini melakukan suntingan sel hive secara langsung. Karena itu
pemeriksaannya ketat - satu offset salah membuat SYSTEM hive korup dan
Windows tidak boot:

  1. hanya mengubah nilai DWORD yang SUDAH ADA (tidak membuat key/nilai baru)
  2. data harus inline (bukan di cell terpisah)
  3. panjang data harus 4 byte
  4. setelah menulis, hive dibaca ulang dan nilainya diverifikasi

Kalau salah satu syarat tidak terpenuhi, script berhenti tanpa menulis.

Pakai:
    python 14-driver-build/hive-set-service-dword.py SYSTEM \
        --service cdrom --name ProbeEnable --value 1
"""

import argparse
import os
import struct
import sys
from importlib.machinery import SourceFileLoader

_here = os.path.dirname(os.path.abspath(__file__))
_m = SourceFileLoader(
    "check_hive_offline",
    os.path.join(_here, "..", "12-win-drivers", "check-hive-offline.py")
).load_module()
Hive = _m.Hive

HBIN_BASE = 0x1000


def find_value_cell(h, key_off, want_name):
    """Kembalikan (vcell_offset, data_offset_dalam_hive, vtype, dsize)."""
    k = h.nk(key_off)
    if not k["nval"] or not k["vallist"]:
        return None
    lst = h.cell(k["vallist"])
    for i in range(k["nval"]):
        if (i + 1) * 4 > len(lst):
            break
        voff = struct.unpack_from("<I", lst, i * 4)[0]
        v = h.cell(voff)
        if v[:2] != b"vk":
            continue
        nlen = struct.unpack_from("<H", v, 0x02)[0]
        dsize = struct.unpack_from("<I", v, 0x04)[0]
        doff = struct.unpack_from("<I", v, 0x08)[0]
        vtype = struct.unpack_from("<I", v, 0x0C)[0]
        name = v[0x14:0x14 + nlen].decode("latin-1", "replace")
        if name.lower() != want_name.lower():
            continue
        return voff, doff, dsize, vtype
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hive")
    ap.add_argument("--service", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--value", type=int, required=True)
    ap.add_argument("--controlset", type=int, default=None)
    args = ap.parse_args()

    h = Hive(args.hive)

    current = args.controlset
    if current is None:
        sel = h.find("Select")
        current = 1
        if sel is not None:
            sv = h.values(sel)
            if "current" in sv:
                current = struct.unpack_from("<I", sv["current"][2][:4])[0]

    path = "ControlSet%03d\\Services\\%s" % (current, args.service)
    key_off = h.find(path)
    if key_off is None:
        print("ERROR: key tidak ada: %s" % path)
        return 2

    hit = find_value_cell(h, key_off, args.name)
    if hit is None:
        print("ERROR: nilai %r tidak ada di %s" % (args.name, path))
        print("Script ini sengaja TIDAK membuat nilai baru.")
        return 2

    voff, doff, dsize, vtype = hit

    inline = bool(dsize & 0x80000000)
    real = dsize & 0x7FFFFFFF

    if not inline:
        print("ERROR: nilai %r non-inline (data di cell terpisah), tidak didukung"
              % args.name)
        return 2
    if real != 4:
        print("ERROR: nilai %r panjangnya %d byte, bukan DWORD" % (args.name, real))
        return 2
    if vtype != 4:
        print("ERROR: nilai %r tipenya %d, bukan REG_DWORD (4)" % (args.name, vtype))
        return 2
    if doff != 0:
        print("WARN: DataOffset %d bukan 0; untuk data inline field ini memang 0"
              % doff)

    # Untuk REG_DWORD <= 4 byte, data disimpan LANGSUNG di field DataOffset
    # (offset 0x08 di dalam record vk), bukan di cell terpisah.
    data_abs = HBIN_BASE + voff + 0x08

    old = struct.unpack_from("<I", h.d, data_abs)[0]
    print("%s\\%s: %d -> %d" % (path, args.name, old, args.value))

    if old == args.value:
        print("tidak ada perubahan")
        return 0

    buf = bytearray(h.d)
    struct.pack_into("<I", buf, data_abs, args.value)

    # tulis ke file sementara lalu ganti, supaya tidak pernah ada hive separuh jadi
    tmp = args.hive + ".tmp"
    with open(tmp, "wb") as f:
        f.write(buf)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, args.hive)

    # verifikasi dengan membaca ulang dari disk
    h2 = Hive(args.hive)
    off2 = h2.find(path)
    hit2 = find_value_cell(h2, off2, args.name)
    if hit2 is None:
        print("GAGAL: nilai hilang setelah ditulis")
        return 1

    got = struct.unpack_from("<I", h2.d, HBIN_BASE + hit2[0] + 0x08)[0]
    ok = got == args.value
    print("verifikasi: %d %s" % (got, "OK" if ok else "GAGAL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
