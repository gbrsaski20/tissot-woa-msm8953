#!/usr/bin/env python3
"""Inject four USB host drivers into the known-good keyfix52-venhw boot image.

Differences from insert_ffs.py:
  - inserts several FFS at once
  - grows the existing Apriori FFS by one GUID (TissotUsbDxe)
  - keeps every original FFS byte-identical apart from Apriori size/checksum
  - recomputes both inner and outer FV checksums, grows the GUIDED section if
    the recompressed FvMain no longer fits its old budget
"""
import argparse, hashlib, lzma, struct, sys, uuid, zlib, os

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
APRIORI_GUID = "fc510ee7-ffdc-11d4-bd41-0080c73c8881"
DRIVER_GUID = "3d9e7a41-6b28-4f0c-8d17-59a2c4e6b8f3"

DRIVERS = [
    ("TissotUsbDxe",              "3d9e7a41-6b28-4f0c-8d17-59a2c4e6b8f3"),
    ("NonDiscoverablePciDeviceDxe","71fd84cd-353b-464d-b7a4-6ea7b96995cb"),
    ("XhciDxe",                   "b7f50e91-a759-412c-ade4-dcd03e7f7c28"),
    ("UsbKbDxe",                  "2d2e62cf-9ecf-43b7-8219-94e7fc713dfe"),
]


def align4(b):
    return bytes(b) + b"\x00" * ((-len(b)) % 4)


def section(kind, payload):
    n = len(payload) + 4
    assert n < (1 << 24)
    return bytes([n & 255, (n >> 8) & 255, (n >> 16) & 255, kind]) + align4(payload)


def ffs_header(guid, ftype, size):
    h = bytearray(uuid.UUID(guid).bytes_le)
    h += bytes([0, 0xAA, ftype, 0x00, size & 255, (size >> 8) & 255,
                (size >> 16) & 255, 0xF8])
    h[16] = (-(sum(h[:24]) - h[23] - h[17])) & 255
    return h


