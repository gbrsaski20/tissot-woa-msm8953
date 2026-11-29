"""Build keyfix46: diagnostics for the eMMC bring-up, embedded in both FVs.

Why this image exists
---------------------
keyfix41..45 all produced the SAME SimpleInit log:

    conf: no logfs or esp found
    conf: no default config save path
    prober: found UEFI Shell at /shell.efi from part 1
    prober: 1 items found

`confd_init()` (confd/uefi.c) only warns "no logfs or esp found" when
fsvol_lookup_by_part_label("logfs") and ("esp") both fail, and it only
warns "no default config save path" when the final

    for (i = 0; vs[i]; i++) if (try_default(vs[i])) break;

never succeeds -- i.e. NOT ONE enumerated volume is a writable,
file-backed volume.  The prober then finds exactly one item, in volume
index 1, and that item is the FV's own Shell.  Index 0 is FVMAIN_COMPACT.

Conclusion: the two firmware volumes are the ONLY volumes in the system.
The ESP never exists as a UEFI volume, so every config / efi_file /
by_file experiment in keyfix42..45 was aimed at a partition the firmware
cannot see at all.

This image therefore stops guessing and measures.  It embeds:
  simpleinit.static.uefi.cfg  -> verbose logger, no continue override
  startup.nsh                 -> shell script: dh -p BlockIo, drivers,
                                 map -r, then a raw SDHCI register dump
and it puts startup.nsh in BOTH firmware volumes so the shell finds it
whichever volume it was launched from.

Usage: python inject_diag_ffs.py [base.img]
"""
import hashlib
import lzma
import os
import struct
import sys
import uuid
import zlib

DL = r"C:\Users\Administrator\Downloads"
ROOT = r"C:\Users\Administrator\Desktop\tissot-uefi-backup"

SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    DL, "boot-tissot-debug-keyfix41-bootmenu.img")
OUT = os.environ.get("TISSOT_OUT",
                     os.path.join(DL, "boot-tissot-debug-keyfix46-diag.img"))

STATIC_CFG = os.environ.get(
    "TISSOT_STATIC_CFG",
    os.path.join(ROOT, "04-woa", "simpleinit.diag46.cfg"))
STARTUP_NSH = os.environ.get(
    "TISSOT_STARTUP_NSH",
    os.path.join(ROOT, "04-woa", "startup-diag46.nsh"))

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"

# GUIDs. 4b0364cf-... is the one upstream sdm845.fdf uses for the static
# config, so keep it. The two startup.nsh copies need distinct GUIDs
# because they live in different volumes.
CFG_GUID = "4b0364cf-1c5b-47aa-9073-d7b5039ce49b"
NSH_FVMAIN_GUID = "a1b2c3d4-1111-2222-3333-444455556666"
NSH_COMPACT_GUID = "b2c3d4e5-2222-3333-4444-555566667777"


def align4(b):
    return bytes(b) + b"\x00" * ((-len(b)) % 4)


def section(kind, payload):
    n = len(payload) + 4
    return bytes([n & 0xFF, (n >> 8) & 0xFF, (n >> 16) & 0xFF, kind]) + align4(payload)


def make_ffs(guid, data, ui_name):
    """FREEFORM FFS with RAW section + UI section and valid EDK2 checksums."""
    raw = section(0x01, data)                                      # EFI_SECTION_RAW
    ui = section(0x15, ui_name.encode("utf-16-le") + b"\x00\x00")   # EFI_SECTION_UI
    body = raw + ui
    size = 24 + len(body)
    ffs = bytearray(uuid.UUID(guid).bytes_le)
    ffs += bytes([0x00, 0xAA, 0x02, 0x00])                         # hdrchk, filechk, type, attr
    ffs += bytes([size & 0xFF, (size >> 8) & 0xFF, (size >> 16) & 0xFF, 0xF8])
    ffs += body
    ffs[16] = 0
    ffs[16] = (-(sum(ffs[:24]) - ffs[23] - ffs[17])) & 0xFF
    ffs += b"\xff" * ((-len(ffs)) % 8)
    assert (sum(ffs[:24]) - ffs[23] - ffs[17]) % 256 == 0
    return bytes(ffs)


def crlf(path):
    return open(path, "rb").read().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def find_fv(data, start=0):
    pos = data.find(b"_FVH", start)
    if pos < 0:
        raise SystemExit("no FV header")
    return pos - 0x28


def fv_len(data, base):
    return struct.unpack_from("<Q", data, base + 0x20)[0]


def iter_ffs(data, base, length):
    p = base + struct.unpack_from("<H", data, base + 0x30)[0]
    end = base + length
    while p + 24 <= end and p + 24 <= len(data):
        name = data[p:p + 16]
        ftype = data[p + 18]
        size = struct.unpack_from("<I", data, p + 20)[0] & 0xFFFFFF
        if size < 24 or p + size > end or p + size > len(data):
            return
        if not (name == b"\xff" * 16 and ftype == 0xFF):
            yield p, str(uuid.UUID(bytes_le=bytes(name))), ftype, size
        p = (p + size + 7) & ~7


