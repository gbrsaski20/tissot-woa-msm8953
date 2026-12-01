#!/usr/bin/env python3
"""acpi_audit.py - periksa ACPI sebuah boot.img tissot dan laporkan apa pun
yang bisa membuat Windows berhenti sebelum logo.

Yang diperiksa:
  1. semua section dalam ACPI FFS (urutan, offset, ukuran, alignment)
  2. isi DSDT: signature/length/checksum
  3. FACP: alamat DSDT di offset 40 (Dsdt) dan 140 (XDsdt). Kalau nilai itu
     menunjuk alamat lama sementara section DSDT sudah bergeser, Windows tidak
     bisa menemukan DSDT - dan itu menghentikan boot sebelum logo.
  4. _CRS Device(USB0): di-parse sebagai resource descriptor sungguhan,
     bukan dibaca mentah, supaya descriptor yang cacat langsung kelihatan.

Pakai: python acpi_audit.py <boot.img>
"""
import lzma
import re
import struct
import subprocess
import sys
import tempfile
import uuid
import zlib
import os
import glob

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
ACPI_GUID = "7e374e25-8e01-4fee-87f2-390c23c606cd"

IASL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                    "11-usb", "iasl-win", "iasl.exe")


def fvh(d):
    return d.find(b"_FVH") - 0x28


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


def load(img):
    raw = bytearray(open(img, "rb").read())
    assert raw[:8] == b"ANDROID!"
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    zs = zlib.decompressobj(31)
    payload = zs.decompress(bytes(raw[page:page + ksize])) + zs.flush()
    fd = bytearray(payload[0x90:0x90 + 0x2000000])
    cb = fvh(fd)
    cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]
    lz = None
    for o, g, t, s in iter_ffs(fd, cb, cl):
        if g == FV_IMAGE_GUID:
            body = o + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            lz = (body + 24, sec - 0x18)
    assert lz, "FV_IMAGE LZMA tidak ada"
    lstart, budget = lz
    usize = struct.unpack_from("<Q", fd, lstart + 5)[0]
    fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
                   .decompress(bytes(fd[lstart:lstart + budget]), max_length=usize))
    return fv, fvh(fv), struct.unpack_from("<Q", fv, fvh(fv) + 0x20)[0]


def acpi_sections(fv, mb, ml):
    acpi = [e for e in iter_ffs(fv, mb, ml) if e[1] == ACPI_GUID]
    if len(acpi) != 1:
        return None, None, []
    ao, ag, at, asize = acpi[0]
    body = bytes(fv[ao + 24:ao + asize])
    secs, p = [], 0
    while p + 4 <= len(body):
        sz = struct.unpack_from("<I", body, p)[0] & 0xFFFFFF
        if sz < 4 or p + sz > len(body):
            break
        stride = (sz + 3) & ~3
        secs.append((p, sz, body[p + 3], bytes(body[p + 4:p + sz])))
        p += stride
    return ao, asize, secs


def parse_resources(bs):
    """Parse ACPI resource descriptors. Mengembalikan list (nama, detail)
    atau ('ERROR', ...) kalau ada descriptor cacat."""
    out, i = [], 0
    while i < len(bs):
        tag = bs[i]
        if tag == 0x79:
            out.append(("EndTag", 2))
            i += 2
            continue
        if tag & 0x80:                      # large descriptor
            ln = struct.unpack_from("<H", bs, i + 1)[0]
            total = ln + 3
            if total < 3 or i + total > len(bs):
                out.append(("ERROR", "descriptor 0x%02x @%d melampaui buffer" % (tag, i)))
                return out
            if tag == 0x86:                 # Memory32Fixed
                info = bs[i + 3]
                base = struct.unpack_from("<I", bs, i + 4)[0]
                size = struct.unpack_from("<I", bs, i + 8)[0]
                out.append(("Memory32Fixed", "rnge=0x%x base=0x%08x len=0x%x" % (info, base, size)))
            elif tag == 0x89:               # Extended Interrupt
                flags = bs[i + 3]
                cnt = bs[i + 4]
                if ln != 2 + 4 * cnt:
                    out.append(("ERROR", "ExtIRQ len=%d tapi count=%d (harus %d)"
                                % (ln, cnt, 2 + 4 * cnt)))
                    return out
                irqs = [struct.unpack_from("<I", bs, i + 5 + 4 * k)[0] for k in range(cnt)]
                # Extended Interrupt Flags: bit0 consumer/producer, bit1 mode
                # (0 = Level, 1 = Edge), bit2 polarity (0 = ActiveHigh), bit3 shared.
                usage = flags & 1
                edge = (flags >> 1) & 1
                low = (flags >> 2) & 1
                shr = (flags >> 3) & 1
                out.append(("ExtIRQ", "flags=0x%02x %s/%s/%s/%s irq=%s"
                            % (flags,
                               "Consumer" if usage else "Producer",
                               "Edge" if edge else "Level",
                               "ActiveLow" if low else "ActiveHigh",
                               "Shared" if shr else "Exclusive",
                               [hex(x) for x in irqs])))
            else:
                out.append(("large0x%02x" % tag, "len=%d" % ln))
            i += total
        else:                               # small descriptor
            n = (tag >> 3) & 3
            total = 1 + n
            out.append(("small0x%02x" % (tag >> 3), "len=%d" % n))
            i += total
    return out


