#!/usr/bin/env python3
"""Patch the Tissot DSDT so Windows binds the MSM8953 SDHCI/eMMC controller.

The base keyfix54 image already has a minimal DSDT with an SDC1 device:

  _HID = "PNP0D40"          <- generic, excluded by Windows sdbus.inf
  _CRS = MMIO 0x07824900/0x500 + GICC IRQ 155
  child EMMC with _STA = 0x0F

Windows 11 ARM64 sdbus.inf maps ACPI\\QCOM24BF to the Qualcomm-specific
SDHostQualcomm8994Std quirk section.  sdm660's WOA DSDT uses exactly that HID
for the same generation of SDHCI controller.  Changing the HID string from
PNP0D40 (7 chars) to QCOM24BF (8 chars) adds one byte.  The containing FFS
section is already padded to a 4-byte boundary, so the grown section occupies
the same stride and no FFS/FV resize is required.

Output is a complete new Android boot.img with the original gzip FD and DTB
trailer preserved byte-for-byte apart from the recompressed FD.
"""
import argparse, hashlib, lzma, struct, uuid, zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
ACPI_GUID = "7e374e25-8e01-4fee-87f2-390c23c606cd"

OLD_HID = bytes.fromhex("085f4849440d504e503044343000")
NEW_HID = bytes.fromhex("085f4849440d51434f4d3234424600")
OLD_DEV = bytes.fromhex("5b824e0753444331")
NEW_DEV = bytes.fromhex("5b824f0753444331")
OLD_SCOPE = bytes.fromhex("104c165f53425f")
NEW_SCOPE = bytes.fromhex("104d165f53425f")


def align4(b):
    return bytes(b) + b"\x00" * ((-len(b)) % 4)


def section(kind, payload):
    n = len(payload) + 4
    assert n < (1 << 24)
    return bytes([n & 255, (n >> 8) & 255, (n >> 16) & 255, kind]) + align4(payload)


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


def patch_dsdt(dsdt):
    old_len = len(dsdt)
    d = bytearray(dsdt)
    assert bytes(d[:4]) == b"DSDT", "not a DSDT"
    assert struct.unpack_from("<I", d, 4)[0] == old_len, "bad DSDT length"
    assert (sum(d) & 255) == 0, "bad DSDT checksum"

    assert d.count(OLD_HID) == 1, "expected exactly one PNP0D40 _HID"
    i = d.find(OLD_HID)
    d[i:i + len(OLD_HID)] = NEW_HID
    assert d.count(OLD_DEV) == 1, "SDC1 device op not found"
    d = d.replace(OLD_DEV, NEW_DEV)
    assert d.count(OLD_SCOPE) == 1, "_SB_ scope op not found"
    d = d.replace(OLD_SCOPE, NEW_SCOPE)

    assert b"QCOM24BF" in bytes(d), "HID patch failed"
    struct.pack_into("<I", d, 4, len(d))
    d[9] = 0
    d[9] = (-sum(d)) & 255
    assert (sum(d) & 255) == 0, "patched DSDT checksum"
    assert len(d) == old_len + 1, "unexpected DSDT growth"
    return bytes(d)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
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

    acpi = [e for e in iter_ffs(fv, mb, ml) if e[1] == ACPI_GUID]
    assert len(acpi) == 1, "ACPI table FFS not found or duplicated"
    ao, ag, at, asize = acpi[0]
    q = ao + 24
    end = ao + asize
    dsdt_sec = None
    while q + 4 <= end:
        sz = struct.unpack_from("<I", fv, q)[0] & 0xFFFFFF
        typ = fv[q + 3]
        if sz < 4 or q + sz > end:
            break
        pl = bytes(fv[q + 4:q + sz])
        if typ == 0x19 and pl[:4] == b"DSDT":
            dsdt_sec = (q, sz, pl)
            break
        q = (q + sz + 3) & ~3
    assert dsdt_sec, "DSDT section not found"
    soff, ssz, old_dsdt = dsdt_sec
    new_dsdt = patch_dsdt(old_dsdt)
    new_sec = section(0x19, new_dsdt)
    assert len(new_sec) == ((ssz + 3) & ~3), "DSDT section stride changed"
    fv[soff:soff + len(new_sec)] = new_sec
    fix_fv_header(fv, mb, ml)
    print(f"DSDT {len(old_dsdt)} -> {len(new_dsdt)} bytes; "
          f"section stride {len(new_sec):#x} unchanged")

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
