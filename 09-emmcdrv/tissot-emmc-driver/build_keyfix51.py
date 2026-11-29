#!/usr/bin/env python3
"""keyfix51: swap ONLY the TissotEmmcDxe FFS inside keyfix50 for the v3 build.

keyfix50 already has the standalone eMMC driver and the SimpleInit menu is sane, so the
only thing that changes here is the driver payload (read-only -> writeable above
WRITE_FLOOR_LBA).  Everything else in the image stays byte-identical.

Usage:
  python build_keyfix51.py <keyfix50.img> <TissotEmmcDxe-v3.efi> <out.img>
"""
import hashlib, lzma, os, struct, sys, uuid, zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
DRV_GUID = "b7a41e2c-5d93-4c18-9f06-3a8e2d7c1b50"
NSH_FVMAIN_GUID = "a1b2c3d4-1111-2222-3333-444455556666"
METRONOME_ARCH = "26baccb2-6f42-11d4-bce7-0080c73c8881"


def align4(b): return bytes(b) + b"\x00" * ((-len(b)) % 4)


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
    body = section(0x13, dep) + section(0x10, pe) + section(0x15, name.encode("utf-16-le") + b"\0\0")
    return ffs(guid, 0x07, body)


def find_fv(d, start=0):
    p = d.find(b"_FVH", start)
    assert p >= 0, "no FV found"
    return p - 0x28


def iter_ffs(d, b, l):
    p = b + struct.unpack_from("<H", d, b + 0x30)[0]
    e = b + l
    while p + 24 <= e and p + 24 <= len(d):
        n = d[p:p + 16]; t = d[p + 18]; s = struct.unpack_from("<I", d, p + 20)[0] & 0xFFFFFF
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
    SRC = sys.argv[1]
    PE = sys.argv[2]
    OUT = sys.argv[3]

    raw = open(SRC, "rb").read()
    assert raw[:8] == b"ANDROID!"
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    rsize = struct.unpack_from("<I", raw, 16)[0]
    zs = zlib.decompressobj(31)
    payload = zs.decompress(raw[page:page + ksize]) + zs.flush()
    trailer = zs.unused_data
    assert len(payload) == 0x2000090, hex(len(payload))
    fd = bytearray(payload[0x90:0x90 + 0x2000000])

    pe = bytearray(open(PE, "rb").read())
    peoff = struct.unpack_from("<I", pe, 0x3C)[0]
    assert struct.unpack_from("<H", pe, peoff + 4)[0] == 0xAA64, "PE is not AArch64"
    struct.pack_into("<H", pe, peoff + 24 + 70, 0)          # DllCharacteristics := 0 (as GenFw does)
    print(f"new PE: {len(pe)} bytes, machine AA64")

    # ---- locate the LZMA-compressed FvMain inside the compact FV -----------------
    cb = find_fv(fd); cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]
    lz = None
    for o, g, t, s in iter_ffs(fd, cb, cl):
        if g == FV_IMAGE_GUID:
            body = o + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            assert str(uuid.UUID(bytes_le=bytes(fd[body + 4:body + 20]))) == LZMA_GUID
            lz = (body + 24, sec - 0x18)
    lstart, budget = lz
    usize = struct.unpack_from("<Q", fd, lstart + 5)[0]
    fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
                   .decompress(bytes(fd[lstart:lstart + budget]), max_length=usize))
    mb = find_fv(fv); ml = struct.unpack_from("<Q", fv, mb + 0x20)[0]
    ents = list(iter_ffs(fv, mb, ml))
    print(f"FvMain {ml:#x} B, {len(ents)} FFS entries")

    idx = [i for i, e in enumerate(ents) if e[1] == DRV_GUID]
    assert len(idx) == 1, f"TissotEmmcDxe FFS count = {len(idx)}"
    i = idx[0]
    cut = ents[i][0]
    tail = ents[i + 1:]
    assert all(t[1] == NSH_FVMAIN_GUID for t in tail), \
        f"unexpected files after the driver: {[t[1] for t in tail]}"
    keep = b""
    for o, g, t, s in tail:
        keep += bytes(fv[o:o + s]) + b"\xff" * ((-s) % 8)
    print(f"replacing driver at {cut:#x} (old {ents[i][3]:#x} B), keeping {len(tail)} file(s) after it")

    drv = driver_ffs(DRV_GUID, bytes(pe), "TissotEmmcDxe", [METRONOME_ARCH])
    blob = drv + keep
    need = (cut + len(blob) + 7) & ~7
    if need > len(fv):                       # grow the FV with free space (0xFF) if needed
        fv.extend(b"\xff" * (need - len(fv)))
        print(f"FvMain grew by {need - ml:#x} B to fit the larger driver")
    fv[cut:cut + len(blob)] = blob
    mend = need
    fv[mend:] = b"\xff" * (len(fv) - mend)
    fv = fv[:mend]
    fix_fv_header(fv, mb, mend)
    print(f"FvMain {ml:#x} -> {mend:#x}, driver FFS {ents[i][3]:#x} -> {len(drv):#x}")

    filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24, "lc": 3, "lp": 0, "pb": 2,
                "mode": lzma.MODE_NORMAL, "nice_len": 273, "mf": lzma.MF_BT4, "depth": 0}]
    comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE, filters=filters))
    struct.pack_into("<Q", comp, 5, len(fv))
    print(f"LZMA {len(comp):#x} of budget {budget:#x} (free {budget - len(comp):#x})")
    assert len(comp) <= budget, "recompressed FvMain no longer fits"
    fd[lstart:lstart + budget] = bytes(comp) + b"\xff" * (budget - len(comp))
    fix_fv_header(fd, cb, cl)

    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    body = bytes(payload[:0x90]) + bytes(fd)
    gz = (b"\x1f\x8b\x08\x00" + struct.pack("<I", 0x6B079ADA) + b"\x00\x03" + co.compress(body) + co.flush()
          + struct.pack("<II", zlib.crc32(body) & 0xFFFFFFFF, len(payload) & 0xFFFFFFFF))
    new_kern = gz + trailer
    hdr = bytearray(raw[:page]); struct.pack_into("<I", hdr, 8, len(new_kern))
    out = bytearray(hdr) + new_kern
    while len(out) % page: out.append(0)
    ram_off = page + ((ksize + page - 1) // page) * page
    out += raw[ram_off:ram_off + rsize]
    while len(out) % page: out.append(0)
    open(OUT, "wb").write(out)
    print("wrote", OUT, len(out), "\nsha256", hashlib.sha256(out).hexdigest())


if __name__ == "__main__":
    main()
