#!/usr/bin/env python3
"""Insert (not swap) a DXE driver FFS into a tissot boot.img.

Needed because a pure FDF build does not contain TissotEmmcDxe (it was added
to keyfix50..52 by patching the image).  After a full build of the USB-enabled
tree, run this to put the working eMMC driver back.

Usage:
  python insert_ffs.py <src.img> <driver.efi> <GUID> <UI-name> <out.img>
"""
import hashlib, lzma, struct, sys, uuid, zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
METRONOME_ARCH = "26baccb2-6f42-11d4-bce7-0080c73c8881"


def align4(b):
    return bytes(b) + b"\x00" * ((-len(b)) % 4)


def section(kind, payload):
    n = len(payload) + 4
    return bytes([n & 255, (n >> 8) & 255, (n >> 16) & 255, kind]) + align4(payload)


def ffs(guid, ftype, sections_blob):
    size = 24 + len(sections_blob)
    h = bytearray(uuid.UUID(guid).bytes_le)
    h += bytes([0, 0xAA, ftype, 0x00, size & 255, (size >> 8) & 255, (size >> 16) & 255, 0xF8])
    h[16] = (-(sum(h[:24]) - h[23] - h[17])) & 255
    out = bytes(h) + sections_blob
    out += b"\xff" * ((-len(out)) % 8)
    assert (sum(out[:24]) - out[23] - out[17]) % 256 == 0
    return out


def driver_ffs(guid, pe, name, depex_guids):
    dep = b"".join(b"\x02" + uuid.UUID(g).bytes_le for g in depex_guids) + b"\x08"
    body = section(0x13, dep) + section(0x10, pe) + \
           section(0x15, name.encode("utf-16-le") + b"\0\0")
    return ffs(guid, 0x07, body)


def find_fv(d, start=0):
    p = d.find(b"_FVH", start)
    assert p >= 0, "no FV found"
    return p - 0x28


def iter_ffs(d, b, l):
    p = b + struct.unpack_from("<H", d, b + 0x30)[0]
    e = b + l
    while p + 24 <= e and p + 24 <= len(d):
        n = d[p:p + 16]
        t = d[p + 18]
        s = struct.unpack_from("<I", d, p + 20)[0] & 0xFFFFFF
        if s < 24 or p + s > e or p + s > len(d):
            return
        if not (n == b"\xff" * 16 and t == 0xFF):
            yield p, str(uuid.UUID(bytes_le=bytes(n))), t, s
        p = (p + s + 7) & ~7


def fix_fv_header(d, b, length):
    struct.pack_into("<Q", d, b + 0x20, length)
    hl = struct.unpack_from("<H", d, b + 0x30)[0]
    struct.pack_into("<H", d, b + 0x32, 0)
    t = sum(struct.unpack_from("<H", d, b + i)[0] for i in range(0, hl, 2))
    struct.pack_into("<H", d, b + 0x32, (0x10000 - (t & 0xFFFF)) & 0xFFFF)
    t = sum(struct.unpack_from("<H", d, b + i)[0] for i in range(0, hl, 2))
    assert (t & 0xFFFF) == 0


