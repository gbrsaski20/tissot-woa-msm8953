#!/usr/bin/env python3
"""Build parameterised USB ACPI variants on top of keyfix55.

Fixes the AML PkgLength bug in patch_dsdt_usb.py (0x81 xx was wrong; correct
encoding is 0x40|(n&0xF), n>>4 for 2-byte lengths).  Three test variants are
produced from the same known-good keyfix55 image so only the DSDT changes.
"""
import argparse
import hashlib
import lzma
import struct
import uuid
import zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
ACPI_GUID = "7e374e25-8e01-4fee-87f2-390c23c606cd"
DSDT_SECTION = 0x19

USB_MMIO = 0x07000000
USB_SIZE = 0xC8D0


def align4(b):
    return bytes(b) + b"\x00" * ((-len(b)) % 4)


def section(kind, payload):
    n = len(payload) + 4
    assert n < (1 << 24)
    return bytes([n & 255, (n >> 8) & 255, (n >> 16) & 255, kind]) + align4(payload)


def pkglen(n):
    """Correct ACPI AML PkgLength (minimum encoding)."""
    if n < 0x40:
        return bytes([n])
    if n < 0x1000:
        return bytes([0x40 | (n & 0xF), (n >> 4) & 0xFF])
    if n < 0x100000:
        return bytes([0x80 | (n & 0xF), (n >> 4) & 0xFF, (n >> 12) & 0xFF])
    raise ValueError("AML term too large")


def pkg_total(payload_len):
    """PkgLength for a term whose payload is payload_len bytes.

    ACPI PkgLength counts itself, so find the encoding whose byte length
    matches the extra bytes added to payload_len.
    """
    for extra in (1, 2, 3):
        enc = pkglen(payload_len + extra)
        if len(enc) == extra:
            return enc
    raise ValueError("AML package length does not converge")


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


def fix_ffs_checksum(d, off):
    h = bytearray(d[off:off + 24])
    print("DBG func in ", h.hex())
    h[16] = 0
    h[16] = (-(sum(h) - h[23] - h[17])) & 255
    print("DBG func out", h.hex())
    d[off:off + 24] = h


def split_sections(body):
    out = []
    p = 0
    while p + 4 <= len(body):
        sz = struct.unpack_from("<I", body, p)[0] & 0xFFFFFF
        if sz < 4 or p + sz > len(body):
            break
        stride = (sz + 3) & ~3
        out.append((p, min(p + stride, len(body)), body[p + 3], bytes(body[p:p + stride])))
        p += stride
    return out


def build_crs(old_dsdt, irq, irq_flags):
    i = old_dsdt.find(b"\x0a\x17")
    assert i > 0, "no ResourceTemplate buffer in DSDT"
    crs = bytearray(old_dsdt[i + 2:i + 25])
    assert len(crs) == 23, "unexpected CRS length"
    assert crs[0] == 0x86 and crs[12] == 0x89 and crs[21] == 0x79, "CRS layout"
    crs[4:8] = USB_MMIO.to_bytes(4, "little")
    crs[8:12] = USB_SIZE.to_bytes(4, "little")
    crs[16] = irq_flags
    crs[17:21] = irq.to_bytes(4, "little")
    return bytes(crs)


def name_obj(name, value):
    return b"\x08" + name + value


def build_usb_aml(crs, hid, cid, uid, sta, add_adr, sta_method):
    hid_b = b"\x0d" + hid.encode("ascii") + b"\x00"
    if "\\" in cid:
        cid_b = b"\x0d" + cid.encode("ascii") + b"\x00"
    else:
        cid_b = b"\x0d" + cid.encode("ascii") + b"\x00"
    terms = name_obj(b"_HID", hid_b)
    terms += name_obj(b"_CID", cid_b)
    terms += name_obj(b"_UID", bytes([uid]))
    terms += name_obj(b"_CCA", b"\x00")
    if add_adr:
        terms += name_obj(b"_ADR", b"\x00")
        terms += name_obj(b"_S0W", b"\x0a\x03")
    terms += b"\x08\x5f\x43\x52\x53\x11\x1a\x0a\x17" + crs
    if sta_method:
        # Method(_STA, 0, NotSerialized) { Return (0xNN) }
        method_body = b"_STA" + b"\x00" + b"\xa4\x0a" + bytes([sta])
        terms += b"\x14" + pkg_total(len(method_body)) + method_body
    else:
        terms += name_obj(b"_STA", b"\x0a" + bytes([sta]))
    dev = b"\x5b\x82" + pkg_total(len(b"USB0") + len(terms)) + b"USB0" + terms
    body = b"\x5f\x53\x42\x5f" + dev
    return b"\x10" + pkg_total(len(body)) + body