def main():
    img = sys.argv[1]
    fv, mb, ml = load(img)
    print("=" * 66)
    print("image : %s" % os.path.basename(img))
    print("FV    : @0x%x len 0x%x (%d)" % (mb, ml, ml))

    ao, asize, secs = acpi_sections(fv, mb, ml)
    if ao is None:
        print("!! ACPI FFS tidak ditemukan / lebih dari satu")
        return 1
    print("ACPI  : FFS @0x%x size 0x%x, %d section" % (ao, asize, len(secs)))
    used = sum(((s + 3) & ~3) for _, s, _, _ in secs if s + ((s + 3) & ~3) - s <= s)
    used = sum((s + 3) & ~3 for _, s, _, _ in secs)
    print("        terpakai %d dari %d byte body (sisa %d)"
          % (used, asize - 24, (asize - 24) - used))
    for off, sz, typ, pl in secs:
        print("        @0x%04x type 0x%02x size 0x%05x  %r"
              % (off, typ, sz, pl[:4]))

    dsdt = None
    facp = None
    for off, sz, typ, pl in secs:
        if typ == 0x19 and pl[:4] == b"DSDT":
            dsdt = pl
        if typ == 0x19 and pl[:4] == b"FACP":
            facp = pl

    if dsdt:
        ln = struct.unpack_from("<I", dsdt, 4)[0]
        print("\nDSDT  : %d byte, len field %d (%s), checksum %s"
              % (len(dsdt), ln, "cocok" if ln == len(dsdt) else "SALAH",
                 "OK" if sum(dsdt) & 255 == 0 else "SALAH"))
        for k in (b"PNP0D10", b"USB0", b"TSC1", b"QCOM24BF"):
            print("        %-9s %s" % (k.decode(), "ADA" if k in dsdt else "-"))

    if facp:
        if len(facp) >= 44:
            dsdt_addr = struct.unpack_from("<I", facp, 40)[0]
            print("\nFACP  : Dsdt (off 40) = 0x%08x" % dsdt_addr)
        if len(facp) >= 148:
            x = struct.unpack_from("<Q", facp, 140)[0]
            print("        XDsdt (off 140) = 0x%016x" % x)

    # ---- parse _CRS USB0 dari AML lewat iasl ----
    if dsdt:
        tmp = tempfile.mkdtemp()
        aml = os.path.join(tmp, "d.aml")
        open(aml, "wb").write(dsdt)
        subprocess.run([IASL, "-d", "-p", os.path.join(tmp, "d"), aml],
                       capture_output=True)
        dsl_path = os.path.join(tmp, "d.dsl")
        if os.path.exists(dsl_path):
            dsl = open(dsl_path, encoding="utf-8", errors="replace").read()
            print("\n-- Device(USB0) _CRS --")
            m = re.search(r"Device \(USB0\).*?Name \(_CRS, Buffer \((0x[0-9A-Fa-f]+)\)(.*?)\n(\s*)\}\)",
                          dsl, re.S)
            if not m:
                print("   (tidak ada / gagal di-parse)")
            else:
                hexbytes = []
                for mm in re.finditer(r"/\* [0-9A-Fa-f]{4} \*/([^/\n]*)", m.group(2)):
                    hexbytes += [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{2})", mm.group(1))]
                print("   %d byte: %s" % (len(hexbytes), bytes(hexbytes).hex(" ")))
                for name, detail in parse_resources(bytes(hexbytes)):
                    print("   %-14s %s" % (name, detail))
    return 0


if __name__ == "__main__":
    sys.exit(main())
