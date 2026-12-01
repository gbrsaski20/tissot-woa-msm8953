#!/usr/bin/env python3
"""
build-dsdt-image.py - ganti DSDT di dalam boot.img tissot TANPA menumbuhkan FV.

Kenapa script ini ada
---------------------
`patch_dsdt_usb_v2.py` memperbesar guided FFS kalau hasil LZMA melebihi
budget. Untuk keyfix86 itu **fatal**:

    LZMA 0x56fcef / budget 0x56f100
    grew GUIDED FFS by 0xc00
    ConvertPages: failed to find range 102000 - 102FFF

FV di keyfix86 terpakai habis (60 FFS, sisa 12 byte), jadi menumbuhkan FFS
berarti menumbuhkan FV, dan itu merusak pemetaan memori saat DxeCore
mendekode. keyfix99 (PEP0) punya ukuran persis sama dan gagal dengan
gejala sama - kemungkinan besar bukan PEP0-nya yang salah, tapi image-nya.

Cara kerja script ini
---------------------
1. Ganti section DSDT di dalam ACPI FFS. Ukuran baru boleh lebih kecil
   (itu justru membantu) atau lebih besar, asal muat.
2. Kompres ulang seluruh FV, mencoba beberapa setelan LZMA. LZMA tidak
   monoton: data yang lebih kecil kadang menghasilkan output lebih besar,
   jadi satu setelan saja tidak cukup.
3. **Tidak pernah** menumbuhkan FV. Kalau tidak ada setelan yang muat,
   berhenti dengan pesan jelas alih-alih menghasilkan image rusak.

Pakai:
    python 11-usb/build-dsdt-image.py <src.img> <out.img> --dsdt-file new.aml
"""

import argparse
import hashlib
import lzma
import struct
import sys
import uuid
import zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
ACPI_GUID = "7e374e25-8e01-4fee-87f2-390c23c606cd"
DSDT_SECTION = 0x19


def align4(b):
    return bytes(b) + b"\x00" * ((-len(b)) % 4)


def section(kind, payload):
    n = len(payload) + 4
    return bytes([n & 255, (n >> 8) & 255, (n >> 16) & 255, kind]) + align4(payload)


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


def fix_fv_header(d, base, length):
    struct.pack_into("<Q", d, base + 0x20, length)
    hl = struct.unpack_from("<H", d, base + 0x30)[0]
    struct.pack_into("<H", d, base + 0x32, 0)
    t = sum(struct.unpack_from("<H", d, base + i)[0] for i in range(0, hl, 2))
    struct.pack_into("<H", d, base + 0x32, (0x10000 - (t & 0xFFFF)) & 0xFFFF)
    t = sum(struct.unpack_from("<H", d, base + i)[0] for i in range(0, hl, 2))
    assert (t & 0xFFFF) == 0, "FV header checksum"


def fix_ffs_checksum(d, off):
    h = bytearray(d[off:off + 24])
    h[16] = 0
    h[16] = (-(sum(h) - h[23] - h[17])) & 255
    d[off:off + 24] = h


def split_sections(body):
    out = []
    p = 0
    while p + 4 <= len(body):
        sz = struct.unpack_from("<I", body, p)[0] & 0xFFFFFF
        if sz < 4 or p + sz > len(body):
            break
        stride = (sz + 3) & ~3
        out.append((p, min(p + stride, len(body)), body[p + 3],
                    bytes(body[p:p + stride])))
        p += stride
    return out


