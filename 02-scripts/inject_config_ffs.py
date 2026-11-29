"""Inject simpleinit.uefi.cfg as a new FFS inside keyfix41's FvMain.

The ESP is not enumerated by SimpleInit's fsvol layer on this device
(Logger Viewer: "conf: no logfs or esp found"), so a config file on ESP is
never read.  The FV volume *is* enumerated (the static config is loaded from
it), so putting the config there makes confd_init() find it.
"""
import hashlib
import os
import struct
import subprocess
import uuid
import zlib
import lzma

DL = r"C:\Users\Administrator\Downloads"
SRC = os.path.join(DL, "boot-tissot-debug-keyfix41-bootmenu.img")
OUT = os.path.join(DL, "boot-tissot-debug-keyfix43-config-fv-fixed.img")
CFG = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\04-woa\simpleinit.uefi.cfg"
GENFFS = (r"C:\Users\Administrator\Desktop\tissot-uefi-backup\full\work\edk2-msm"
          r"\Common\edk2\BaseTools\Source\C\bin\GenFfs.exe")
WORK = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\04-woa\winpe\cfg.section"
FFS = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\04-woa\cfg.ffs"
GUID = "a1b2c3d4-1111-2222-3333-444455556666"

LZ = 0xCE50
SEC = 0xCE38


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


# --- build a raw-section FFS holding the config ----------------------------
data = open(CFG, "rb").read()
size = len(data) + 4
section = bytearray([size & 0xFF, (size >> 8) & 0xFF, (size >> 16) & 0xFF, 0x01])
section += data
while len(section) % 4:
    section.append(0)
open(WORK, "wb").write(section)
subprocess.run([
    GENFFS, "-t", "EFI_FV_FILETYPE_FREEFORM", "-g", GUID,
    "-s", "-a", "8", "-i", WORK, "-o", FFS,
], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
cfg_ffs = bytearray(open(FFS, "rb").read())
# This old GenFfs.exe ignores -t and stamps Type=0x07 (DXE_DRIVER), which
# makes DxeCore try to execute our text file and then ASSERT with missing
# arch protocols.  Force FREEFORM (0x02), clean attributes/state, then fix
# the header checksum using EDK2's rule:
#   sum(header) - State - IntegrityCheck.File == 0 (mod 256)
cfg_ffs[18] = 0x02  # Type = EFI_FV_FILETYPE_FREEFORM
cfg_ffs[19] = 0x00  # Attributes
cfg_ffs[23] = 0xF8  # State = EFI_FILE_DATA_VALID | header valid
cfg_ffs[17] = 0xAA  # File checksum: fixed value because Attributes has no CHECKSUM bit
cfg_ffs[16] = 0
cfg_ffs[16] = (-(sum(cfg_ffs[:24]) - cfg_ffs[23] - cfg_ffs[17])) & 0xFF
print("config FFS", hex(len(cfg_ffs)), "type", hex(cfg_ffs[18]),
      "checksum", hex(cfg_ffs[17]))

# --- decode keyfix41 --------------------------------------------------------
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
print("base FFS count:", len(old), "FvMain:", hex(len(fv)),
      "budget:", hex(BUDGET))

insert = max((o + s + 7) & ~7 for o, g, s in old)
print("append config FFS at", hex(insert))
pos = insert
if len(fv) < pos:
    fv.extend(b"\xff" * (pos - len(fv)))
fv[pos:pos + len(cfg_ffs)] = cfg_ffs
pos = (pos + len(cfg_ffs) + 7) & ~7
if len(fv) < pos:
    fv.extend(b"\xff" * (pos - len(fv)))

struct.pack_into("<Q", fv, 0x28, len(fv) - 8)
struct.pack_into("<H", fv, 0x3A, fv_checksum(fv[8:8 + 0x48]))
print("FFS count now", len(ffs_list(fv, 8)), "FvMain", hex(len(fv)))

# --- repack ----------------------------------------------------------------
filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24,
            "lc": 3, "lp": 0, "pb": 2,
            "mode": lzma.MODE_NORMAL, "nice_len": 273,
            "mf": lzma.MF_BT4, "depth": 0}]
comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE,
                               filters=filters))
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
