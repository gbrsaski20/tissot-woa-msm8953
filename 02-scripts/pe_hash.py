#!/usr/bin/env python3
"""Extract a named PE32 section from a FFS file inside a tissot boot.img and hash it.

Usage: python pe_hash.py <boot.img> <UI-name-or-guid-prefix>
"""
import hashlib, lzma, struct, sys, uuid, zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"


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


def sections(data, off, size):
    p = off + 24
    end = off + size
    while p + 4 <= end:
        n = struct.unpack_from("<I", data, p)[0]
        ssize = n & 0xFFFFFF
        stype = (n >> 24) & 0xFF
        if ssize < 4 or p + ssize > end:
            return
        yield stype, data[p + 4:p + ssize]
        p = (p + ssize + 3) & ~3


def ui_name(body):
    for stype, raw in body:
        if stype == 0x15:
            return raw.decode("utf-16-le", "replace").split("\x00")[0]
    return None


def fvmain_of(path):
    raw = open(path, "rb").read()
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    zs = zlib.decompressobj(31)
    payload = zs.decompress(raw[page:page + ksize]) + zs.flush()
    fd = payload[0x90:0x90 + 0x2000000]
    base, length = find_fv(fd)
    for off, name, ftype, size in iter_ffs(fd, base, length):
        g = str(uuid.UUID(bytes_le=bytes(name))).lower()
        if g == FV_IMAGE_GUID or g == LZMA_GUID:
            body = off + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            lz = body + 24
            usize = struct.unpack_from("<Q", fd, lz + 5)[0]
            dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
            return dec.decompress(fd[lz:lz + sec - 0x18], max_length=usize)
    raise SystemExit("no FV_IMAGE/GUIDED FFS found")


def main():
    path, want = sys.argv[1], sys.argv[2].lower()
    fv = fvmain_of(path)
    base, length = find_fv(fv)
    found = False
    for off, name, ftype, size in iter_ffs(fv, base, length):
        g = str(uuid.UUID(bytes_le=bytes(name))).lower()
        secs = list(sections(fv, off, size))
        nm = ui_name(secs)
        if want not in g.lower() and want not in (nm or "").lower():
            continue
        found = True
        for stype, raw in secs:
            if stype == 0x10:  # PE32
                peoff = struct.unpack_from("<I", raw, 0x3C)[0]
                machine = struct.unpack_from("<H", raw, peoff + 4)[0]
                print("%s  %-24s  PE %7d B  machine=0x%04x  sha256=%s" % (
                    path.split("/")[-1], nm or g[:8], len(raw), machine,
                    hashlib.sha256(raw).hexdigest()))
    if not found:
        print("%s: NOT FOUND (%s)" % (path, want))


if __name__ == "__main__":
    main()