def filters(**kw):
    f = {"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24,
         "lc": 3, "lp": 0, "pb": 2, "mode": lzma.MODE_NORMAL,
         "nice_len": 273, "mf": lzma.MF_BT4, "depth": 0}
    f.update(kw)
    return [f]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--dsdt-file", required=True)
    a = ap.parse_args()

    raw = bytearray(open(a.src, "rb").read())
    assert raw[:8] == b"ANDROID!", "not a boot.img"
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    rsize = struct.unpack_from("<I", raw, 16)[0]

    zs = zlib.decompressobj(31)
    payload = zs.decompress(bytes(raw[page:page + ksize])) + zs.flush()
    trailer = zs.unused_data
    fd = bytearray(payload[0x90:0x90 + 0x2000000])

    cb = fvh(fd)
    cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]

    lzinfo = None
    for o, g, t, s in iter_ffs(fd, cb, cl):
        if g == FV_IMAGE_GUID:
            body = o + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            assert str(uuid.UUID(bytes_le=bytes(fd[body + 4:body + 20]))) == LZMA_GUID
            lzinfo = (o, s, body, sec, body + 24, sec - 0x18)
    assert lzinfo, "GUIDED LZMA FV_IMAGE not found"
    fv_ffs_off, fv_ffs_size, body_off, fv_sec, lstart, budget = lzinfo

    usize = struct.unpack_from("<Q", fd, lstart + 5)[0]
    orig_comp_len = struct.unpack_from("<I", fd, lstart + 9)[0] or None
    fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
                   .decompress(bytes(fd[lstart:lstart + budget]), max_length=usize))
    mb = fvh(fv)
    ml = struct.unpack_from("<Q", fv, mb + 0x20)[0]

    print("usize        : %#x (%d)" % (usize, usize))
    print("budget       : %#x (%d)" % (budget, budget))

    acpi = [e for e in iter_ffs(fv, mb, ml) if e[1] == ACPI_GUID]
    assert len(acpi) == 1, "ACPI table FFS not found or duplicated"
    ao, ag, at, asize = acpi[0]

    abody = bytes(fv[ao + 24:ao + asize])
    secs = split_sections(abody)
    dsdt_sec = [s for s in secs if s[2] == DSDT_SECTION and s[3][4:8] == b"DSDT"]
    assert len(dsdt_sec) == 1, "exactly one DSDT section expected"
    s0, s1, _, sraw = dsdt_sec[0]
    old_dsdt = sraw[4:4 + struct.unpack_from("<I", sraw, 8)[0]]

    new_dsdt = bytearray(open(a.dsdt_file, "rb").read())
    assert new_dsdt[:4] == b"DSDT", "replacement is not a DSDT"
    struct.pack_into("<I", new_dsdt, 4, len(new_dsdt))
    new_dsdt[9] = 0
    new_dsdt[9] = (-sum(new_dsdt)) & 255
    assert (sum(new_dsdt) & 255) == 0, "replacement DSDT checksum"
    new_dsdt = bytes(new_dsdt)

    print("DSDT         : %d -> %d byte (delta %+d)"
          % (len(old_dsdt), len(new_dsdt), len(new_dsdt) - len(old_dsdt)))

    new_sec = section(DSDT_SECTION, new_dsdt)

    new_body = bytearray()
    for start, end, kind, rawsec in secs:
        new_body += new_sec if start == s0 else rawsec
    new_body += b"\xff" * ((len(abody) - len(new_body)) % 8)

    delta = len(new_body) - len(abody)
    assert delta % 8 == 0, "FFS growth must preserve 8-byte alignment"
    print("ACPI FFS     : %#x -> %#x (delta %+#x)" % (asinze := asize, 24 + len(new_body), delta))

    if delta > 0:
        room = ml - (ao + asize)
        print("ruang di FV setelah ACPI FFS: %d byte" % room)
        if delta > room:
            raise SystemExit(
                "\nBERHENTI: FFS baru butuh %d byte tapi FV hanya punya %d byte sisa.\n"
                "Menumbuhkan FV merusak pemetaan memori (lihat ConvertPages di keyfix104).\n"
                "Perkecil DSDT-nya." % (delta, room))

    fv[ao + 24:ao + asize] = new_body
    fv[ao + 20:ao + 23] = ((asize + delta) & 0xFFFFFF).to_bytes(3, "little")
    fix_ffs_checksum(fv, ao)

    if delta != 0:
        fv = fv[:mb + ml + delta]
        fv += b"\xff" * max(0, (mb + ml + delta) - len(fv))
        fix_fv_header(fv, mb, ml + delta)
    else:
        fix_fv_header(fv, mb, ml)

    print("FV           : %#x -> %#x" % (ml, ml + delta))

    # ---- cari setelan kompresi yang muat (LZMA tidak monoton) ----
    trials = [
        ("lc3 lp0 pb2 nice273", filters()),
        ("lc3 lp0 pb2 nice128", filters(nice_len=128)),
        ("lc3 lp0 pb2 depth512", filters(depth=512)),
        ("lc3 lp0 pb2 nice64", filters(nice_len=64)),
        ("lc3 lp0 pb2 mf=hc4", filters(mf=lzma.MF_HC4)),
        ("lc2 lp0 pb2", filters(lc=2)),
        ("lc3 lp0 pb2 nice273 d32", filters(depth=32)),
        ("lc4 lp0 pb2", filters(lc=4)),
        ("lc3 lp1 pb2", filters(lp=1)),
        ("lc3 lp0 pb1", filters(pb=1)),
    ]

    best = None
    data = bytes(fv)
    for label, flt in trials:
        try:
            comp = lzma.compress(data, format=lzma.FORMAT_ALONE, filters=flt)
        except Exception as e:
            print("  %-28s gagal (%s)" % (label, e))
            continue
        n = len(comp)
        mark = "MUAT" if n <= budget else "lebih %d" % (n - budget)
        print("  %-28s %8d  %s" % (label, n, mark))
        if n <= budget and (best is None or n < best[1]):
            best = (label, n, comp)

    if best is None:
        raise SystemExit("\nBERHENTI: tidak ada setelan LZMA yang muat di budget %d." % budget)

    label, n, comp = best
    print("dipakai      : %s -> %d (sisa %d byte)" % (label, n, budget - n))

    comp = bytearray(comp)
    struct.pack_into("<Q", comp, 5, len(fv))
    fd[lstart:lstart + budget] = bytes(comp) + b"\xff" * (budget - len(comp))
    fix_fv_header(fd, cb, cl)

    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    body = bytes(payload[:0x90]) + bytes(fd)
    gz = (b"\x1f\x8b\x08\x00" + struct.pack("<I", 0x6B079ADA) + b"\x00\x03" +
          co.compress(body) + co.flush() +
          struct.pack("<II", zlib.crc32(body) & 0xFFFFFFFF,
                      len(payload) & 0xFFFFFFFF))
    kern = gz + trailer
    hdr = bytearray(raw[:page])
    struct.pack_into("<I", hdr, 8, len(kern))
    outbuf = bytearray(hdr) + kern
    while len(outbuf) % page:
        outbuf.append(0)
    ram_off = page + ((ksize + page - 1) // page) * page
    outbuf += raw[ram_off:ram_off + rsize]
    while len(outbuf) % page:
        outbuf.append(0)

    open(a.out, "wb").write(outbuf)
    print("wrote        :", a.out, len(outbuf), "byte")
    print("sha256       :", hashlib.sha256(outbuf).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
