#!/usr/bin/env python3
"""
dsdt-usb-instead-of-touch.py

Menambahkan node USB ke DSDT tissot **tanpa menumbuhkan image**.

Kenapa perlu trik ini
---------------------
`patch_dsdt_usb_v2.py` menambah ~94 byte ke DSDT. FV di keyfix86 sudah
terpakai habis (60 FFS, sisa 12 byte), dan hasil LZMA hanya punya sisa 89
byte di bawah budget. Menumbuhkan guided FFS - yang dilakukan skrip lama
saat overflow - membuat boot berhenti:

    ConvertPages: failed to find range 102000 - 102FFF

Itu yang membunuh keyfix104. Kemungkinan besar keyfix99 (PEP0) juga, karena
ukurannya persis sama.

Jadi: buat tempat, jangan menambah.

Yang dihapus
------------
Tiga device touch di `_SB`:

    GIO0  _HID QCOM0217   _STA -> Return(0)
    IC13  _HID QCOM0220   _STA -> Return(0)
    TSC1  _HID FTTS8719   _STA -> Return(0)

Semuanya sudah `_STA = 0`, jadi **sudah tidak aktif** di Windows. Dan kita
sudah membuktikan (D4 / keyfix103) bahwa TSC1 dengan `_HID FTTS8719`
membuat boot hang sebelum logo - jadi node ini bahkan berbahaya.

Driver touch kita sendiri (`14-driver-build/`, bit-bang I2C) **tidak butuh
node ACPI sama sekali**: probe dijalankan dari `DriverEntry`, alamat dan pin
diambil dari DTB yang kita ketahui. Jadi menghapus ketiganya tidak
menghilangkan kemampuan apa pun.

Yang ditambahkan
----------------
    Device (USB0) {
        _HID  "PNP0D10"          // inbox usbxhci.inf
        _CID  "PNP0D10"
        _UID  0
        _CCA  0
        _CRS  Memory32Fixed(0x07000000, 0xC8D0) + ExtIRQ 136
        _STA  0x0F
    }

Data dari stock DTB (bukan tebakan):
    ssusb@7000000  reg 0x7000000 0xFC000
    dwc3@7000000   reg 0x7000000 0xC8D0
    interrupts     0x88 (136) hs_phy, 0x8C (140) dwc3, 0xDC (220) pwr_event

PkgLength dihitung ulang untuk Scope, jadi tidak ada byte yang bergeser
salah. Hasilnya diperiksa: checksum, panjang, dan ukuran akhir.

Pakai:
    python 11-usb/dsdt-usb-instead-of-touch.py /tmp/dsdt86.aml /tmp/dsdt-new.aml
    python 11-usb/dsdt-usb-instead-of-touch.py in.aml out.aml --irq 136 --keep-touch
"""

import argparse
import struct
import sys

USB_MMIO = 0x07000000
USB_SIZE = 0xC8D0

TOUCH_DEVICES = (b"GIO0", b"IC13", b"TSC1")


# ------------------------------------------------------------------ AML helpers

def pkglen_enc(n):
    """ACPI PkgLength: jumlah byte encoding ikut dihitung."""
    for extra in (1, 2, 3, 4):
        total = n + extra
        if extra == 1 and total < 0x40:
            return bytes([total])
        if extra == 2 and total < 0x1000:
            return bytes([0x40 | (total & 0xF), (total >> 4) & 0xFF])
        if extra == 3 and total < 0x100000:
            return bytes([0x80 | (total & 0xF), (total >> 4) & 0xFF,
                          (total >> 12) & 0xFF])
    raise ValueError("PkgLength terlalu besar")


