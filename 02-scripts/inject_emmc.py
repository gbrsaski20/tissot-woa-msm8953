"""Inject the standard EDK2 eMMC chain into Claude's known-good keyfix30 image.

Claude's method (verified by binary diff of keyfix28/29/30):
  base = known-good boot image
  fv   = LZMA decompress of the GUIDED section in FVMAIN_COMPACT
  append FFS files at the end of FvMain
  update FvLength + FV header checksum
  LZMA compress back into the SAME section budget, pad with 0xff
  gzip the FD, append the original DTB trailer, patch kernel_size

The five drivers come from our own build's FVMAIN.Fv (valid depex + FFS
checksums), so no hand-made FFS is needed.
"""
import struct, zlib, lzma, hashlib, os, sys

DL = r"C:\Users\Administrator\Downloads"
BUILD = (r"C:\Users\Administrator\WorkBuddy AI\2026-11-25-21-51-48\tissot-uefi"
         r"\work\edk2-msm\workspace\Build\tissot\DEBUG_CLANG38\FV")
SRC = os.path.join(DL, "boot-tissot-debug-keyfix30-acpi.img")
OUT = os.path.join(DL, "boot-tissot-debug-keyfix31-emmc-inject.img")

LZ = 0xCE50
SEC = 0xCE38
BUDGET = 0x568C1C

GUIDS = {
    "TissotSdccDxe": "9f2c1b6d-4a85-4e31-9d77-0c1f2a3b4e55",
    "NonDiscoverablePciDeviceDxe": "71fd84cd-353b-464d-b7a4-6ea7b96995cb",
    "SdMmcPciHcDxe": "8e325979-3fe1-4927-aae2-8f5c4bd2af0d",
    "EmmcDxe": "2145f72f-e6f1-4440-a828-59dc9aab5f89",
    "TissotEmmcDiagDxe": "b7c3e1a4-2f58-4d19-8c6e-5a9b0d7f3e21",
}
# Claude's custom polled eMMC driver from keyfix29: remove it, otherwise it
# still burns 3 x CMD0 full re-init before BDS and fights our new chain.
OLD_GUID = "7e3a9b14-2d65-4c8f-a1b0-5f6d8c2e4a37"


def guid_bytes(g):
    import uuid
    return uuid.UUID(g).bytes_le


def ffs_list(fv, base=0):
    """base = FV header start (8 for decompressed GUIDED payload, 0 for .Fv)."""
    p = base + struct.unpack_from("<H", fv, base + 0x30)[0]
    end = base + struct.unpack_from("<Q", fv, base + 0x20)[0]
    out = []
    while p + 24 <= end:
        import uuid
        name = bytes(fv[p:p + 16])
        sz = struct.unpack_from("<I", fv, p + 20)[0] & 0xFFFFFF
        if sz < 24 or p + sz > end:
            break
        out.append((p, str(uuid.UUID(bytes_le=name)), sz))
        p = (p + sz + 7) & ~7
    return out


def fv_checksum(hdr):
    t = bytearray(hdr)
    struct.pack_into("<H", t, 0x32, 0)
    s = sum(struct.unpack_from("<36H", t, 0))
    return (0x10000 - (s & 0xFFFF)) & 0xFFFF


# --- source image -----------------------------------------------------------
raw = open(SRC, "rb").read()
page = struct.unpack_from("<I", raw, 36)[0]
ksize = struct.unpack_from("<I", raw, 8)[0]
rsize = struct.unpack_from("<I", raw, 16)[0]
zs = zlib.decompressobj(31)
payload = zs.decompress(raw[page:page + ksize]) + zs.flush()
trailer = zs.unused_data
assert len(payload) == 0x2000090 and len(trailer) == 269968
fd = bytearray(payload[0x90:0x90 + 0x2000000])

sec = struct.unpack_from("<I", fd, SEC)[0] & 0xFFFFFF
BUDGET = sec - 0x18
print("section budget", hex(BUDGET))
fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(
    bytes(fd[LZ:LZ + BUDGET])))
assert struct.unpack_from("<Q", fv, 0x28)[0] == len(fv) - 8

old = ffs_list(fv, 8)
print("base FFS count:", len(old), "FvMain:", hex(len(fv)))

# --- collect FFS from our build --------------------------------------------
built = open(os.path.join(BUILD, "FVMAIN.Fv"), "rb").read()
by_guid = {}
for off, g, sz in ffs_list(built):
    by_guid[g] = bytes(built[off:off + sz])

new_ffs = []
for name, g in GUIDS.items():
    assert g in by_guid, name
    f = bytearray(by_guid[g])
    assert f[23] == 0xF8 and f[19] == 0x00 and f[17] == 0xAA, name
    new_ffs.append((name, f))
    print("  take", name, hex(len(f)))