def fix_fv_header(data, base, length):
    """Write FvLength and recompute the header checksum."""
    struct.pack_into("<Q", data, base + 0x20, length)
    hlen = struct.unpack_from("<H", data, base + 0x30)[0]
    struct.pack_into("<H", data, base + 0x32, 0)
    total = 0
    for i in range(0, hlen, 2):
        total += struct.unpack_from("<H", data, base + i)[0]
    struct.pack_into("<H", data, base + 0x32, (0x10000 - (total & 0xFFFF)) & 0xFFFF)
    total = 0
    for i in range(0, hlen, 2):
        total += struct.unpack_from("<H", data, base + i)[0]
    assert (total & 0xFFFF) == 0, "FV header checksum invalid"


def append_ffs(data, base, length, blobs):
    """Append FFS blobs after the last existing file; return new length."""
    entries = list(iter_ffs(data, base, length))
    pos = max(o + s for o, _, _, s in entries)
    pos = (pos + 7) & ~7
    for blob in blobs:
        if len(data) < pos + len(blob):
            data.extend(b"\xff" * (pos + len(blob) - len(data)))
        data[pos:pos + len(blob)] = blob
        pos = (pos + len(blob) + 7) & ~7
    if len(data) < pos:
        data.extend(b"\xff" * (pos - len(data)))
    return pos


def main():
    print("base:", SRC)
    raw = open(SRC, "rb").read()
    assert raw[:8] == b"ANDROID!"
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    rsize = struct.unpack_from("<I", raw, 16)[0]

    zs = zlib.decompressobj(31)
    payload = zs.decompress(raw[page:page + ksize]) + zs.flush()
    trailer = zs.unused_data
    assert len(payload) == 0x2000090, hex(len(payload))
    assert len(trailer) == 269968, hex(len(trailer))
    fd = bytearray(payload[0x90:0x90 + 0x2000000])

    # ---- 1. FVMAIN_COMPACT: append startup.nsh -------------------------
    cbase = find_fv(fd)
    clen = fv_len(fd, cbase)
    print(f"FVMAIN_COMPACT base=0x{cbase:x} len=0x{clen:x}")
    nsh = make_ffs(NSH_COMPACT_GUID, crlf(STARTUP_NSH), "startup.nsh")
    cend = append_ffs(fd, cbase, clen, [nsh])
    assert cend <= clen, "FVMAIN_COMPACT has no room"
    fix_fv_header(fd, cbase, clen)
    print(f"  + startup.nsh (compact) 0x{len(nsh):x} B, ends 0x{cend:x}")

    # ---- 2. decompress FvMain -----------------------------------------
    lz = None
    for off, g, t, s in iter_ffs(fd, cbase, clen):
        if g.lower() == FV_IMAGE_GUID:
            body = off + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            if str(uuid.UUID(bytes_le=bytes(fd[body + 4:body + 20]))).lower() == LZMA_GUID:
                lz = (body + 24, sec - 0x18)
            break
    assert lz, "LZMA section not found"
    lstart, budget = lz
    usize = struct.unpack_from("<Q", fd, lstart + 5)[0]
    fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(
        bytes(fd[lstart:lstart + budget]), max_length=usize))
    mbase = find_fv(fv)
    mlen = fv_len(fv, mbase)
    print(f"FvMain base=0x{mbase:x} len=0x{mlen:x}")

    # ---- 3. FvMain: static config + startup.nsh -----------------------
    blobs = [
        make_ffs(CFG_GUID, crlf(STATIC_CFG), "simpleinit.static.uefi.cfg"),
        make_ffs(NSH_FVMAIN_GUID, crlf(STARTUP_NSH), "startup.nsh"),
    ]
    mend = append_ffs(fv, mbase, mlen, blobs)
    fix_fv_header(fv, mbase, mend)
    print(f"  + static cfg 0x{len(blobs[0]):x} B")
    print(f"  + startup.nsh 0x{len(blobs[1]):x} B")
    print(f"  FvMain now 0x{mend:x}")

    # ---- 4. recompress -------------------------------------------------
    filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24,
                "lc": 3, "lp": 0, "pb": 2,
                "mode": lzma.MODE_NORMAL, "nice_len": 273,
                "mf": lzma.MF_BT4, "depth": 0}]
    comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE,
                                   filters=filters))
    struct.pack_into("<Q", comp, 5, len(fv))
    print(f"LZMA 0x{len(comp):x} of 0x{budget:x}")
    assert len(comp) <= budget, "LZMA does not fit"
    fd[lstart:lstart + budget] = bytes(comp) + b"\xff" * (budget - len(comp))

    # ---- 5. repack boot.img -------------------------------------------
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    body = bytes(payload[:0x90]) + bytes(fd)
    gz = (b"\x1f\x8b\x08\x00" + struct.pack("<I", 0x6B079ADA) + b"\x00\x03"
          + co.compress(body) + co.flush()
          + struct.pack("<II", zlib.crc32(body) & 0xFFFFFFFF,
                        len(payload) & 0xFFFFFFFF))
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
    print("\nwrote", OUT, len(out))
    print("sha256", hashlib.sha256(out).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
