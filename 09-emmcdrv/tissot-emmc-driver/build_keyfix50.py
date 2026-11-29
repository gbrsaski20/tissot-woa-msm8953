#!/usr/bin/env python3
"""keyfix50: replace the dead SDHCI/EmmcDxe chain with the standalone TissotEmmcDxe.

Input : boot-tissot-debug-keyfix48-diag.img  (or keyfix41/46: any image whose FvMain tail is
        [TissotSdccDxe, NonDiscoverablePciDeviceDxe, SdMmcPciHcDxe, EmmcDxe, (cfg), (nsh)])
Output: boot-tissot-debug-keyfix50-emmcdiag.img

What changes (everything else is byte-identical):
  FvMain   : tail from TissotSdccDxe onwards is cut and replaced by
               TissotEmmcDxe (DXE driver, depex = Metronome)  +  startup.nsh (read-only checks)
             -> the old chain is gone, so nothing else touches SDCC1; the static diag cfg is gone,
                so SimpleInit shows its normal boot menu again.
  Compact  : the old startup.nsh copy is replaced by the new one.
  FV header: FvLength / checksum rewritten, LZMA re-packed inside the original budget.
"""
import hashlib, lzma, os, struct, sys, uuid, zlib

SRC = sys.argv[1] if len(sys.argv) > 1 else "/mnt/user-data/uploads/boot-tissot-debug-keyfix48-diag.img"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/mnt/user-data/outputs/boot-tissot-debug-keyfix50-emmcdiag.img"
PE = os.environ.get("TISSOT_EMMC_PE", "/work/drv/TissotEmmcDxe.efi")
NSH = os.environ.get("TISSOT_NSH", "/work/startup-emmc49.nsh")

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
DRV_GUID = "b7a41e2c-5d93-4c18-9f06-3a8e2d7c1b50"
NSH_FVMAIN_GUID = "a1b2c3d4-1111-2222-3333-444455556666"
NSH_COMPACT_GUID = "b2c3d4e5-2222-3333-4444-555566667777"
METRONOME_ARCH = "26baccb2-6f42-11d4-bce7-0080c73c8881"
OLD_CHAIN = {  # must be removed (all of them are at the FV tail)
    "9f2c1b6d-4a85-4e31-9d77-0c1f2a3b4e55": "TissotSdccDxe",
    "71fd84cd-353b-464d-b7a4-6ea7b96995cb": "NonDiscoverablePciDeviceDxe",
    "8e325979-3fe1-4927-aae2-8f5c4bd2af0d": "SdMmcPciHcDxe",
    "2145f72f-e6f1-4440-a828-59dc9aab5f89": "EmmcDxe",
}
OLD_CFG = "4b0364cf-1c5b-47aa-9073-d7b5039ce49b"


def align4(b): return bytes(b) + b"\x00" * ((-len(b)) % 4)
def section(kind, payload):
    n = len(payload) + 4
    return bytes([n & 255, (n >> 8) & 255, (n >> 16) & 255, kind]) + align4(payload)


def ffs(guid, ftype, sections_blob):
    size = 24 + len(sections_blob)
    h = bytearray(uuid.UUID(guid).bytes_le)
    h += bytes([0, 0xAA, ftype, 0x00, size & 255, (size >> 8) & 255, (size >> 16) & 255, 0xF8])
    h[16] = (-(sum(h[:24]) - h[23] - h[17])) & 255
    out = bytes(h) + sections_blob
    out += b"\xff" * ((-len(out)) % 8)
    assert (sum(out[:24]) - out[23] - out[17]) % 256 == 0
    return out


def driver_ffs(guid, pe, name, depex_guids):
    dep = b"".join(b"\x02" + uuid.UUID(g).bytes_le for g in depex_guids) + b"\x08"
    body = section(0x13, dep) + section(0x10, pe) + section(0x15, name.encode("utf-16-le") + b"\0\0")
    return ffs(guid, 0x07, body)


def raw_ffs(guid, data, name):
    return ffs(guid, 0x02, section(0x01, data) + section(0x15, name.encode("utf-16-le") + b"\0\0"))


def find_fv(d, start=0):
    p = d.find(b"_FVH", start)
    assert p >= 0
    return p - 0x28


def iter_ffs(d, b, l):
    p = b + struct.unpack_from("<H", d, b + 0x30)[0]
    e = b + l
    while p + 24 <= e and p + 24 <= len(d):
        n = d[p:p + 16]; t = d[p + 18]; s = struct.unpack_from("<I", d, p + 20)[0] & 0xFFFFFF
        if s < 24 or p + s > e or p + s > len(d):
            return
        if not (n == b"\xff" * 16 and t == 0xFF):
            yield p, str(uuid.UUID(bytes_le=bytes(n))), t, s
        p = (p + s + 7) & ~7


def fix_fv_header(d, b, length):
    struct.pack_into("<Q", d, b + 0x20, length)
    hl = struct.unpack_from("<H", d, b + 0x30)[0]
    struct.pack_into("<H", d, b + 0x32, 0)
    t = sum(struct.unpack_from("<H", d, b + i)[0] for i in range(0, hl, 2))
    struct.pack_into("<H", d, b + 0x32, (0x10000 - (t & 0xFFFF)) & 0xFFFF)
    t = sum(struct.unpack_from("<H", d, b + i)[0] for i in range(0, hl, 2))
    assert (t & 0xFFFF) == 0