# --- remove Claude's custom driver, append ours ----------------------------
for off, g, sz in old:
    if g == OLD_GUID:
        # Remove physically: an all-0xff FFS header is interpreted by DxeCore
        # as the end of the FV file list, so anything appended after it is
        # invisible. Shift the following files down instead (size is 8-aligned).
        assert sz % 8 == 0
        del fv[off:off + sz]
        print("  removed", OLD_GUID, hex(sz))
        old = ffs_list(fv, 8)
        break
else:
    raise AssertionError("Claude eMMC FFS not found")

# append after the last real file; keep 8-byte alignment
insert = max((o + s + 7) & ~7 for o, g, s in old if g != OLD_GUID)
print("append at", hex(insert))
pos = insert
for name, f in new_ffs:
    # Python slice assignment appends at the END when pos > len(buffer),
    # silently ignoring the 8-byte alignment gap. Pad explicitly first.
    if len(fv) < pos:
        fv.extend(b"\xff" * (pos - len(fv)))
    fv[pos:pos + len(f)] = f
    pos = (pos + len(f) + 7) & ~7

# Grow FvLength to cover the appended files, then fix checksum.
# Claude's images use FvLength = last file end rounded to 0x10 plus a small
# tail; matching the end of our last file is enough for DxeCore.
new_len = len(fv) - 8  # 8-byte GUIDED header precedes the FV header
struct.pack_into("<Q", fv, 0x28, new_len)
struct.pack_into("<H", fv, 0x3A, fv_checksum(fv[8:8 + 0x48]))
print("FvMain", hex(len(fv)), "->", hex(new_len))

# --- LZMA repack into the same section budget ------------------------------
filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24,
            "lc": 3, "lp": 0, "pb": 2,
            "mode": lzma.MODE_NORMAL, "nice_len": 273,
            "mf": lzma.MF_BT4, "depth": 0}]
comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE,
                               filters=filters))
struct.pack_into("<Q", comp, 5, len(fv))
print("LZMA", hex(len(comp)), "of", hex(BUDGET))
if len(comp) > BUDGET:
    # Grow the GUIDED section and its parent FFS file. There is ~27 MB of FF
    # free space after it inside FVMAIN_COMPACT, so this is safe. EDK2 does
    # the same when FvMain grows.
    new_budget = (len(comp) + 0x1000) & ~0xFFF
    new_sec = new_budget + 0x18
    new_ffs = new_sec + 0x18
    struct.pack_into("<I", fd, SEC, new_sec)
    struct.pack_into("<I", fd, 0xCE20 + 20, new_ffs)
    # FFS header checksum: bytes 16/17/23 zeroed during calculation.
    ffs_hdr = bytearray(fd[0xCE20:0xCE20 + 24])
    assert ffs_hdr[19] & 0x40 == 0, hex(ffs_hdr[19])
    ffs_hdr[17] = 0xAA
    t = bytearray(ffs_hdr)
    t[16] = t[17] = t[23] = 0
    ffs_hdr[16] = (0x100 - (sum(t) & 0xFF)) & 0xFF
    fd[0xCE20:0xCE20 + 24] = ffs_hdr
    # FVMAIN_COMPACT header checksum
    h = bytearray(fd[:0x48])
    t = bytearray(h)
    struct.pack_into("<H", t, 0x32, 0)
    struct.pack_into("<H", h, 0x32, (0x10000 - (sum(struct.unpack_from("<36H", t, 0)) & 0xFFFF)) & 0xFFFF)
    fd[:0x48] = h
    print("grew section", hex(BUDGET), "->", hex(new_budget))
    BUDGET = new_budget
assert len(comp) <= BUDGET, (hex(len(comp)), hex(BUDGET))
fd[LZ:LZ + BUDGET] = bytes(comp) + b"\xff" * (BUDGET - len(comp))

# --- boot image ------------------------------------------------------------
co = zlib.compressobj(9, zlib.DEFLATED, -15)
gz = (b"\x1f\x8b\x08\x00" + struct.pack("<I", 0x6B079ADA) + b"\x00\x03"
      + co.compress(bytes(payload[:0x90]) + bytes(fd)) + co.flush()
      + struct.pack("<II",
                    zlib.crc32(bytes(payload[:0x90]) + bytes(fd)) & 0xFFFFFFFF,
                    (len(payload)) & 0xFFFFFFFF))
new_kern = gz + trailer
hdr = bytearray(raw[:page])
struct.pack_into("<I", hdr, 8, len(new_kern))
out = bytearray(hdr) + new_kern
while len(out) % page:
    out += b"\x00"
ram_off = page + ((ksize + page - 1) // page) * page
out += raw[ram_off:ram_off + rsize]   # original ramdisk (1 byte in keyfix images)
while len(out) % page:
    out += b"\x00"
open(OUT, "wb").write(bytes(out))
print("wrote", OUT, len(out))
print("sha256", hashlib.sha256(bytes(out)).hexdigest())