def driver_ffs(guid, pe, name):
    body = section(0x13, b"\x08") + section(0x10, pe) + \
           section(0x15, name.encode("utf-16-le") + b"\0\0")
    out = bytes(ffs_header(guid, 0x07, 24 + len(body))) + body
    out += b"\xff" * ((-len(out)) % 8)
    return out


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("outdir")
    ap.add_argument("out")
    ap.add_argument("--build-root", default="C:/Users/Administrator/Desktop/tissot-uefi-backup/full/work/edk2-msm/workspace/Build/tissot/RELEASE_CLANG38/AARCH64")
    a = ap.parse_args()

    raw = bytearray(open(a.src, "rb").read())
    assert raw[:8] == b"ANDROID!", "not a boot.img"
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    rsize = struct.unpack_from("<I", raw, 16)[0]
    zs = zlib.decompressobj(31)
    payload = zs.decompress(bytes(raw[page:page + ksize])) + zs.flush()
    trailer = zs.unused_data
    assert len(payload) == 0x2000090, hex(len(payload))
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
    fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
                   .decompress(bytes(fd[lstart:lstart + budget]), max_length=usize))
    mb = fvh(fv)
    ml = struct.unpack_from("<Q", fv, mb + 0x20)[0]
    ents = list(iter_ffs(fv, mb, ml))
    print(f"base: {len(ents)} FFS, FvMain {ml:#x}, LZMA budget {budget:#x}")
    for name, guid in DRIVERS:
        assert all(e[1] != guid for e in ents), f"{name} already present"

    # 1. grow Apriori by one GUID
    apr = [e for e in ents if e[1] == APRIORI_GUID]
    assert len(apr) == 1, "Apriori FFS not found"
    ao, ag, at, asize = apr[0]
    abody = bytearray(fv[ao + 24:ao + asize])
    assert abody[3] == 0x19, "Apriori section is not RAW"
    assert len(abody) % 16 == 4, "unexpected Apriori layout"
    new_sec_size = len(abody) + 16
    struct.pack_into("<I", abody, 0, new_sec_size)
    abody += uuid.UUID(DRIVER_GUID).bytes_le
    new_apr = bytes(ffs_header(ag, at, 24 + len(abody))) + bytes(abody)
    assert len(new_apr) == asize + 16, "Apriori size field"
    new_apr += b"\xff" * ((-len(new_apr)) % 8)
    old_stride = (asize + 7) & ~7
    assert old_stride <= asize + 7
    fv[ao:ao + old_stride] = new_apr
    ml += len(new_apr) - old_stride
    struct.pack_into("<Q", fv, mb + 0x20, ml)  # final checksum fixed below
    print(f"Apriori {asize:#x} -> {24 + len(abody):#x}, {len(abody)//16} GUIDs")

    # 2. append the four drivers after the old last FFS
    ents = list(iter_ffs(fv, mb, ml))
    last = ents[-1]
    cut = (last[0] + last[3] + 7) & ~7
    assert cut <= ml, "overflow before append"
    added = bytearray()
    for name, guid in DRIVERS:
        pe = bytearray(open(os.path.join(a.outdir, name + ".efi"), "rb").read())
        peoff = struct.unpack_from("<I", pe, 0x3C)[0]
        assert struct.unpack_from("<H", pe, peoff + 4)[0] == 0xAA64, f"{name}: not AArch64"
        f = driver_ffs(guid, bytes(pe), name)
        added += f
        print(f"  {name:<28} PE {len(pe):#x} FFS {len(f):#x}")
    need = cut + len(added)
    if need > len(fv):
        fv.extend(b"\xff" * (need - len(fv)))
    fv[cut:need] = added
    mend = (need + 7) & ~7
    fv[mend:] = b"\xff" * (len(fv) - mend)
    fv = fv[:mend]
    fix_fv_header(fv, mb, mend)
    print(f"FvMain {ml:#x} -> {mend:#x}; {len(list(iter_ffs(fv, mb, mend)))} FFS")

    # 3. recompress; grow the GUIDED section/FFS if it no longer fits
    filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24, "lc": 3, "lp": 0,
                "pb": 2, "mode": lzma.MODE_NORMAL, "nice_len": 273,
                "mf": lzma.MF_BT4, "depth": 0}]
    comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE,
                                   filters=filters))
    struct.pack_into("<Q", comp, 5, len(fv))
    print(f"LZMA {len(comp):#x} / budget {budget:#x}")
    if len(comp) > budget:
        delta = (len(comp) - budget + 0x17) & ~7
        struct.pack_into("<I", fd, body_off,
                         (struct.unpack_from("<I", fd, body_off)[0] & ~0xFFFFFF)
                         | (fv_sec + delta))
        struct.pack_into("<I", fd, fv_ffs_off + 20,
                         (struct.unpack_from("<I", fd, fv_ffs_off + 20)[0] & ~0xFFFFFF)
                         | (fv_ffs_size + delta))
        h = bytearray(fd[fv_ffs_off:fv_ffs_off + 24])
        h[16] = 0
        h[16] = (-(sum(h[:24]) - h[23] - h[17])) & 255
        fd[fv_ffs_off:fv_ffs_off + 24] = h
        budget += delta
        print(f"grew GUIDED FFS by {delta:#x}, budget {budget:#x}")
    assert len(comp) <= budget, "LZMA overflow"
    fd[lstart:lstart + budget] = bytes(comp) + b"\xff" * (budget - len(comp))
    fix_fv_header(fd, cb, cl)

    # 4. gzip FD (with 0x90 BootShim) + original DTB trailer
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    body = bytes(payload[:0x90]) + bytes(fd)
    gz = (b"\x1f\x8b\x08\x00" + struct.pack("<I", 0x6B079ADA) + b"\x00\x03" +
          co.compress(body) + co.flush() +
          struct.pack("<II", zlib.crc32(body) & 0xFFFFFFFF, len(payload) & 0xFFFFFFFF))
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
    print("wrote", a.out, len(outbuf))
    print("sha256", hashlib.sha256(outbuf).hexdigest())


if __name__ == "__main__":
    main()
