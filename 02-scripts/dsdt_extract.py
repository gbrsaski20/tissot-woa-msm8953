#!/usr/bin/env python3
"""dsdt_extract.py - lihat isi ACPI FFS di sebuah boot.img tissot.

Berguna untuk membandingkan DSDT antar image tanpa harus membongkar manual.
Semua offset dihitung ulang dari header, tidak ada yang di-hardcode.

Pakai:
  python dsdt_extract.py <boot.img>                # ringkasan + tulis DSDT.aml
  python dsdt_extract.py <boot.img> --out D.aml
"""
import argparse
import lzma
import os
import struct
import sys
import uuid
import zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
ACPI_GUID = "7e374e25-8e01-4fee-87f2-390c23c606cd"


def fvh(d):
    p = d.find(b"_FVH")
    assert p >= 8, "tidak ada FV header"
    return p - 0x28


def iter_ffs(d, base, length, stride=8):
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
        p = (p + s + stride - 1) & ~(stride - 1)


def load_dsdt(img):
    raw = bytearray(open(img, "rb").read())
    assert raw[:8] == b"ANDROID!", "bukan boot.img"
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    zs = zlib.decompressobj(31)
    payload = zs.decompress(bytes(raw[page:page + ksize])) + zs.flush()
    fd = bytearray(payload[0x90:0x90 + 0x2000000])

    cb = fvh(fd)
    cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]

    lz = None
    for o, g, t, s in iter_ffs(fd, cb, cl):
        if g == FV_IMAGE_GUID:
            body = o + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            assert str(uuid.UUID(bytes_le=bytes(fd[body + 4:body + 20]))) == LZMA_GUID
            lz = (body + 24, sec - 0x18)
    assert lz, "FV_IMAGE LZMA tidak ada"
    lstart, budget = lz

    usize = struct.unpack_from("<Q", fd, lstart + 5)[0]
    fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
                   .decompress(bytes(fd[lstart:lstart + budget]), max_length=usize))
    mb = fvh(fv)
    ml = struct.unpack_from("<Q", fv, mb + 0x20)[0]

    acpi = [e for e in iter_ffs(fv, mb, ml) if e[1] == ACPI_GUID]
    assert acpi, "ACPI FFS tidak ada"
    ao, ag, at, asize = acpi[0]

    q = ao + 24
    end = ao + asize
    secs = []
    while q + 4 <= end:
        sz = struct.unpack_from("<I", fv, q)[0] & 0xFFFFFF
        typ = fv[q + 3]
        if sz < 4 or q + sz > end:
            break
        secs.append((q, sz, typ, bytes(fv[q + 4:q + sz])))
        q = (q + sz + 3) & ~3

    dsdt = None
    for soff, ssz, typ, pl in secs:
        if typ == 0x19 and pl[:4] == b"DSDT":
            dsdt = (soff, ssz, pl)
            break
    assert dsdt, "section DSDT tidak ada"
    return {
        "fv": fv, "mb": mb, "ml": ml,
        "acpi_off": ao, "acpi_size": asize,
        "sections": secs, "dsdt": dsdt,
        "usize": usize,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("img")
    ap.add_argument("--out")
    a = ap.parse_args()

    r = load_dsdt(a.img)
    soff, ssz, dsdt = r["dsdt"]
    used = sum(((s + 3) & ~3) for _, s, _, _ in r["sections"])

    print("image      : %s" % os.path.basename(a.img))
    print("ACPI FFS   : @0x%x size 0x%x (%d B)" % (r["acpi_off"], r["acpi_size"], r["acpi_size"]))
    print("section    : %d" % len(r["sections"]))
    for o, s, t, p in r["sections"]:
        print("   @0x%06x type 0x%02x size 0x%05x pad->0x%05x  %r"
              % (o, t, s, (s + 3) & ~3, p[:4]))
    print("terpakai   : 0x%x, sisa ruang di FFS = 0x%x byte (%d B)"
          % (used, r["acpi_size"] - used, r["acpi_size"] - used))
    print("DSDT       : %d byte, stride section 0x%x" % (len(dsdt), (ssz + 3) & ~3))
    print("             headroom dalam section = %d byte" % (((ssz + 3) & ~3) - 4 - len(dsdt)))

    ids = [b"QCOM2430", b"PNP0D10", b"PNP0D15", b"USB0", b"URS0", b"PEP0", b"QCOM0304"]
    print("ID di DSDT : " + (", ".join(x.decode() for x in ids if x in dsdt) or "(tidak ada)"))

    out = a.out or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "out", os.path.basename(a.img).replace(".img", "") + "-DSDT.aml")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "wb").write(dsdt)
    print("ditulis    : %s" % out)


if __name__ == "__main__":
    main()
