"""Inject our standard eMMC chain into Claude's keyfix37 image.

keyfix37 already grew the GUIDED LZMA section to 0x56be38, which is large
enough for the 5 EDK2 drivers (compressed ~0x569c39), so the section/FFS
size fields and the outer FV header do NOT need to be touched. That was the
cause of the DecompressFv "Not Found" assert on the keyfix30 attempt.

Only Claude's custom EmmcDxe (7e3a9b14...) is physically removed; its FFS
size is 0x706c with 4 bytes of padding, so the removal must include the
padding to keep every following FFS 8-byte aligned.
"""
import struct, zlib, lzma, hashlib, os

DL = r"C:\Users\Administrator\Downloads"
BUILD = (r"C:\Users\Administrator\WorkBuddy AI\2026-11-25-21-51-48\tissot-uefi"
         r"\work\edk2-msm\workspace\Build\tissot\DEBUG_CLANG38\FV")
SRC = os.path.join(DL, "boot-tissot-debug-keyfix37-emmcclk.img")
OUT = os.path.join(DL, "boot-tissot-debug-keyfix41-bootmenu.img")

LZ = 0xCE50
SEC = 0xCE38

GUIDS = {
    "TissotSdccDxe": "9f2c1b6d-4a85-4e31-9d77-0c1f2a3b4e55",
    "NonDiscoverablePciDeviceDxe": "71fd84cd-353b-464d-b7a4-6ea7b96995cb",
    "SdMmcPciHcDxe": "8e325979-3fe1-4927-aae2-8f5c4bd2af0d",
    "EmmcDxe": "2145f72f-e6f1-4440-a828-59dc9aab5f89",
    # TissotEmmcDiagDxe deliberately omitted: its CpuDeadLoop() freezes the
    # SimpleInit boot menu, so no boot option can be selected for Windows.
}
OLD_GUID = "7e3a9b14-2d65-4c8f-a1b0-5f6d8c2e4a37"
# keyfix37's USB stack makes the recompressed FV just 0x495e too big for the
# GUIDED section. Drop it (touch input is already in the keyfix28 base) so the
# section size can stay byte-identical to Claude's image.
USB_GUIDS = {
    "5c9e2a71-3b48-4d06-9f1e-a7d2b8036c54",  # UsbHostDxe
    "b7f50e91-a759-412c-ade4-dcd03e7f7c28",  # XhciDxe
    "2d2e62cf-9ecf-43b7-8219-94e7fc713dfe",  # UsbKbDxe
}


def ffs_list(fv, base=0):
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


# --- decode base image ------------------------------------------------------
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

# --- take FFS from our build ------------------------------------------------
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

# --- remove Claude's driver INCLUDING its alignment padding -----------------
for i, (off, g, sz) in enumerate(old):
    if g == OLD_GUID:
        nxt = old[i + 1][0] if i + 1 < len(old) else (off + sz + 7) & ~7
        assert (nxt - off) % 8 == 0, (hex(off), hex(nxt))
        del fv[off:nxt]
        print("  removed", OLD_GUID, hex(nxt - off), "(incl. padding)")
        old = ffs_list(fv, 8)
        break
else:
    raise AssertionError("Claude eMMC FFS not found")

# Drop the USB stack as well, including each file's alignment padding.
for i in range(len(old) - 1, -1, -1):
    off, g, sz = old[i]
    if g in USB_GUIDS:
        nxt = old[i + 1][0] if i + 1 < len(old) else (off + sz + 7) & ~7
        assert (nxt - off) % 8 == 0, (hex(off), hex(nxt))
        del fv[off:nxt]
        print("  removed USB", g, hex(nxt - off))
old = ffs_list(fv, 8)

insert = max((o + s + 7) & ~7 for o, g, s in old)
print("append at", hex(insert))
pos = insert
for name, f in new_ffs:
    if len(fv) < pos:
        fv.extend(b"\xff" * (pos - len(fv)))
    fv[pos:pos + len(f)] = f
    pos = (pos + len(f) + 7) & ~7

# The final 8-byte alignment may put pos slightly past the buffer; pad it so
# FvLength never points beyond the allocated decompressed image.
if len(fv) < pos:
    fv.extend(b"\xff" * (pos - len(fv)))
# The decompressed payload has an 8-byte GUIDED section header in front of
# the real FV header, so FvLength = buffer length - 8 (writing `pos` here
# made it 8 bytes too large and broke DecompressFv on the earlier attempt).
new_len = len(fv) - 8
struct.pack_into("<Q", fv, 0x28, new_len)
struct.pack_into("<H", fv, 0x3A, fv_checksum(fv[8:8 + 0x48]))
print("FvMain", hex(len(fv)), "->", hex(new_len))

# --- LZMA repack, same section budget --------------------------------------
filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24,
            "lc": 3, "lp": 0, "pb": 2,
            "mode": lzma.MODE_NORMAL, "nice_len": 273,
            "mf": lzma.MF_BT4, "depth": 0}]
comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE,
                               filters=filters))
struct.pack_into("<Q", comp, 5, len(fv))
print("LZMA", hex(len(comp)), "of", hex(BUDGET))
assert len(comp) <= BUDGET, (hex(len(comp)), hex(BUDGET))
fd[LZ:LZ + BUDGET] = bytes(comp) + b"\xff" * (BUDGET - len(comp))

# --- boot image -------------------------------------------------------------
co = zlib.compressobj(9, zlib.DEFLATED, -15)
gz = (b"\x1f\x8b\x08\x00" + struct.pack("<I", 0x6B079ADA) + b"\x00\x03"
      + co.compress(bytes(payload[:0x90]) + bytes(fd)) + co.flush()
      + struct.pack("<II",
                    zlib.crc32(bytes(payload[:0x90]) + bytes(fd)) & 0xFFFFFFFF,
                    len(payload) & 0xFFFFFFFF))
new_kern = gz + trailer
hdr = bytearray(raw[:page])
struct.pack_into("<I", hdr, 8, len(new_kern))
out = bytearray(hdr) + new_kern
while len(out) % page:
    out += b"\x00"
ram_off = page + ((ksize + page - 1) // page) * page
out += raw[ram_off:ram_off + rsize]
while len(out) % page:
    out += b"\x00"
open(OUT, "wb").write(bytes(out))
print("wrote", OUT, len(out))
print("sha256", hashlib.sha256(bytes(out)).hexdigest())
