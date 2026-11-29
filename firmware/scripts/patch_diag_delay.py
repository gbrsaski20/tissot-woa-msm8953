"""Replace TissotEmmcDiagDxe in keyfix38 with a copy whose 8s timer is 1s.

The boot menu repaints over the magenta flash and the 8s diagnostic timer
fires too late to be useful, so the panel just shows SimpleInit.  Only two
MOVZ/MOVK immediates in the driver change; FFS size and header checksum stay
the same.
"""
import struct, zlib, lzma, hashlib, os, uuid

DL = r"C:\Users\Administrator\Downloads"
SRC = os.path.join(DL, "boot-tissot-debug-keyfix38-emmcstd.img")
OUT = os.path.join(DL, "boot-tissot-debug-keyfix39-diagfast.img")
PATCHED = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\03-images\kf38-diag-fast.ffs"

DIAG = "b7c3e1a4-2f58-4d19-8c6e-5a9b0d7f3e21"
LZ = 0xCE50
SEC = 0xCE38


def fv_checksum(hdr):
    t = bytearray(hdr)
    struct.pack_into("<H", t, 0x32, 0)
    return (0x10000 - (sum(struct.unpack_from("<36H", t, 0)) & 0xFFFF)) & 0xFFFF


raw = open(SRC, "rb").read()
page = struct.unpack_from("<I", raw, 36)[0]
ksize = struct.unpack_from("<I", raw, 8)[0]
rsize = struct.unpack_from("<I", raw, 16)[0]
zs = zlib.decompressobj(31)
payload = zs.decompress(raw[page:page + ksize]) + zs.flush()
trailer = zs.unused_data
fd = bytearray(payload[0x90:0x90 + 0x2000000])
sec = struct.unpack_from("<I", fd, SEC)[0] & 0xFFFFFF
budget = sec - 0x18
fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(
    bytes(fd[LZ:LZ + budget])))

p = 8 + struct.unpack_from("<H", fv, 8 + 0x30)[0]
end = 8 + struct.unpack_from("<Q", fv, 0x28)[0]
new = open(PATCHED, "rb").read()
found = False
while p + 24 <= end:
    sz = struct.unpack_from("<I", fv, p + 20)[0] & 0xFFFFFF
    if sz < 24 or p + sz > end:
        break
    if str(uuid.UUID(bytes_le=bytes(fv[p:p + 16]))) == DIAG:
        assert sz == len(new), (hex(sz), hex(len(new)))
        fv[p:p + sz] = new
        print("patched diag FFS at", hex(p), hex(sz))
        found = True
        break
    p = (p + sz + 7) & ~7
assert found

struct.pack_into("<H", fv, 0x3A, fv_checksum(fv[8:8 + 0x48]))

filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24,
            "lc": 3, "lp": 0, "pb": 2,
            "mode": lzma.MODE_NORMAL, "nice_len": 273,
            "mf": lzma.MF_BT4, "depth": 0}]
comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE,
                               filters=filters))
struct.pack_into("<Q", comp, 5, len(fv))
print("LZMA", hex(len(comp)), "of", hex(budget))
assert len(comp) <= budget
fd[LZ:LZ + budget] = bytes(comp) + b"\xff" * (budget - len(comp))

co = zlib.compressobj(9, zlib.DEFLATED, -15)
blob = bytes(payload[:0x90]) + bytes(fd)
gz = (b"\x1f\x8b\x08\x00" + struct.pack("<I", 0x6B079ADA) + b"\x00\x03"
      + co.compress(blob) + co.flush()
      + struct.pack("<II", zlib.crc32(blob) & 0xFFFFFFFF, len(payload) & 0xFFFFFFFF))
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