def main():
    for f in (PE, NSH):
        assert os.path.exists(f), f
    raw = open(SRC, "rb").read()
    assert raw[:8] == b"ANDROID!"
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    rsize = struct.unpack_from("<I", raw, 16)[0]
    zs = zlib.decompressobj(31)
    payload = zs.decompress(raw[page:page + ksize]) + zs.flush()
    trailer = zs.unused_data
    assert len(payload) == 0x2000090 and len(trailer) == 269968
    fd = bytearray(payload[0x90:0x90 + 0x2000000])

    pe = bytearray(open(PE, "rb").read())
    # DllCharacteristics := 0 (same as GenFw output; no NX_COMPAT / ASLR flags the loader never reads)
    peoff = struct.unpack_from("<I", pe, 0x3C)[0]
    struct.pack_into("<H", pe, peoff + 24 + 70, 0)
    assert struct.unpack_from("<H", pe, peoff + 4)[0] == 0xAA64
    nsh = open(NSH, "rb").read().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")

    # ---- compact FV: swap startup.nsh copy ------------------------------------
    cb = find_fv(fd); cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]
    ents = list(iter_ffs(fd, cb, cl))
    last = ents[-1]
    assert last[1] == NSH_COMPACT_GUID, last
    new_c = raw_ffs(NSH_COMPACT_GUID, nsh, "startup.nsh")
    fd[last[0]:last[0] + last[3] + 8] = b"\xff" * (last[3] + 8)
    fd[last[0]:last[0] + len(new_c)] = new_c
    fix_fv_header(fd, cb, cl)
    print(f"compact: startup.nsh {last[3]:#x} -> {len(new_c):#x} B")

    # ---- decompress FvMain ------------------------------------------------------
    lz = None
    for o, g, t, s in iter_ffs(fd, cb, cl):
        if g == FV_IMAGE_GUID:
            body = o + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            assert str(uuid.UUID(bytes_le=bytes(fd[body + 4:body + 20]))) == LZMA_GUID
            lz = (body + 24, sec - 0x18)
    lstart, budget = lz
    usize = struct.unpack_from("<Q", fd, lstart + 5)[0]
    fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(bytes(fd[lstart:lstart + budget]), max_length=usize))
    mb = find_fv(fv); ml = struct.unpack_from("<Q", fv, mb + 0x20)[0]
    ents = list(iter_ffs(fv, mb, ml))

    # ---- locate and verify the tail to cut --------------------------------------
    names = [e[1] for e in ents]
    first = next(i for i, e in enumerate(ents) if e[1] in OLD_CHAIN)
    tail = ents[first:]
    allowed = set(OLD_CHAIN) | {OLD_CFG, NSH_FVMAIN_GUID}
    bad = [t for t in tail if t[1] not in allowed]
    assert not bad, f"unexpected files after the old chain: {bad}"
    assert {t[1] for t in tail} >= set(OLD_CHAIN), "old chain incomplete"
    cut = tail[0][0]
    print(f"FvMain: cutting tail at {cut:#x}: " + ", ".join(OLD_CHAIN.get(t[1], t[1][:8]) for t in tail))

    drv = driver_ffs(DRV_GUID, bytes(pe), "TissotEmmcDxe", [METRONOME_ARCH])
    nsh_ffs = raw_ffs(NSH_FVMAIN_GUID, nsh, "startup.nsh")
    pos = cut
    for blob in (drv, nsh_ffs):
        assert pos + len(blob) <= len(fv), "FV buffer too small"
        fv[pos:pos + len(blob)] = blob
        pos += len(blob)
    mend = (pos + 7) & ~7
    fv[mend:] = b"\xff" * (len(fv) - mend)       # clear leftover bytes of the removed drivers
    fv = fv[:mend]
    fix_fv_header(fv, mb, mend)
    print(f"  + TissotEmmcDxe {len(drv):#x} B (PE {len(pe):#x} B), startup.nsh {len(nsh_ffs):#x} B")
    print(f"  FvMain {ml:#x} -> {mend:#x}")

    # ---- recompress --------------------------------------------------------------
    filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24, "lc": 3, "lp": 0, "pb": 2,
                "mode": lzma.MODE_NORMAL, "nice_len": 273, "mf": lzma.MF_BT4, "depth": 0}]
    comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE, filters=filters))
    struct.pack_into("<Q", comp, 5, len(fv))
    print(f"LZMA {len(comp):#x} of {budget:#x} (free {budget - len(comp):#x})")
    assert len(comp) <= budget
    fd[lstart:lstart + budget] = bytes(comp) + b"\xff" * (budget - len(comp))

    # ---- repack boot.img ---------------------------------------------------------
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    body = bytes(payload[:0x90]) + bytes(fd)
    gz = (b"\x1f\x8b\x08\x00" + struct.pack("<I", 0x6B079ADA) + b"\x00\x03" + co.compress(body) + co.flush()
          + struct.pack("<II", zlib.crc32(body) & 0xFFFFFFFF, len(payload) & 0xFFFFFFFF))
    new_kern = gz + trailer
    hdr = bytearray(raw[:page]); struct.pack_into("<I", hdr, 8, len(new_kern))
    out = bytearray(hdr) + new_kern
    while len(out) % page: out.append(0)
    ram_off = page + ((ksize + page - 1) // page) * page
    out += raw[ram_off:ram_off + rsize]
    while len(out) % page: out.append(0)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "wb").write(out)
    print("wrote", OUT, len(out), "\nsha256", hashlib.sha256(out).hexdigest())


if __name__ == "__main__":
    main()
