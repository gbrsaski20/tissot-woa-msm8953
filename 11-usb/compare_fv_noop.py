#!/usr/bin/env python3
import lzma
import struct
import uuid
import zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"


def fvh(d):
    p = d.find(b"_FVH")
    return p - 0x28


def iter_ffs(d, base, length):
    p = base + struct.unpack_from("<H", d, base + 0x30)[0]
    end = base + length
    while p + 24 <= end and p + 24 <= len(d):
        n = bytes(d[p:p + 16]); t = d[p + 18]
        s = struct.unpack_from("<I", d, p + 20)[0] & 0xFFFFFF
        if s < 24 or p + s > end or p + s > len(d):
            return
        if not (n == b"\xff" * 16 and t == 0xFF):
            yield p, str(uuid.UUID(bytes_le=n)), t, s
        p = (p + s + 7) & ~7


def get_fv(path):
    raw = open(path, "rb").read()
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    payload = zlib.decompress(raw[page:page + ksize], 31)
    fd = payload[0x90:0x90 + 0x2000000]
    cb = fvh(fd); cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]
    for o, g, t, s in iter_ffs(fd, cb, cl):
        if g == FV_IMAGE_GUID:
            body = o + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            assert str(uuid.UUID(bytes_le=bytes(fd[body + 4:body + 20]))) == LZMA_GUID
            ls = body + 24
            dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
            return dec.decompress(bytes(fd[ls:ls + sec - 0x18]))


a = get_fv(r"C:\Users\Administrator\Desktop\tissot-uefi-backup\03-images\boot-tissot-debug-keyfix55-dsdt-qcom24bf.img")
b = get_fv(r"C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\boot-keyfix55-noop-test.img")
print("sizes", len(a), len(b), "equal", a == b)
if a != b:
    i = next(i for i, (x, y) in enumerate(zip(a, b)) if x != y)
    print("first diff", hex(i))
    print("a", a[i - 32:i + 64].hex())
    print("b", b[i - 32:i + 64].hex())
    print("diff bytes", sum(1 for x, y in zip(a, b) if x != y))
    off = i - (i % 8)
    print("orig FFS 0x%x: %s" % (off, a[off:off + 32].hex()))
    print("noop FFS 0x%x: %s" % (off, b[off:off + 32].hex()))