def pkg_decode(d, i):
    """Baca PkgLength di d[i]. Kembalikan (nilai, jumlah_byte)."""
    lead = d[i]
    if lead & 0xC0 == 0:
        return lead, 1
    if lead & 0xC0 == 0x40:
        return ((d[i + 1]) << 4) | (lead & 0xF), 2
    if lead & 0xC0 == 0x80:
        return ((d[i + 2]) << 12) | ((d[i + 1]) << 4) | (lead & 0xF), 3
    return (((d[i + 3]) << 20) | ((d[i + 2]) << 12) |
            ((d[i + 1]) << 4) | (lead & 0xF)), 4


def find_scope_sb(d):
    """Cari Scope(_SB_) di level teratas. Kembalikan (offset, body_off, body_len)."""
    i = 0x24                      # lewati header DSDT
    while i < len(d) - 6:
        if d[i] == 0x10:          # ScopeOp
            val, pl = pkg_decode(d, i + 1)
            name_off = i + 1 + pl
            if d[name_off:name_off + 4] == b"_SB_":
                body_off = name_off + 4
                body_len = (i + 1 + val) - body_off
                return i, body_off, body_len
        i += 1
    raise RuntimeError("Scope(_SB_) tidak ditemukan")


def iter_devices(d, start, end):
    """Iterasi DeviceOp di dalam rentang. Hasilkan (offset, total_len, nama)."""
    i = start
    while i < end - 4:
        if d[i] == 0x5B and d[i + 1] == 0x82:          # ExtOpPrefix + DeviceOp
            val, pl = pkg_decode(d, i + 2)
            name_off = i + 2 + pl
            if name_off + 4 <= end:
                yield i, 2 + val, d[name_off:name_off + 4]
            i += 2 + val
            continue
        # lewati term lain dengan PkgLength kalau ada
        if d[i] in (0x10, 0x14) and i + 1 < end:
            try:
                val, pl = pkg_decode(d, i + 1)
                i += 1 + val
                continue
            except Exception:
                pass
        i += 1


# --------------------------------------------------------------- AML generators

def name_str(name, s):
    return b"\x08" + name + b"\x0d" + s.encode("ascii") + b"\x00"


def name_byte(name, v):
    return b"\x08" + name + b"\x0a" + bytes([v])


def method_return(name, ret_byte):
    """Method(nama, 0, NotSerialized) { Return(0xNN) }"""
    body = name + b"\x00" + b"\xa4\x0a" + bytes([ret_byte])
    return b"\x14" + pkglen_enc(len(body)) + body


def name_crs(mem_base, mem_size, irq, irq_flags):
    """
    _CRS = Buffer dengan ResourceTemplate:
      Memory32Fixed (0x86, rw=1, base, size)
      ExtendedIRQ  (0x89, len=6, flags, count=1, int, 0x00, source)
      EndTag       (0x79, 0x00)
    """
    res = bytearray()
    res += bytes([0x86, 0x09, 0x00, 0x01])                  # 32-bit mem, rw
    res += mem_base.to_bytes(4, "little")
    res += mem_size.to_bytes(4, "little")
    res += bytes([0x89, 0x06, 0x00, irq_flags])             # ExtIRQ
    res += (1).to_bytes(4, "little")                        # count
    res += irq.to_bytes(4, "little")
    res += bytes([0x00])                                    # source index
    res += bytes([0x79, 0x00])                              # EndTag

    buf = b"\x11" + pkglen_enc(len(res) + 1) + b"\x0a" + bytes([len(res)]) + bytes(res)
    return b"\x08" + b"_CRS" + buf


def build_usb_device(hid, cid, uid, sta, irq, irq_flags):
    terms = b""
    terms += name_str(b"_HID", hid)
    terms += name_str(b"_CID", cid)
    terms += name_byte(b"_UID", uid)
    terms += name_byte(b"_CCA", 0)
    terms += name_crs(USB_MMIO, USB_SIZE, irq, irq_flags)
    terms += name_byte(b"_STA", sta)

    body = b"USB0" + terms
    return b"\x5b\x82" + pkglen_enc(len(body)) + body


