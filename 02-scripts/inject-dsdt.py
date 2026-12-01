#!/usr/bin/env python3
"""inject-dsdt.py - ganti section DSDT di dalam ACPI FFS sebuah boot.img tissot.

Kenapa ada skrip terpisah dari 11-usb/build-dsdt-image.py
--------------------------------------------------------
Versi lama mencoba beberapa setelan LZMA dan **boleh menumbuhkan FV**
(`fv = fv[:mb+ml+delta]`). Untuk image ini itu fatal: FV tinggal punya
12 byte ruang, jadi setiap penumbuhan menggeser FVMAIN dan DxeCore gagal
memetakannya:

    ConvertPages: failed to find range 102000 - 102FFF

Persis itu yang membunuh keyfix104. Skrip ini **tidak pernah** mengubah
panjang FV maupun FFS: DSDT baru wajib muat di dalam FFS yang sama, dan
stream LZMA wajib muat di budget yang sama. Kalau tidak muat, dia berhenti
dengan pesan jelas.

Alamat semua struktur dihitung dari header, tidak ada yang di-hardcode,
supaya skrip ini tetap jalan untuk image lain.
"""
import argparse
import hashlib
import lzma
import os
import struct
import subprocess
import sys
import tempfile
import uuid
import zlib

FvImageGuid = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
FV_IMAGE_GUID = FvImageGuid
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
ACPI_GUID = "7e374e25-8e01-4fee-87f2-390c23c606cd"
DSDT_SECTION = 0x19

#
# WAJIB LzmaCompress bawaan EDK2, BUKAN modul lzma Python.
# liblzma selalu menulis "end marker" pada stream LZMA1; LzmaDecode EDK2
# dipanggil dengan LZMA_FINISH_END dan menolak stream semacam itu
# (SZ_ERROR_DATA). Akibatnya DecompressFirstFv -> FfsProcessFvFile gagal
# dengan "Status = Not Found" dan DXE core tidak pernah diload: layar berhenti
# sebelum logo Windows. Ini sudah pernah terjadi dan terdokumentasi; sempat
# terulang di versi pertama skrip ini.
LZMACOMP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                        "full", "work", "edk2-msm", "Common", "edk2",
                        "BaseTools", "Source", "C", "bin", "LzmaCompress.exe")


def align4(b):
    return bytes(b) + b"\x00" * ((-len(b)) % 4)


def make_section(kind, payload):
    n = len(payload) + 4
    assert n < (1 << 24), "section terlalu besar"
    return bytes([n & 255, (n >> 8) & 255, (n >> 16) & 255, kind]) + align4(payload)


def fvh(d):
    p = d.find(b"_FVH")
    assert p >= 8, "tidak ada FV header"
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
    h[16] = 0
    h[16] = (-(sum(h) - h[23] - h[17])) & 255
    d[off:off + 24] = h
    assert (sum(d[off:off + 24]) - h[23] - h[17]) & 255 == 0


def split_sections(body):
    out, p = [], 0
    while p + 4 <= len(body):
        sz = struct.unpack_from("<I", body, p)[0] & 0xFFFFFF
        if sz < 4 or p + sz > len(body):
            break
        stride = (sz + 3) & ~3
        out.append((p, min(p + stride, len(body)), body[p + 3], bytes(body[p:p + stride])))
        p += stride
    return out