def patch_dsdt(old, args):
    assert old[:4] == b"DSDT", "not a DSDT"
    assert struct.unpack_from("<I", old, 4)[0] == len(old), "bad DSDT length"
    assert (sum(old) & 255) == 0, "bad DSDT checksum"
    assert b"QCOM24BF" in old, "base DSDT must already have the storage fix"
    assert b"PNP0D10" not in old and b"QCOM2430" not in old, "USB device already present"
    new = bytearray(old)
    new += build_usb_aml(build_crs(old, args.irq, args.irq_flags), args.hid,
                         args.cid, args.uid, args.sta, args.add_adr,
                         args.sta_method)
    struct.pack_into("<I", new, 4, len(new))
    new[9] = 0
    new[9] = (-sum(new)) & 255
    assert (sum(new) & 255) == 0, "patched DSDT checksum"
    print("DSDT %d -> %d bytes" % (len(old), len(new)))
    return bytes(new)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--dsdt-file",
                    help="use this already-compiled DSDT AML instead of generating terms")
    ap.add_argument("--hid", default="PNP0D10")
    ap.add_argument("--cid", default="PNP0D10")
    ap.add_argument("--irq", type=int, default=172)
    ap.add_argument("--irq-flags", type=int, default=0x01,
                    help="Extended IRQ flags byte; 0x19 = Level/ActiveHigh/Shared")
    ap.add_argument("--uid", type=int, default=0)
    ap.add_argument("--sta", type=int, default=15)
    ap.add_argument("--sta-method", action="store_true",
                    help="encode _STA as Method() Return() instead of a Name")
    ap.add_argument("--add-adr", action="store_true")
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
    abody = bytes(fv[ao + 24:ao + asize])
    secs = split_sections(abody)
    dsdt_sec = [s for s in secs if s[2] == DSDT_SECTION and s[3][4:8] == b"DSDT"]
    assert len(dsdt_sec) == 1, "exactly one DSDT section expected"
    s0, s1, _, sraw = dsdt_sec[0]
    old_dsdt = sraw[4:4 + struct.unpack_from("<I", sraw, 8)[0]]
    if a.dsdt_file:
        new_dsdt = bytearray(open(a.dsdt_file, "rb").read())
        assert new_dsdt[:4] == b"DSDT", "replacement is not a DSDT"
        struct.pack_into("<I", new_dsdt, 4, len(new_dsdt))
        new_dsdt[9] = 0
        new_dsdt[9] = (-sum(new_dsdt)) & 255
        assert (sum(new_dsdt) & 255) == 0, "replacement DSDT checksum"
        print("DSDT %d -> %d bytes (replacement %s)" %
              (len(old_dsdt), len(new_dsdt), a.dsdt_file))
        new_dsdt = bytes(new_dsdt)
    else:
        new_dsdt = patch_dsdt(old_dsdt, a)
    new_sec = section(DSDT_SECTION, new_dsdt)

    new_body = bytearray()
    for start, end, kind, rawsec in secs:
        new_body += new_sec if start == s0 else rawsec
    new_body += b"\xff" * ((len(abody) - len(new_body)) % 8)
    delta = len(new_body) - len(abody)
    assert delta % 8 == 0, "FFS growth must preserve 8-byte alignment"
    print("ACPI FFS %#x -> %#x (delta %#x)" % (asize, 24 + len(new_body), delta))

    print("DBG before", fv[ao:ao + 24].hex())
    fv[ao + 24:ao + asize] = new_body
    struct.pack_into("<I", fv, ao + 20, (asize + delta) & 0xFFFFFF)
    fix_ffs_checksum(fv, ao)
    print("DBG after ", fv[ao:ao + 24].hex())
    fix_fv_header(fv, mb, ml + delta)
    fv += b"\xff" * delta

    filters = [{"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24, "lc": 3, "lp": 0,
                "pb": 2, "mode": lzma.MODE_NORMAL, "nice_len": 273,
                "mf": lzma.MF_BT4, "depth": 0}]
    comp = bytearray(lzma.compress(bytes(fv), format=lzma.FORMAT_ALONE,
                                   filters=filters))
    struct.pack_into("<Q", comp, 5, len(fv))
    print("LZMA %#x / budget %#x" % (len(comp), budget))
    if len(comp) > budget:
        grow = (len(comp) - budget + 0x17) & ~7
        struct.pack_into("<I", fd, body_off,
                         (struct.unpack_from("<I", fd, body_off)[0] & ~0xFFFFFF)
                         | (fv_sec + grow))
        struct.pack_into("<I", fd, fv_ffs_off + 20,
                         (struct.unpack_from("<I", fd, fv_ffs_off + 20)[0] & ~0xFFFFFF)
                         | (fv_ffs_size + grow))
        fix_ffs_checksum(fd, fv_ffs_off)
        budget += grow
        print("grew GUIDED FFS by %#x, budget %#x" % (grow, budget))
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