# ------------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--irq", type=int, default=136,
                    help="GSI untuk ExtIRQ; DTB: 136 hs_phy, 140 dwc3, 220 pwr_event")
    ap.add_argument("--irq-flags", type=lambda x: int(x, 0), default=0x19,
                    help="0x19 = Level/ActiveHigh/Shared")
    ap.add_argument("--hid", default="PNP0D10")
    ap.add_argument("--cid", default="PNP0D10")
    ap.add_argument("--uid", type=int, default=0)
    ap.add_argument("--sta", type=int, default=0x0F)
    ap.add_argument("--keep-touch", action="store_true",
                    help="jangan hapus GIO0/IC13/TSC1 (hanya kalau ruang cukup)")
    args = ap.parse_args()

    d = bytearray(open(args.src, "rb").read())

    if d[:4] != b"DSDT":
        raise SystemExit("bukan DSDT")
    if struct.unpack_from("<I", d, 4)[0] != len(d):
        raise SystemExit("panjang DSDT di header tidak cocok")
    if sum(d) & 0xFF:
        raise SystemExit("checksum DSDT asli salah")
    if b"PNP0D10" in d:
        raise SystemExit("DSDT sudah punya node USB")

    scope_off, body_off, body_len = find_scope_sb(d)
    print("Scope(_SB_) @0x%X  body 0x%X..0x%X (%d byte)"
          % (scope_off, body_off, body_off + body_len, body_len))

    # ---------- kumpulkan device yang akan dihapus ----------
    removed = []
    keep = []
    if not args.keep_touch:
        for off, total, name in iter_devices(d, body_off, body_off + body_len):
            if name in TOUCH_DEVICES:
                removed.append((off, total, name))
            else:
                keep.append((off, total, name))
    else:
        for off, total, name in iter_devices(d, body_off, body_off + body_len):
            keep.append((off, total, name))

    removed_bytes = sum(t for _, t, _ in removed)
    for off, total, name in removed:
        print("  hapus  %-6s @0x%X  %d byte" % (name.decode(), off, total))
    print("  total dihapus: %d byte" % removed_bytes)

    # ---------- susun ulang body _SB_ ----------
    drop = {off for off, _, _ in removed}
    new_body = bytearray()
    p = body_off
    end = body_off + body_len
    while p < end:
        hit = None
        for off, total, name in removed:
            if off == p:
                hit = total
                break
        if hit is not None:
            p += hit
            continue
        new_body.append(d[p])
        p += 1

    usb = build_usb_device(args.hid, args.cid, args.uid, args.sta,
                           args.irq, args.irq_flags)
    new_body += usb

    delta = len(new_body) - body_len
    print("body _SB_: %d -> %d byte (delta %+d)" % (body_len, len(new_body), delta))

    # ---------- susun ulang DSDT ----------
    head = bytearray(d[:scope_off])
    tail_start = end
    out = bytearray()
    out += head
    out += b"\x10" + pkglen_enc(len(new_body) + 4) + b"_SB_" + new_body
    out += d[tail_start:]

    struct.pack_into("<I", out, 4, len(out))
    out[9] = 0
    out[9] = (-sum(out)) & 0xFF

    # ---------- verifikasi ----------
    assert out[:4] == b"DSDT"
    assert struct.unpack_from("<I", out, 4)[0] == len(out)
    assert (sum(out) & 0xFF) == 0, "checksum hasil salah"
    assert b"PNP0D10" in out, "node USB tidak masuk"
    if not args.keep_touch:
        for t in TOUCH_DEVICES:
            assert t not in out, "%s masih ada" % t.decode()

    print("DSDT %d -> %d byte (delta %+d)" % (len(d), len(out), len(out) - len(d)))
    print("checksum OK, USB0 ada%s"
          % ("" if args.keep_touch else ", GIO0/IC13/TSC1 terhapus"))

    open(args.out, "wb").write(bytes(out))
    print("tulis", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
