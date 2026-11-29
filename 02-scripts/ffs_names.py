#!/usr/bin/env python3
"""List FFS entries in a tissot boot image FvMain with their UI section names.

Usage: python ffs_names.py <boot.img>
"""
import lzma
import struct
import sys
import uuid
import zlib

LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"


def find_fv(data, start=0):
    pos = data.find(b"_FVH", start)
    if pos < 0:
        return None, None
    base = pos - 0x28
    return base, struct.unpack_from("<Q", data, base + 0x20)[0]


def iter_ffs(data, base, length):
    hdr = struct.unpack_from("<H", data, base + 0x30)[0]
    p = base + hdr
    end = base + length
    while p + 24 <= end and p + 24 <= len(data):
        name = data[p:p + 16]
        ftype = data[p + 18]
        size = struct.unpack_from("<I", data, p + 20)[0] & 0xFFFFFF
        if size < 24 or p + size > end:
            return
        if not (name == b"\xff" * 16 and ftype == 0xFF):
            yield p, name, ftype, size
        p = (p + size + 7) & ~7


def ui_name(data, off, size):
    """Walk the section stream of one FFS and return its UI section text."""
    p = off + 24
    end = off + size
    while p + 4 <= end:
        n = struct.unpack_from("<I", data, p)[0]
        ssize = n & 0xFFFFFF
        stype = (n >> 24) & 0xFF
        if ssize < 4 or p + ssize > end:
            return None
        if stype == 0x15:  # EFI_SECTION_USER_INTERFACE
            raw = data[p + 4:p + ssize]
            try:
                return raw.decode("utf-16-le").split("\x00")[0]
            except UnicodeDecodeError:
                return None
        p = (p + ssize + 3) & ~3
    return None


def main(path):
    raw = open(path, "rb").read()
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    zs = zlib.decompressobj(31)
    payload = zs.decompress(raw[page:page + ksize]) + zs.flush()
    fd = payload[0x90:0x90 + 0x2000000]
    base, length = find_fv(fd)

    for off, name, ftype, size in iter_ffs(fd, base, length):
        if str(uuid.UUID(bytes_le=bytes(name))).lower() == FV_IMAGE_GUID:
            body = off + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            lz = body + 24
            usize = struct.unpack_from("<Q", fd, lz + 5)[0]
            dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
            fvmain = dec.decompress(fd[lz:lz + sec - 0x18], max_length=usize)
            break

    mb, ml = find_fv(fvmain)
    rows = []
    for off, name, ftype, size in iter_ffs(fvmain, mb, ml):
        g = str(uuid.UUID(bytes_le=bytes(name)))
        rows.append((off, g, ftype, size, ui_name(fvmain, off, size)))

    print(f"{len(rows)} FFS in FvMain\n")
    print(f"{'offset':>9}  {'type':>4}  {'size':>7}  {'guid':38}  name")
    for off, g, t, s, n in rows:
        print(f"0x{off:07x}  0x{t:02x}  0x{s:06x}  {g}  {n or ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