def lzma_filters(**kw):
    f = {"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24, "lc": 3, "lp": 0,
         "pb": 2, "mode": lzma.MODE_NORMAL, "nice_len": 273, "mf": lzma.MF_BT4,
         "depth": 0}
    f.update(kw)
    return [f]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--dsdt", required=True, help="DSDT.aml pengganti")
    ap.add_argument("--allow-shrink-only", action="store_true", default=True)
    a = ap.parse_args()

    work = tempfile.mkdtemp(prefix="dsdt-")
    if not os.path.exists(LZMACOMP):
        raise SystemExit("LzmaCompress.exe tidak ada: " + LZMACOMP)

    raw = bytearray(open(a.src, "rb").read())
    assert raw[:8] == b"ANDROID!", "bukan boot.img"
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    rsize = struct.unpack_from("<I", raw, 16)[0]

    zs = zlib.decompressobj(31)
    payload = zs.decompress(bytes(raw[page:page + ksize])) + zs.flush()
    trailer = zs.unused_data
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
    assert lzinfo, "FV_IMAGE ber-LZMA tidak ketemu"
    fv_ffs_off, fv_ffs_size, body_off, fv_sec, lstart, budget = lzinfo

    usize = struct.unpack_from("<Q", fd, lstart + 5)[0]
    fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
                   .decompress(bytes(fd[lstart:lstart + budget]), max_length=usize))
    mb = fvh(fv)
    ml = struct.unpack_from("<Q", fv, mb + 0x20)[0]

    print("src          : %s (%d byte)" % (a.src, len(raw)))
    print("FVMAIN       : @0x%x len 0x%x, usize 0x%x" % (mb, ml, usize))
    print("budget LZMA  : 0x%x (%d byte)" % (budget, budget))

    acpi = [e for e in iter_ffs(fv, mb, ml) if e[1] == ACPI_GUID]
    assert len(acpi) == 1, "ACPI FFS harus tepat satu"
    ao, ag, at, asize = acpi[0]

    abody = bytes(fv[ao + 24:ao + asize])
    secs = split_sections(abody)
    dsel = [s for s in secs if s[2] == DSDT_SECTION and s[3][4:8] == b"DSDT"]
    assert len(dsel) == 1, "section DSDT harus tepat satu"
    s0, s1, _, sraw = dsel[0]
    old_dsdt = sraw[4:4 + struct.unpack_from("<I", sraw, 8)[0]]

    new = bytearray(open(a.dsdt, "rb").read())
    assert new[:4] == b"DSDT", "pengganti bukan DSDT"
    struct.pack_into("<I", new, 4, len(new))
    new[9] = 0
    new[9] = (-sum(new)) & 255
    assert (sum(new) & 255) == 0, "checksum DSDT baru"
    new = bytes(new)

    print("DSDT         : %d -> %d byte (%+d)" % (len(old_dsdt), len(new), len(new) - len(old_dsdt)))

    new_sec = make_section(DSDT_SECTION, new)
    new_body = bytearray()
    for start, end, kind, rawsec in secs:
        new_body += new_sec if start == s0 else rawsec

    delta = len(new_body) - len(abody)
    print("DSDT section : %d -> %d byte (delta body FFS %+d)" % (len(new_sec), len(new_sec), delta))
    if delta > 0:
        print("   DSDT baru lebih besar dari section lama; akan diisi ke FFS")
        room = ml - (ao + asize)
        if delta > room:
            raise SystemExit(
                "BERHENTI: FFS baru butuh %d byte, FV cuma punya %d byte sisa.\n"
                "Menumbuhkan FV merusak pemetaan memori (ConvertPages).\n"
                "Perkecil DSDT-nya." % (delta, room))

    # Tulis section baru. PENTING: FV TIDAK BOLEH diperpendek.
    # Ujung FV bukan padding kosong - di sana masih ada FFS sungguhan
    # (60 FFS berakhir 0x1BA969C dan FV berakhir 0x1BA96A8). Memotong FV
    # menghapus 6 FFS dan merusak header FFS lain, dan itu membuat boot gagal.
    # Jadi: ukuran FFS tetap, sisa section diisi 0x00 (padding FFS yang sah,
    # lebih murah dikompres daripada 0xFF).
    new_body_full = bytes(new_body)
    pad_len = (asize - 24) - len(new_body_full)
    assert pad_len >= 0, "body DSDT lebih besar dari FFS"
    fv[ao + 24:ao + asize] = new_body_full + b"\x00" * pad_len
    fix_ffs_checksum(fv, ao)
    fix_fv_header(fv, mb, ml)
    print("ACPI FFS     : 0x%x (ukuran tetap, padding %d byte NUL)" % (asize, pad_len))
    print("FFS checksum : OK")
    print("FVMAIN       : %d byte (tidak dipotong)" % len(fv))

    # HANYA d24. Dictionary size HARUS sama dengan blob asli (16 MB), karena
    # LzmaDecode dipanggil dengan output buffer sebesar usize: jendela 32 MB
    # (d25/d26) membolehkan encoder merujuk data yang belum didekode, dan
    # decoder firmware gagal -> DecompressFirstFv EFI_NOT_FOUND -> macet
    # sebelum logo Windows. Ini sudah terbukti pada build sebelumnya.
    trials = [("d24 a1", ["-a", "1", "d", "24"])]
    data = bytes(fv)
    raw_path = os.path.join(work, "fv.bin")
    open(raw_path, "wb").write(data)

    best = None
    for label, opts in trials:
        out = os.path.join(work, "fv-%s.lzma" % label.replace(" ", ""))
        if os.path.exists(out):
            os.remove(out)
        r = subprocess.run([LZMACOMP] + opts + ["-e", "-o", out, raw_path],
                           capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(out):
            print("   %-10s gagal (%s)" % (label, (r.stderr or r.stdout).strip()[:60]))
            continue
        comp = open(out, "rb").read()
        ok = len(comp) <= budget
        print("   %-10s %8d  %s" % (label, len(comp), "MUAT" if ok else "lebih %d" % (len(comp) - budget)))
        if ok and (best is None or len(comp) < best[1]):
            best = (label, len(comp), comp)

    if best is None:
        raise SystemExit("BERHENTI: tidak ada setelan LzmaCompress yang muat di budget %d." % budget)

    label, n, comp = best
    print("LZMA dipakai : %s -> %d (sisa %d byte)" % (label, n, budget - n))

    # Verifikasi format EDK2: header 13 byte, ukuran asli benar, dan stream
    # didekode ulang oleh LzmaCompress sendiri (decoder yang sama dengan firmware).
    usize_chk = struct.unpack_from("<Q", comp, 5)[0]
    if usize_chk != len(fv):
        raise SystemExit("usize LZMA salah: %d != %d" % (usize_chk, len(fv)))
    if comp[13] != 0:
        raise SystemExit("stream LZMA tidak diawali 0x00 (bukan format EDK2)")
    chk = os.path.join(work, "fv-check.bin")
    if os.path.exists(chk):
        os.remove(chk)
    subprocess.check_call([LZMACOMP, "-d", "-o", chk, os.path.join(work, "fv-%s.lzma" % label.replace(" ", ""))],
                          stdout=subprocess.DEVNULL)
    if open(chk, "rb").read() != data:
        raise SystemExit("round-trip LZMA EDK2 gagal")
    print("LZMA check   : round-trip EDK2 OK, usize %d, byte[13]=0" % usize_chk)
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
    print()
    print("hasil        : %s (%d byte)" % (a.out, len(outbuf)))
    print("os_version   : 0x%x" % struct.unpack_from("<I", outbuf, 0x28)[0])
    print("sha256       : %s" % hashlib.sha256(outbuf).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
