import struct, zlib, lzma, hashlib, os, sys

# Correct builder: recomputes BOTH FFS checksums.
# The existing TissotKeyDxe FFS has Attributes = 0x40 (FFS_ATTRIB_CHECKSUM),
# so byte 17 is the checksum of the whole file body. EDK2 DxeCore's
# IsValidFfsFile() rejects the file if it is wrong, which silently drops all
# later drivers (Reset/RTC/BDS) and produces the DxeCore+0x3798 crash.

MODE = sys.argv[1] if len(sys.argv) > 1 else "patch"
assert MODE in ("patch", "source", "reset", "reason", "reasonfix", "diag", "touch21", "touch22", "touch23", "touch24", "touch25", "touch26", "touch27", "touch28")

SRC = (r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix19-reason-fix.img"
       if MODE == "diag" else
       r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix16-pon.img"
       if MODE in ("reset", "reason", "reasonfix") else
       r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix2-24bpp.img")
OUT = (r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix20-diag.img"
       if MODE == "diag" else
       r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix14-minfix.img"
       if MODE == "patch" else
       r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix19-reason-fix.img"
       if MODE == "reasonfix" else
       r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix18-reason.img"
       if MODE == "reason" else
       r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix17-reset.img"
       if MODE == "reset" else
       r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix16-pon.img")

# keyfix21: touch fix only. Base = keyfix19 (known-good boot + reboot system).
if MODE == "touch21":
    SRC = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix19-reason-fix.img"
    OUT = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix21-touch.img"

# keyfix22: auto-probe 0x38/0x40 + 2-block on-screen I2C/touch diagnostics.
if MODE == "touch22":
    SRC = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix19-reason-fix.img"
    OUT = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix22-touchdiag.img"

# keyfix23: full I2C bus scan grid (0x08..0x77) + slower bit-bang (20us).
if MODE == "touch23":
    SRC = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix19-reason-fix.img"
    OUT = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix23-i2cscan.img"

# keyfix24: same I2C scan grid, drawn only during first ~1s (no LVGL spam).
if MODE == "touch24":
    SRC = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix19-reason-fix.img"
    OUT = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix24-scan1s.img"

# keyfix25: fix FT5435 reset polarity (DTB flags 0 = ACTIVE_HIGH) and probe
# both polarities; de-assert reset before scanning I2C.
if MODE == "touch25":
    SRC = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix19-reason-fix.img"
    OUT = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix25-resetpol.img"

# keyfix26: FT5435 chip-ID read + force normal working mode; status boxes.
if MODE == "touch26":
    SRC = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix19-reason-fix.img"
    OUT = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix26-touchinit.img"

# keyfix27: trust TD_STATUS (>0 = pressed); firmware event bits are different.
if MODE == "touch27":
    SRC = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix19-reason-fix.img"
    OUT = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix27-tdstatus.img"

# keyfix28: tap -> Enter fallback; box2 shows LVGL-published ActiveButtons.
if MODE == "touch28":
    SRC = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix19-reason-fix.img"
    OUT = r"C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix28-tapenter.img"

EFI = (r"C:\Users\Administrator\WorkBuddy AI\2026-11-25-21-51-48\tissot-uefi\work\edk2-msm"
       r"\workspace\Build\tissot\RELEASE_CLANG38\AARCH64\Platform\Xiaomi\msm8953"
       r"\TissotKeyDxe\TissotKeyDxe\OUTPUT\TissotKeyDxe.efi")
RESET_EFI = (r"C:\Users\Administrator\WorkBuddy AI\2026-11-25-21-51-48\tissot-uefi\work\edk2-msm"
             r"\workspace\Build\tissot\RELEASE_CLANG38\AARCH64\MdeModulePkg\Universal"
             r"\ResetSystemRuntimeDxe\ResetSystemRuntimeDxe\OUTPUT\ResetSystemRuntimeDxe.efi")

SLOT = 0xC46288
SLOT_SIZE = 28752
KEY_GUID = bytes.fromhex("412d6b8f7e0c354a9d185f2a6b1c0e77")
RESET_SLOT = 0x108580
RESET_SLOT_SIZE = 0x40068
RESET_GUID = bytes.fromhex("c7e4284b36ff104e93cfa82159e777c5")
ERASE_STATE = 0xF8
KERNELFDT_P = 0x1B6D794 + 0x12E8
NO_DTB_GUARD = bytes.fromhex("f4031faa")


def fix_ffs_checksums(ffs):
    """ffs: bytearray of complete FFS file, state already 0xF8.

    FFS_ATTRIB_CHECKSUM (0x40) decides what byte 17 means:
      - set   -> checksum of the file body
      - clear -> FFS_FIXED_CHECKSUM (0xAA), NOT a data checksum
    ResetSystemRuntimeDxe has attributes 0x00, so writing a data checksum
    there makes DxeCore reject the file and produces the "Reset Arch
    Protocol not present" crash.
    """
    body = ffs[24:]
    if ffs[19] & 0x40:
        ffs[17] = (0x100 - (sum(body) & 0xFF)) & 0xFF
    else:
        ffs[17] = 0xAA
    t = bytearray(ffs[:24])
    t[16] = 0
    t[17] = 0
    t[23] = 0
    ffs[16] = (0x100 - (sum(t) & 0xFF)) & 0xFF
    # EDK2 VerifyHeaderChecksum: sum(all) - state - filechecksum == 0
    assert (sum(ffs[:24]) - ffs[23] - ffs[17]) & 0xFF == 0
    if ffs[19] & 0x40:
        assert (0x100 - (sum(body) & 0xFF)) & 0xFF == ffs[17]
    else:
        assert ffs[17] == 0xAA
    return ffs


def make_ffs_pad(total_size):
    pad = bytearray(b"\xff" * total_size)
    pad[0:16] = b"\x00" * 16
    pad[17] = 0xAA
    pad[18] = 0xF0
    pad[19] = 0x00
    pad[20:23] = total_size.to_bytes(3, "little")
    pad[23] = ERASE_STATE
    t = bytearray(pad[:24])
    t[16] = 0
    t[17] = 0
    t[23] = 0
    pad[16] = (0x100 - (sum(t) & 0xFF)) & 0xFF
    assert (sum(pad[:24]) - pad[23] - pad[17]) & 0xFF == 0
    return bytes(pad)


raw = open(SRC, "rb").read()
magic, ksize, kaddr, rsize, raddr, ssize, saddr, tags, page, hver = \
    struct.unpack_from("<8sIIIIIIIII", raw, 0)
d = zlib.decompressobj(31)
fd = bytearray(d.decompress(raw[page:page + ksize]) + d.flush())
trailer = d.unused_data
LZ = 0xCEE0
SEC = fd[0xCEC8] | (fd[0xCEC9] << 8) | (fd[0xCECA] << 16)
BUDGET = SEC - 0x18
fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(
    bytes(fd[LZ:LZ + BUDGET])))
assert len(fv) == 28780488
assert fv[SLOT:SLOT + 16] == KEY_GUID
assert fv[KERNELFDT_P:KERNELFDT_P + 4] == NO_DTB_GUARD

if MODE in ("reset", "reason", "reasonfix", "diag"):
    old = bytearray(fv[RESET_SLOT:RESET_SLOT + 0x40064])
    assert old[0:16] == RESET_GUID
    assert old[23] == ERASE_STATE
    # Preserve the original VERSION section and its 2-byte alignment padding.
    version = bytes(old[24:24 + 0x18])
    assert version[0:4] == bytes([0x16, 0, 0, 0x13])

    efi = open(RESET_EFI, "rb").read()
    assert len(efi) == 0x40000, hex(len(efi))
    ui_text = "ResetSystemRuntimeDxe".encode("utf-16-le") + b"\x00\x00"
    ui = bytes([len(ui_text) + 4, 0, 0, 0x15]) + ui_text
    assert len(ui) == 0x30, hex(len(ui))
    pe_size = 4 + len(efi)
    pe = bytes([pe_size & 0xFF, (pe_size >> 8) & 0xFF, (pe_size >> 16) & 0xFF, 0x10]) + efi
    body = version + pe + ui
    total = 24 + len(body)
    assert total == 0x40064, hex(total)

    ffs = bytearray(16) + bytearray(8)
    ffs[0:16] = RESET_GUID
    ffs[18] = 0x07          # EFI_FV_FILETYPE_DXE_RUNTIME_DRIVER
    ffs[19] = 0x00          # no FFS_ATTRIB_CHECKSUM on this file
    ffs[20:23] = total.to_bytes(3, "little")
    ffs[23] = 0x07
    ffs += body
    ffs = fix_ffs_checksums(ffs)
    ffs[23] = ERASE_STATE
    ffs = fix_ffs_checksums(ffs)
    assert len(ffs) == 0x40064
    used = (len(ffs) + 7) // 8 * 8
    assert used == RESET_SLOT_SIZE
    slot = bytes(ffs) + b"\xff" * (used - len(ffs))
    fv[RESET_SLOT:RESET_SLOT + RESET_SLOT_SIZE] = slot
    print("reset FFS: hdr=%#x file=%#x" % (ffs[16], ffs[17]))
elif MODE == "patch":
    ffs = bytearray(fv[SLOT:SLOT + 0x403A])
    assert ffs[23] == ERASE_STATE
    BASE = 24 + 4
    for off, old, new in [
        (BASE + 0x1174, "29008052", "69008052"),
        (BASE + 0x20DC, "a901a052", "09108052"),
    ]:
        assert ffs[off:off + 4] == bytes.fromhex(old), (hex(off), ffs[off:off + 4].hex())
        ffs[off:off + 4] = bytes.fromhex(new)
    ffs = fix_ffs_checksums(ffs)
    print("patched + checksums: hdr=%#x file=%#x" % (ffs[16], ffs[17]))
else:
    efi = open(EFI, "rb").read()
    assert len(efi) in (0x4000, 0x5000), hex(len(efi))
    ui_text = "TissotKeyDxe".encode("utf-16-le") + b"\x00\x00"
    ui = bytes([len(ui_text) + 4, 0, 0, 0x15]) + ui_text
    pe_size = 4 + len(efi)
    pe = bytes([pe_size & 0xFF, (pe_size >> 8) & 0xFF, (pe_size >> 16) & 0xFF, 0x10]) + efi
    body = pe + ui
    total = 24 + len(body)
    ffs = bytearray(16) + bytearray(8)
    ffs[0:16] = KEY_GUID
    ffs[18] = 0x07
    ffs[19] = 0x40
    ffs[20:23] = total.to_bytes(3, "little")
    ffs[23] = 0x07
    ffs += body
    ffs = fix_ffs_checksums(ffs)
    ffs[23] = ERASE_STATE
    ffs = fix_ffs_checksums(ffs)
    print("source FFS", len(ffs), "hdr=%#x file=%#x" % (ffs[16], ffs[17]))
    assert len(ffs) == 24 + 4 + len(efi) + 30, hex(len(ffs))

if MODE not in ("reset", "reason", "reasonfix", "diag"):
    used = (len(ffs) + 7) // 8 * 8
    pad_size = SLOT_SIZE - used
    assert pad_size >= 24 and pad_size % 8 == 0
    slot = bytes(ffs) + b"\xff" * (used - len(ffs)) + make_ffs_pad(pad_size)
    assert len(slot) == SLOT_SIZE
    fv[SLOT:SLOT + SLOT_SIZE] = slot

filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24,
            "lc": 3, "lp": 0, "pb": 2,
            "mode": lzma.MODE_NORMAL, "nice_len": 273,
            "mf": lzma.MF_BT4, "depth": 0}]
comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE, filters=filters))
struct.pack_into("<Q", comp, 5, len(fv))
assert len(comp) <= BUDGET
fd[LZ:LZ + BUDGET] = bytes(comp) + b"\xff" * (BUDGET - len(comp))

co = zlib.compressobj(9, zlib.DEFLATED, -15)
gz = (b"\x1f\x8b\x08\x00" + struct.pack("<I", 0x6B079ADA) + b"\x00\x03"
      + co.compress(bytes(fd)) + co.flush()
      + struct.pack("<II", zlib.crc32(bytes(fd)) & 0xffffffff, len(fd) & 0xffffffff))
new_kern = gz + trailer
ram_off = page + ((ksize + page - 1) // page) * page
ramdisk = raw[ram_off:ram_off + rsize]
hdr = bytearray(raw[:page])
struct.pack_into("<I", hdr, 8, len(new_kern))
out = bytearray(hdr) + new_kern
while len(out) % page:
    out += b"\x00"
out += ramdisk
while len(out) % page:
    out += b"\x00"
open(OUT, "wb").write(bytes(out))
print("wrote", OUT, len(out))
print("sha256", hashlib.sha256(bytes(out)).hexdigest())
