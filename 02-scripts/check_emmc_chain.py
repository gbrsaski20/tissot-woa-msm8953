#!/usr/bin/env python3
"""Verify the eMMC bring-up driver chain is present in a tissot boot image.

Usage: python check_emmc_chain.py <boot.img>

Layout of a tissot UEFI boot.img (header v0, page 0x800):
  0x0000  boot_img_hdr (1 page)
  0x0800  gzip(payload)  payload = 0x90-byte prefix + 0x2000000 FD
  ....    DTB trailer (269968 bytes) as the gzip unused_data

FD -> FVMAIN_COMPACT -> FILE FV_IMAGE -> GUIDed LZMA -> real FvMain.
"""
import lzma
import struct
import sys
import uuid
import zlib

LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"

CHAIN = {
    "TissotSdccDxe":               "9f2c1b6d-4a85-4e31-9d77-0c1f2a3b4e55",
    "NonDiscoverablePciDeviceDxe": "71fd84cd-353b-464d-b7a4-6ea7b96995cb",
    "SdMmcPciHcDxe":               "8e325979-3fe1-4927-aae2-8f5c4bd2af0d",
    "EmmcDxe":                     "2145f72f-e6f1-4440-a828-59dc9aab5f89",
    "TissotKeyDxe":                "8f6b2d41-0c7e-4a35-9d18-5f2a6b1c0e77",
    "DiskIoDxe":                   "6b38f7b4-ad98-40e9-9093-aca2b5a253c4",
    "PartitionDxe":                "1fa1f39e-feff-4aae-bd7b-38a070a3b609",
    "FatDxe":                      "961578fe-b6b7-44c3-af35-6bc705cd2b1f",
}


def find_fv(data, start=0):
    """Return (fv_base, fv_length) of the first _FVH header at/after start."""
    pos = data.find(b"_FVH", start)
    if pos < 0:
        return None, None
    base = pos - 0x28
    if base < 0:
        return None, None
    return base, struct.unpack_from("<Q", data, base + 0x20)[0]


def iter_ffs(data, base, length):
    hdr = struct.unpack_from("<H", data, base + 0x30)[0]
    p = base + hdr
    end = base + length
    while p + 24 <= end and p + 24 <= len(data):
        name = data[p:p + 16]
        ftype = data[p + 18]
        size = struct.unpack_from("<I", data, p + 20)[0] & 0xFFFFFF
        if size < 24 or p + size > end or p + size > len(data):
            return
        if not (name == b"\xff" * 16 and ftype == 0xFF):
            yield p, name, ftype, size
        p = (p + size + 7) & ~7


def dump(data, base, length, title):
    entries = list(iter_ffs(data, base, length))
    print(f"== {title}: base=0x{base:x} FvLength=0x{length:x} "
          f"FFS={len(entries)} ==")
    for off, name, ftype, size in entries:
        print(f"  0x{off:07x} {str(uuid.UUID(bytes_le=bytes(name)))} "
              f"type=0x{ftype:02x} size=0x{size:x}")
    return entries


def main(path):
    raw = open(path, "rb").read()
    assert raw[:8] == b"ANDROID!", "not a boot.img"
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    zs = zlib.decompressobj(31)
    payload = zs.decompress(raw[page:page + ksize]) + zs.flush()
    print(f"page=0x{page:x} ksize=0x{ksize:x} payload=0x{len(payload):x} "
          f"trailer=0x{len(zs.unused_data):x}")
    fd = payload[0x90:0x90 + 0x2000000]
    print(f"FD 0x{len(fd):x} bytes, _FVH at 0x{fd.find(b'_FVH'):x}")

    base, length = find_fv(fd)
    entries = dump(fd, base, length, "FVMAIN_COMPACT")

    lz = None
    for off, name, ftype, size in entries:
        if str(uuid.UUID(bytes_le=bytes(name))).lower() == FV_IMAGE_GUID:
            body = off + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            g = str(uuid.UUID(bytes_le=fd[body + 4:body + 20])).lower()
            if g == LZMA_GUID:
                lz = (body + 24, sec - 0x18)
            break
    if lz is None:
        print("LZMA payload not found")
        return 1

    start, budget = lz
    usize = struct.unpack_from("<Q", fd, start + 5)[0]
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
    fvmain = dec.decompress(fd[start:start + budget], max_length=usize)
    print(f"\nFvMain decompressed 0x{len(fvmain):x} (declared 0x{usize:x})")

    mbase, mlen = find_fv(fvmain)
    mentries = dump(fvmain, mbase, mlen, "FvMain")
    present = {str(uuid.UUID(bytes_le=bytes(n))).lower() for _, n, _, _ in mentries}

    print("\n== eMMC / storage chain ==")
    missing = 0
    for label, g in CHAIN.items():
        hit = g.lower() in present
        missing += 0 if hit else 1
        print(f"  {'OK     ' if hit else 'MISSING'} {label}")
    print(f"\nmissing={missing}")
    return 0 if missing == 0 else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
