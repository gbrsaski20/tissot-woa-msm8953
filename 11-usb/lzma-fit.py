#!/usr/bin/env python3
"""
lzma-fit.py - cari setelan LZMA yang muat di budget sebuah GUIDED FFS.

Latar belakang kegagalan keyfix104 (dan kemungkinan keyfix99):

    LZMA 0x56fcef / budget 0x56f100
    grew GUIDED FFS by 0xc00

Skrip patch_dsdt_usb_v2.py memperbesar guided FFS kalau hasil kompresi
melebihi budget. Menambah ukuran FFS ternyata **tidak aman**: DxeCore gagal
mengalokasikan halaman untuk hasil dekompresi,

    ConvertPages: failed to find range 102000 - 102FFF

sehingga boot berhenti sebelum Windows. keyfix99 (PEP0) kemungkinan besar
gagal karena hal yang sama, bukan karena PEP0-nya salah.

Jadi aturan barunya: **jangan pernah menumbuhkan FFS**. Kalau data baru
tidak muat, cari setelan kompresi yang lebih rapat.

Script ini mencoba beberapa kombinasi filter dan melaporkan mana yang
paling kecil, sebagai panduan memilih setelan di patch_dsdt_usb_v2.py.

Pakai:
    python 11-usb/lzma-fit.py <boot.img>
"""

import lzma
import struct
import sys
import uuid
import zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"


def fvh(d):
    p = d.find(b"_FVH")
    assert p >= 8, "no FV header"
    return p - 0x28


def iter_ffs(d, base, length):
    p = base + struct.unpack_from("<H", d, base + 0x30)[0]
    end = base + length
    while p + 24 <= end and p + 24 <= len(d):
        n = bytes(d[p:p + 16])
        t = d[p + 18]
        s = struct.unpack_from("<I", d, p + 20)[0] & 0xFFFFFF
        if s < 24 or p + s > end or p + s > len(d):
            return
        if not (n == b"\xff" * 16 and t == 0xFF):
            yield p, str(uuid.UUID(bytes_le=n)), t, s
        p = (p + s + 7) & ~7


def extract(src):
    raw = bytearray(open(src, "rb").read())
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    zs = zlib.decompressobj(31)
    payload = zs.decompress(bytes(raw[page:page + ksize])) + zs.flush()
    fd = bytearray(payload[0x90:0x90 + 0x2000000])

    cb = fvh(fd)
    cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]

    info = None
    for o, g, t, s in iter_ffs(fd, cb, cl):
        if g == FV_IMAGE_GUID:
            body = o + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            assert str(uuid.UUID(bytes_le=bytes(fd[body + 4:body + 20]))) == LZMA_GUID
            info = (o, s, body, sec, body + 24, sec - 0x18)
    assert info, "GUIDED LZMA FV_IMAGE not found"
    fv_ffs_off, fv_ffs_size, body_off, fv_sec, lstart, budget = info

    usize = struct.unpack_from("<Q", fd, lstart + 5)[0]
    fv = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(
        bytes(fd[lstart:lstart + budget]), max_length=usize)

    return fd, fv, lstart, budget, usize


def variant(**kw):
    f = {"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24,
         "lc": 3, "lp": 0, "pb": 2, "mode": lzma.MODE_NORMAL,
         "nice_len": 273, "mf": lzma.MF_BT4, "depth": 0}
    f.update(kw)
    return [f]


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2

    fd, fv, lstart, budget, usize = extract(sys.argv[1])
    print("usize  : %#x (%d)" % (usize, usize))
    print("budget : %#x (%d)" % (budget, budget))
    print()

    trials = [
        ("baseline (lc3 lp0 pb2 nice273 bt4)", variant()),
        ("pb0", variant(pb=0)),
        ("lc0", variant(lc=0)),
        ("lc0 pb0", variant(lc=0, pb=0)),
        ("lc1 pb0", variant(lc=1, pb=0)),
        ("lc0 pb0 nice=128", variant(lc=0, pb=0, nice_len=128)),
        ("lc4 pb0", variant(lc=4, pb=0)),
        ("lc3 pb2 bt4 depth512", variant(depth=512)),
        ("lc0 pb0 bt4 depth512", variant(lc=0, pb=0, depth=512)),
        ("lc2 lp0 pb0", variant(lc=2, pb=0)),
    ]

    best = None
    for label, filters in trials:
        try:
            comp = lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE, filters=filters)
        except Exception as e:
            print("%-36s GAGAL (%s)" % (label, e))
            continue
        n = len(comp)
        fit = "MUAT" if n <= budget else "lebih %d" % (n - budget)
        print("%-36s %8d  %s" % (label, n, fit))
        if best is None or n < best[1]:
            best = (label, n, filters)

    print()
    if best and best[1] <= budget:
        print("TERBAIK: %s -> %d (sisa %d byte)" % (best[0], best[1], budget - best[1]))
    else:
        print("Tidak ada setelan yang muat. Perlu mengecilkan isi FV")
        print("atau memilih base image lain.")
        if best:
            print("Paling kecil: %s -> %d (lebih %d)" % (best[0], best[1], best[1] - budget))
    return 0


if __name__ == "__main__":
    sys.exit(main())
