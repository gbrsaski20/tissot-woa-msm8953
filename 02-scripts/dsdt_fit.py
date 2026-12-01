#!/usr/bin/env python3
"""dsdt_fit.py - cari varian DSDT yang stream LZMA-nya benar-benar MUAT.

Latar belakang
--------------
FVMAIN image tissot yang terbukti boot berada di batas kompresi absolut:
LzmaCompress d24 menghasilkan tepat 5.720.600 byte = budget, sisa 0 byte.
Artinya perubahan APA PUN pada DSDT berisiko melewati budget, karena LZMA
tidak monoton (v2 yang 3 byte lebih kecil justru menghasilkan +2.232 byte).

Karena itu tidak cukup "perkecil DSDT". Yang menentukan adalah ukuran hasil
kompresi. Skrip ini mengompilasi banyak varian DSDT, mengompres masing-masing
seperti firmware (LzmaCompress d24, dictionary 16 MB - WAJIB sama dengan asli,
d25/d26 memperbesar window dan membuat LzmaDecode gagal), lalu melaporkan
mana yang muat.

Pakai: python dsdt_fit.py
"""
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ACPI = os.path.join(HERE, "acpi")
IASL = os.path.join(HERE, "..", "11-usb", "iasl-win", "iasl.exe")
LZ = os.path.join(HERE, "..", "full", "work", "edk2-msm", "Common", "edk2",
                  "BaseTools", "Source", "C", "bin", "LzmaCompress.exe")
BASE_IMG = "C:/Users/Administrator/Downloads/boot-tissot-otg-vbus.img"


def load_fv(img):
    import lzma
    import zlib
    d = open(img, "rb").read()
    page = struct.unpack_from("<I", d, 36)[0]
    ks = struct.unpack_from("<I", d, 8)[0]
    payload = zlib.decompressobj(31).decompress(d[page:page + ks])
    fd = payload[0x90:0x90 + 0x2000000]
    o = 0xce20
    sec = struct.unpack_from("<I", fd, o + 24)[0] & 0xFFFFFF
    budget = sec - 0x18
    blob = fd[o + 24 + 24:o + 24 + 24 + budget]
    usize = struct.unpack_from("<Q", blob, 5)[0]
    fv = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(blob, max_length=usize)
    return fv, budget


def csize(data, tmp, dd="24"):
    fp = os.path.join(tmp, "x.bin")
    open(fp, "wb").write(data)
    op = os.path.join(tmp, "x.lz")
    if os.path.exists(op):
        os.remove(op)
    subprocess.run([LZ, "-a", "1", "d", dd, "-e", "-o", op, fp], capture_output=True)
    return os.path.getsize(op)


def build_fv(fv, ao, asize, new_dsdt_bytes, secs_s0):
    """Kembalikan FV baru dengan section DSDT diganti."""
    def align4(b):
        return bytes(b) + b"\x00" * ((-len(b)) % 4)

    def mksec(kind, payload):
        n = len(payload) + 4
        return bytes([n & 255, (n >> 8) & 255, (n >> 16) & 255, kind]) + align4(payload)

    new = bytearray(open(BASE_IMG, "rb").read())  # placeholder, tidak dipakai
    return None


def main():
    fv, budget = load_fv(BASE_IMG)
    print("budget LZMA (d24, dict 16MB) : %d" % budget)
    print("FVMAIN asli                  : %d" % len(fv))
    tmp = tempfile.mkdtemp()
    print("kompresi FVMAIN asli         : %d (sisa %d)\n"
          % (csize(fv, tmp), budget - csize(fv, tmp)))

    # cari offset ACPI FFS + section DSDT
    import uuid
    ACPI_GUID = "7e374e25-8e01-4fee-87f2-390c23c606cd"
    mb = fv.find(b"_FVH") - 0x28
    ml = struct.unpack_from("<Q", fv, mb + 0x20)[0]
    p = mb + struct.unpack_from("<H", fv, mb + 0x30)[0]
    ao = asize = None
    while p + 24 <= mb + ml:
        s = struct.unpack_from("<I", fv, p + 20)[0] & 0xFFFFFF
        if s < 24:
            break
        if str(uuid.UUID(bytes_le=bytes(fv[p:p + 16]))) == ACPI_GUID:
            ao, asize = p, s
            break
        p = (p + s + 7) & ~7
    assert ao, "ACPI FFS tidak ketemu"

    secs = []
    q = ao + 24
    end = ao + asize
    while q + 4 <= end:
        sz = struct.unpack_from("<I", fv, q)[0] & 0xFFFFFF
        if sz < 4 or q + sz > end:
            break
        secs.append((q, sz, fv[q + 3]))
        q += (sz + 3) & ~3

    variants = sorted(f for f in os.listdir(ACPI) if f.endswith(".aml"))
    print("Varian DSDT di %s:\n" % ACPI)
    best = None
    for v in variants:
        aml = open(os.path.join(ACPI, v), "rb").read()
        body = bytearray()
        for q2, sz2, typ2 in secs:
            if typ2 == 0x19 and fv[q2 + 4:q2 + 8] == b"DSDT":
                n = len(aml) + 4
                sec = (bytes([n & 255, (n >> 8) & 255, (n >> 16) & 255, 0x19])
                       + aml + b"\x00" * ((-len(aml)) % 4))
            else:
                sec = bytes(fv[q2:q2 + ((sz2 + 3) & ~3)])
            body += sec
        new_asize = (24 + len(body) + 7) & ~7
        nfv = bytearray(fv[:mb + ml])
        nfv[ao + 24:ao + 24 + len(body)] = body
        hdr = bytearray(nfv[ao:ao + 24])
        hdr[20:23] = (new_asize & 0xFFFFFF).to_bytes(3, "little")
        hdr[16] = 0
        hdr[16] = (-(sum(hdr) - hdr[23] - hdr[17])) & 255
        nfv[ao:ao + 24] = hdr
        delta = new_asize - asize
        nl = mb + ml + delta
        nfv = nfv[:nl]
        # header FV
        struct.pack_into("<Q", nfv, mb + 0x20, nl - mb)
        hl = struct.unpack_from("<H", nfv, mb + 0x30)[0]
        struct.pack_into("<H", nfv, mb + 0x32, 0)
        t = sum(struct.unpack_from("<H", nfv, mb + i)[0] for i in range(0, hl, 2))
        struct.pack_into("<H", nfv, mb + 0x32, (0x10000 - (t & 0xFFFF)) & 0xFFFF)

        sz = csize(bytes(nfv), tmp)
        fit = sz <= budget
        d = len(aml) - 786
        print("  %-22s DSDT %4d (%+4d)  LZMA %8d  %s"
              % (v, len(aml), d, sz, "MUAT  sisa %d" % (budget - sz) if fit else "lebih %d" % (sz - budget)))
        if fit and (best is None or sz < best[1]):
            best = (v, sz)

    print()
    if best:
        print("TERBAIK: %s -> %d byte (sisa %d)" % (best[0], best[1], budget - best[1]))
    else:
        print("TIDAK ADA varian yang muat.")
        print("Kesimpulan: FVMAIN ini tidak bisa diubah tanpa menumbuhkan FFS2,")
        print("atau tanpa membuang isi lain di dalam FV.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
