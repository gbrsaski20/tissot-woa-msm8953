"""Build keyfix44: embed TWO correctly-named FREEFORM FFS files in keyfix41's FvMain.

Why keyfix43 failed
-------------------
SimpleInit's confd_init() (GPLDrivers/Library/SimpleInit/src/confd/uefi.c)
loads two DIFFERENT config names:

  PcdConfDefaultStaticPrefix = "\\simpleinit.static.uefi"  -> conf_include_file()
  PcdConfDefaultPrefix       = "\\simpleinit.uefi"         -> conf_load_file()

conf_load_file() is useless here because try_default() rejects volumes with
FSVOL_READONLY and the eMMC BlockIo is read-only ("conf: no logfs or esp found").
The static variant is included from EVERY volume, including the firmware volume
exposed by FvSimpleFileSystemDxe.

FvSimpleFileSystemDxe uses the FFS *UI section* as the file name.  keyfix43
only had a RAW section, so its config was exposed under a GUID and never
opened.  Here each FFS gets RAW + UI sections, exactly like upstream's
"FILE FREEFORM = 4b0364cf-... { SECTION RAW = ...; SECTION UI = ... }".

Files embedded:
  simpleinit.static.uefi.cfg -> static boot override to WinPE
  startup.nsh                -> shell fallback that launches bootmgfw.efi
"""
import hashlib
import os
import struct
import uuid
import zlib
import lzma

DL = r"C:\Users\Administrator\Downloads"
SRC = os.path.join(DL, "boot-tissot-debug-keyfix41-bootmenu.img")
OUT = os.environ.get("TISSOT_OUT",
                     os.path.join(DL, "boot-tissot-debug-keyfix44-bootfix.img"))
ROOT = r"C:\Users\Administrator\Desktop\tissot-uefi-backup"
STATIC_CFG = os.environ.get(
    "TISSOT_STATIC_CFG",
    os.path.join(ROOT, "04-woa", "simpleinit.static.uefi.cfg"))
STARTUP_NSH = os.environ.get(
    "TISSOT_STARTUP_NSH",
    os.path.join(ROOT, "04-woa", "startup.nsh"))

ENTRIES = [
    ("4b0364cf-1c5b-47aa-9073-d7b5039ce49b", STATIC_CFG,
     "simpleinit.static.uefi.cfg"),
    ("a1b2c3d4-1111-2222-3333-444455556666", STARTUP_NSH,
     "startup.nsh"),
]

LZ = 0xCE50
SEC = 0xCE38


def align4(b):
    return bytes(b) + b"\x00" * ((-len(b)) % 4)


def section(kind, payload):
    n = len(payload) + 4
    return bytes([n & 0xFF, (n >> 8) & 0xFF, (n >> 16) & 0xFF, kind]) + align4(payload)


def make_ffs(guid, data, ui_name):
    """FREEFORM FFS with RAW section + UI section, valid EDK2 checksums."""
    raw = section(0x01, data)                                   # EFI_SECTION_RAW
    ui = section(0x15, ui_name.encode("utf-16-le") + b"\x00\x00")  # EFI_SECTION_UI
    body = raw + ui
    size = 24 + len(body)
    ffs = bytearray(uuid.UUID(guid).bytes_le)
    ffs += bytes([0x00, 0xAA, 0x02, 0x00])                      # hdrchk, filechk=FIXED,
                                                                # type=FREEFORM, attr=0
    ffs += bytes([size & 0xFF, (size >> 8) & 0xFF, (size >> 16) & 0xFF, 0xF8])
    ffs += body
    # EDK2 VerifyHeaderChecksum: sum(header) - State - FileChecksum == 0 (mod 256)
    ffs[16] = 0
    ffs[16] = (-(sum(ffs[:24]) - ffs[23] - ffs[17])) & 0xFF
    ffs += b"\xff" * ((-len(ffs)) % 8)
    assert (sum(ffs[:24]) - ffs[23] - ffs[17]) % 256 == 0
    return bytes(ffs)


def ffs_list(fv, base=0):
    p = base + struct.unpack_from("<H", fv, base + 0x30)[0]
    end = base + struct.unpack_from("<Q", fv, base + 0x20)[0]
    out = []
    while p + 24 <= end:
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


built = []
for guid, path, name in ENTRIES:
    data = open(path, "rb").read().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    f = make_ffs(guid, data, name)
    built.append((name, guid, f))
    print("FFS %-28s size %#x type %#x state %#x hdrchk %#x" %
          (name, len(f), f[18], f[23], f[16]))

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
fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(
    bytes(fd[LZ:LZ + BUDGET])))
assert struct.unpack_from("<Q", fv, 0x28)[0] == len(fv) - 8
old = ffs_list(fv, 8)
print("base FFS count:", len(old), "FvMain:", hex(len(fv)), "budget:", hex(BUDGET))

pos = max((o + s + 7) & ~7 for o, g, s in old)
for name, guid, f in built:
    print("append", name, "at", hex(pos))
    if len(fv) < pos:
        fv.extend(b"\xff" * (pos - len(fv)))
    fv[pos:pos + len(f)] = f
    pos = (pos + len(f) + 7) & ~7
if len(fv) < pos:
    fv.extend(b"\xff" * (pos - len(fv)))

struct.pack_into("<Q", fv, 0x28, len(fv) - 8)
struct.pack_into("<H", fv, 0x3A, fv_checksum(fv[8:8 + 0x48]))
new = ffs_list(fv, 8)
print("FFS count now", len(new), "FvMain", hex(len(fv)))
for name, guid, f in built:
    assert any(g == guid for _, g, _ in new), "missing " + name

filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24,
            "lc": 3, "lp": 0, "pb": 2,
            "mode": lzma.MODE_NORMAL, "nice_len": 273,
            "mf": lzma.MF_BT4, "depth": 0}]
comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE, filters=filters))
struct.pack_into("<Q", comp, 5, len(fv))
print("LZMA", hex(len(comp)), "of", hex(BUDGET))
assert len(comp) <= BUDGET
fd[LZ:LZ + BUDGET] = bytes(comp) + b"\xff" * (BUDGET - len(comp))

co = zlib.compressobj(9, zlib.DEFLATED, -15)
body = bytes(payload[:0x90]) + bytes(fd)
gz = (b"\x1f\x8b\x08\x00" + struct.pack("<I", 0x6B079ADA) + b"\x00\x03"
      + co.compress(body) + co.flush()
      + struct.pack("<II", zlib.crc32(body) & 0xFFFFFFFF, len(payload) & 0xFFFFFFFF))
new_kern = gz + trailer
hdr = bytearray(raw[:page])
struct.pack_into("<I", hdr, 8, len(new_kern))
out = bytearray(hdr) + new_kern
while len(out) % page:
    out.append(0)
ram_off = page + ((ksize + page - 1) // page) * page
out += raw[ram_off:ram_off + rsize]
while len(out) % page:
    out.append(0)
open(OUT, "wb").write(out)
print("wrote", OUT, len(out))
print("sha256", hashlib.sha256(out).hexdigest())