def main():
    src, pe_path, guid, name, out = sys.argv[1:6]

    raw = open(src, "rb").read()
    assert raw[:8] == b"ANDROID!"
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    rsize = struct.unpack_from("<I", raw, 16)[0]
    zs = zlib.decompressobj(31)
    payload = zs.decompress(raw[page:page + ksize]) + zs.flush()
    trailer = zs.unused_data
    assert len(payload) == 0x2000090, hex(len(payload))
    fd = bytearray(payload[0x90:0x90 + 0x2000000])

    pe = bytearray(open(pe_path, "rb").read())
    peoff = struct.unpack_from("<I", pe, 0x3C)[0]
    assert struct.unpack_from("<H", pe, peoff + 4)[0] == 0xAA64, "PE is not AArch64"
    struct.pack_into("<H", pe, peoff + 24 + 70, 0)   # GenFw zeroes DllCharacteristics

    cb = find_fv(fd)
    cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]
    lz = None
    fv_ffs_off = None
    fv_ffs_size = None
    fv_sec = None
    for o, g, t, s in iter_ffs(fd, cb, cl):
        if g == FV_IMAGE_GUID:
            body = o + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            assert str(uuid.UUID(bytes_le=bytes(fd[body + 4:body + 20]))) == LZMA_GUID
            lz = (body + 24, sec - 0x18)
            fv_ffs_off = o
            fv_ffs_size = s
            fv_sec = sec
    assert lz is not None, "FV_IMAGE_GUID FFS not found in compact FV"
    lstart, budget = lz
    usize = struct.unpack_from("<Q", fd, lstart + 5)[0]
    fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
                   .decompress(bytes(fd[lstart:lstart + budget]), max_length=usize))
    mb = find_fv(fv)
    ml = struct.unpack_from("<Q", fv, mb + 0x20)[0]
    ents = list(iter_ffs(fv, mb, ml))
    print(f"FvMain {ml:#x} B, {len(ents)} FFS entries")

    assert all(e[1] != guid for e in ents), f"{guid} already present -- refusing duplicate"

    last = ents[-1]
    cut = (last[0] + last[3] + 7) & ~7
    free = ml - cut
    print(f"free space after last FFS: {free:#x} B")

    new = driver_ffs(guid, bytes(pe), name, [METRONOME_ARCH])
    print(f"new FFS: {len(new):#x} B")
    need = cut + len(new)
    if need > len(fv):
        fv.extend(b"\xff" * (need - len(fv)))
    fv[cut:cut + len(new)] = new
    mend = (need + 7) & ~7
    fv[mend:] = b"\xff" * (len(fv) - mend)
    fv = fv[:mend]
    fix_fv_header(fv, mb, mend)
    print(f"FvMain {ml:#x} -> {mend:#x}")

    filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24, "lc": 3, "lp": 0, "pb": 2,
                "mode": lzma.MODE_NORMAL, "nice_len": 273, "mf": lzma.MF_BT4, "depth": 0}]
    comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE, filters=filters))
    struct.pack_into("<Q", comp, 5, len(fv))
    print(f"LZMA {len(comp):#x} of budget {budget:#x} (free {budget - len(comp):#x})")

    if len(comp) > budget:
        # LOCAL PATCH: grow the LZMA FV_IMAGE FFS into the compact FV's free
        # space instead of failing. FVMAIN_COMPACT is 0x2000000 bytes but only
        # ~0xadb78 is used, so this is safe and preserves every module.
        delta = (len(comp) - budget + 0x17) & ~7
        new_sec = fv_sec + delta
        new_ffs_size = fv_ffs_size + delta
        assert new_sec < (1 << 24) and new_ffs_size < (1 << 24), "FFS size overflow"

        body = fv_ffs_off + 24
        sec_raw = struct.unpack_from("<I", fd, body)[0]
        struct.pack_into("<I", fd, body, (sec_raw & ~0xFFFFFF) | new_sec)

        size_raw = struct.unpack_from("<I", fd, fv_ffs_off + 20)[0]
        struct.pack_into("<I", fd, fv_ffs_off + 20,
                         (size_raw & ~0xFFFFFF) | new_ffs_size)

        hdr = bytearray(fd[fv_ffs_off:fv_ffs_off + 24])
        hdr[16] = 0  # checksum field must be cleared before recomputing
        hdr[16] = (-(sum(hdr[:24]) - hdr[23] - hdr[17])) & 255
        fd[fv_ffs_off:fv_ffs_off + 24] = hdr

        budget += delta
        print(f"grew LZMA FFS by {delta:#x}: section {fv_sec:#x}->{new_sec:#x}, "
              f"FFS {fv_ffs_size:#x}->{new_ffs_size:#x}, budget {budget:#x}")

    assert len(comp) <= budget, "recompressed FvMain no longer fits"
    fd[lstart:lstart + budget] = bytes(comp) + b"\xff" * (budget - len(comp))
    fix_fv_header(fd, cb, cl)

    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    body = bytes(payload[:0x90]) + bytes(fd)
    gz = (b"\x1f\x8b\x08\x00" + struct.pack("<I", 0x6B079ADA) + b"\x00\x03" +
          co.compress(body) + co.flush() +
          struct.pack("<II", zlib.crc32(body) & 0xFFFFFFFF, len(payload) & 0xFFFFFFFF))
    new_kern = gz + trailer
    hdr = bytearray(raw[:page])
    struct.pack_into("<I", hdr, 8, len(new_kern))
    outbuf = bytearray(hdr) + new_kern
    while len(outbuf) % page:
        outbuf.append(0)
    ram_off = page + ((ksize + page - 1) // page) * page
    outbuf += raw[ram_off:ram_off + rsize]
    while len(outbuf) % page:
        outbuf.append(0)
    open(out, "wb").write(outbuf)
    print("wrote", out, len(outbuf), "\nsha256", hashlib.sha256(outbuf).hexdigest())


if __name__ == "__main__":
    main()
