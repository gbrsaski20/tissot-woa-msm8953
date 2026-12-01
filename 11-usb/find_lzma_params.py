#!/usr/bin/env python3
"""Brute-force LZMA filter settings that reproduce keyfix55's inner stream."""
import itertools
import lzma
import struct
import uuid
import zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"


def fvh(d):
    p = d.find(b"_FVH")
    assert p >= 8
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


def main():
    raw = open(r"C:\Users\Administrator\Desktop\tissot-uefi-backup\03-images\boot-tissot-debug-keyfix55-dsdt-qcom24bf.img", "rb").read()
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    payload = zlib.decompress(raw[page:page + ksize], 31)
    fd = payload[0x90:0x90 + 0x2000000]

    cb = fvh(fd)
    cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]
    lstart = None
    budget = None
    for o, g, t, s in iter_ffs(fd, cb, cl):
        if g == FV_IMAGE_GUID:
            body = o + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            assert str(uuid.UUID(bytes_le=bytes(fd[body + 4:body + 20]))) == LZMA_GUID
            lstart, budget = body + 24, sec - 0x18
    assert lstart is not None

    dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
    fv = dec.decompress(bytes(fd[lstart:lstart + budget]))
    orig_len = budget - len(dec.unused_data)
    orig = bytes(fd[lstart:lstart + orig_len])
    print("FV", len(fv), "stream", hex(orig_len), "budget", hex(budget))
    print("orig header", orig[:13].hex())

    modes = [lzma.MODE_NORMAL, lzma.MODE_FAST]
    nices = [64, 273]
    mfs = [lzma.MF_BT4, lzma.MF_BT3, lzma.MF_HC4]
    depths = [0]

    best = []
    for mode, nice, mf, depth in itertools.product(modes, nices, mfs, depths):
        filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24,
                    "lc": 3, "lp": 0, "pb": 2, "mode": mode,
                    "nice_len": nice, "mf": mf, "depth": depth}]
        try:
            comp = bytearray(lzma.compress(fv, format=lzma.FORMAT_ALONE, filters=filters))
        except Exception:
            continue
        struct.pack_into("<Q", comp, 5, len(fv))
        comp = bytes(comp)
        if comp == orig:
            print("EXACT MATCH", mode, nice, mf, depth, hex(len(comp)))
            return
        common = 0
        for x, y in zip(comp, orig):
            if x != y:
                break
            common += 1
        best.append((common, abs(len(comp) - orig_len), mode, nice, mf, depth, len(comp)))

    best.sort(reverse=True)
    print("best candidates (common_prefix, len_delta, mode, nice, mf, depth, len):")
    for row in best[:12]:
        print(row)


if __name__ == "__main__":
    main()
