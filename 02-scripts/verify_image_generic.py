#!/usr/bin/env python3
"""Independent structural verification for any tissot boot.img.

Usage:
  verify_image_generic.py <boot.img> [expected_ffs_count] [required_names_csv]

Structural validity is NOT proof that the image will boot.
"""
import hashlib, lzma, struct, sys, uuid, zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
ok = True


def chk(c, msg):
    global ok
    print(("PASS " if c else "FAIL ") + msg)
    ok &= bool(c)


def find_fv(d, start=0):
    pos = d.find(b"_FVH", start)
    return None if pos < 0 else pos - 0x28


def iter_ffs(d, b, l):
    p = b + struct.unpack_from("<H", d, b + 0x30)[0]
    e = b + l
    while p + 24 <= e and p + 24 <= len(d):
        n = d[p:p + 16]
        t = d[p + 18]
        s = struct.unpack_from("<I", d, p + 20)[0] & 0xFFFFFF
        if s < 24 or p + s > e:
            return
        if not (n == b"\xff" * 16 and t == 0xFF):
            yield p, str(uuid.UUID(bytes_le=bytes(n))), t, s
        p = (p + s + 7) & ~7


def sections(d, off, size):
    p = off + 24
    e = off + size
    out = []
    while p + 4 <= e:
        n = struct.unpack_from("<I", d, p)[0] & 0xFFFFFF
        kind = d[p + 3]
        if n < 4 or p + n > e:
            break
        out.append((kind, bytes(d[p + 4:p + n])))
        p = (p + n + 3) & ~3
    return out


def ui_name(secs):
    for kind, raw in secs:
        if kind == 0x15:
            return raw.decode("utf-16-le", "replace").rstrip("\x00")
    return None


def fv_ok(d, b, l, name):
    hl = struct.unpack_from("<H", d, b + 0x30)[0]
    t = sum(struct.unpack_from("<H", d, b + i)[0] for i in range(0, hl, 2))
    chk((t & 0xFFFF) == 0, f"{name}: FV header checksum")
    chk(struct.unpack_from("<Q", d, b + 0x20)[0] == l,
        f"{name}: FvLength == {l:#x}")
    ents = list(iter_ffs(d, b, l))
    bad = [g for p, g, ty, s in ents
           if (sum(d[p:p + 24]) - d[p + 23] - d[p + 17]) & 255]
    chk(not bad, f"{name}: {len(ents)} FFS header checksums")
    if ents:
        last = ents[-1]
        lend = (last[0] + last[3] + 7) & ~7
        tail = bytes(d[lend:min(b + l, len(d))])
        chk(lend <= b + l, f"{name}: last file inside FV")
        chk(tail.strip(b"\xff") == b"",
            f"{name}: free space after last file is all 0xFF")
    return ents


def main():
    path = sys.argv[1]
    expected = int(sys.argv[2]) if len(sys.argv) > 2 else None
    required = [x.strip().lower() for x in sys.argv[3].split(",")] \
        if len(sys.argv) > 3 and sys.argv[3].strip() else []

    raw = open(path, "rb").read()
    chk(raw[:8] == b"ANDROID!", "android header magic")
    page = struct.unpack_from("<I", raw, 36)[0]
    ks = struct.unpack_from("<I", raw, 8)[0]
    chk(len(raw) % page == 0, "image page aligned")
    z = zlib.decompressobj(31)
    payload = z.decompress(raw[page:page + ks]) + z.flush()
    chk(len(payload) == 0x2000090, "payload length 0x2000090")
    chk(len(z.unused_data) == 269968, "DTB trailer intact (269968 B)")

    fd = bytearray(payload[0x90:0x90 + 0x2000000])
    cb = find_fv(fd)
    chk(cb is not None, "compact FV found")
    cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]
    ce = fv_ok(fd, cb, cl, "compact")

    lz = None
    for o, g, t, s in ce:
        if g in (FV_IMAGE_GUID, LZMA_GUID):
            body = o + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            lz = (body + 24, sec - 0x18)
    chk(lz is not None, "LZMA GUIDED section found")
    lstart, budget = lz
    usize = struct.unpack_from("<Q", fd, lstart + 5)[0]
    fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
                   .decompress(bytes(fd[lstart:lstart + budget]),
                               max_length=usize))
    chk(len(fv) == usize, f"LZMA decodes to declared size {usize:#x}")
    mb = find_fv(fv)
    ml = struct.unpack_from("<Q", fv, mb + 0x20)[0]
    chk(ml <= len(fv) and bytes(fv[ml:]).strip(b"\xff") == b"",
        f"FvMain FvLength {ml:#x} <= buffer {len(fv):#x}, tail is 0xFF padding")
    ents = fv_ok(fv, mb, ml, "FvMain")

    if expected is not None:
        chk(len(ents) == expected, f"FFS count == {expected} (got {len(ents)})")

    print("\nFFS in FvMain:")
    names = {}
    for p, g, t, s in ents:
        nm = ui_name(sections(fv, p, s))
        names[(nm or "").lower()] = g
        print("  0x%07x  0x%02x  0x%06x  %s  %s" % (p, t, s, g, nm or ""))

    # PE machine check for every DXE driver carrying a PE32 section.
    for p, g, t, s in ents:
        if t != 0x07:
            continue
        for kind, secraw in sections(fv, p, s):
            if kind == 0x10 and secraw[:2] == b"MZ":
                po = struct.unpack_from("<I", secraw, 0x3C)[0]
                machine = struct.unpack_from("<H", secraw, po + 4)[0]
                nm = ui_name(sections(fv, p, s)) or g[:8]
                chk(machine == 0xAA64, f"PE machine AA64: {nm}")

    for want in required:
        chk(any(want in (nm or "").lower() or want in g.lower()
                for (nm, g) in names.items()),
            f"required module present: {want}")

    print("\nRESULT:", "ALL CHECKS PASSED" if ok else "FAILURES PRESENT")
    print("sha256", hashlib.sha256(raw).hexdigest())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
