#!/usr/bin/env python
"""
inject-usb-proven.py - tanam TissotUsbDxe baru ke firmware yang SUDAH terbukti boot.

Kenapa begini
-------------
Build penuh dari nol (`build.sh`) menghasilkan FVMAIN 6.2 MB tanpa rootfs
SimpleInit. Image hasilnya tidak pernah sampai ke layar UEFI. Firmware yang
benar-benar boot di HP ini adalah FVMAIN 29 MB (dengan rootfs) yang dipakai
oleh image keyfix*.

Jadi: ambil image yang terbukti boot, buka FVMAIN_COMPACT -> LZMA -> FVMAIN,
ganti HANYA payload PE32 milik TissotUsbDxe (ukurannya tetap 32768 byte),
lalu bungkus ulang. Semua byte lain tidak berubah.

Yang juga diperbaiki: os_version di header boot image diset 0. Semua 70+ image
yang pernah boot punya os_version 0; image build baru memakai 0x1e000197
(Android 15 / 2025-07) dan ditolak ABL (kembali ke fastboot).

Pakai:
  python 02-scripts/inject-usb-proven.py \
      --base  <boot.img yang terbukti boot> \
      --driver <TissotUsbDxe.efi baru> \
      -o <boot-tissot-vbus.img>
"""

import argparse
import lzma
import os
import struct
import subprocess
import sys
import zlib

PAGE = 2048
FV_SIZE = 0x02000000
LZMA_GUID = bytes.fromhex("98584eee143959429d6edc7bd79403cf")
LZMA_HEADER = 13  # props(5) + uncompressed size(8)
# FILE_GUID TissotUsbDxe (lihat TissotUsbDxe.inf), urutan byte FFS = little-endian
DRIVER_GUID = bytes.fromhex("417a9e3d286b0c4f8d1759a2c4e6b8f3")


def ffs_header_checksum(header: bytearray) -> int:
    """
    Hitung nilai yang harus ditulis di IntegrityCheck.Checksum.Header (byte 16)
    supaya jumlah 8-bit seluruh header == 0.

    Ini persis CalculateHeaderChecksum() di
    Common/edk2/EmbeddedPkg/Library/PrePiLib/FwVol.c: jumlah semua byte header
    (8-bit, bukan 16-bit), dikurangi byte State (23) dan dikurangi
    IntegrityCheck.Checksum.File (17). PrePiLib memanggilnya dan kalau hasilnya
    != 0 -> ASSERT(FALSE) di FwVol.c(222) -> EFI_NOT_FOUND -> DecompressFirstFv
    gagal -> DXE core tidak pernah diload.
    """
    h = bytearray(header)
    h[16] = 0
    s = 0
    for b in h:
        s = (s + b) & 0xFF
    s = (s - h[23]) & 0xFF          # State tidak dihitung
    s = (s - h[17]) & 0xFF          # Checksum.File tidak dihitung
    return (-s) & 0xFF


def ffs_header_sum(header: bytearray) -> int:
    """Nilai CalculateHeaderChecksum(); harus 0."""
    s = 0
    for b in header:
        s = (s + b) & 0xFF
    s = (s - header[23]) & 0xFF
    s = (s - header[17]) & 0xFF
    return s


def checksum16(header: bytearray) -> int:
    """Tidak dipakai lagi (dulu salah rumus: 16-bit, padahal PrePiLib 8-bit)."""
    h = bytearray(header)
    h[16:18] = b"\x00\x00"
    h[23] = 0x07
    total = 0
    for i in range(0, len(h), 2):
        total += h[i] | (h[i + 1] << 8)
    total = (total & 0xFFFF) + (total >> 16)
    return (~total + 1) & 0xFFFF


def parse_bootimg(path):
    d = open(path, "rb").read()
    if d[:8] != b"ANDROID!":
        sys.exit("bukan boot image Android: " + path)
    ks, ka, rs, ra, ss, sa, tags, page, hv, osver = struct.unpack_from("<10I", d, 8)
    if hv != 0:
        sys.exit("header_version %d tidak didukung skrip ini" % hv)
    return d, ks, rs, ss, page, osver


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="boot.img yang terbukti boot")
    ap.add_argument("--driver", required=True, help="TissotUsbDxe.efi hasil build")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--workdir", default=None, help="folder untuk artefak antara")
    args = ap.parse_args()

    work = args.workdir or os.path.dirname(os.path.abspath(args.out))
    os.makedirs(work, exist_ok=True)

    d, ks, rs, ss, page, osver = parse_bootimg(args.base)
    print("base      : %s (%d byte, os_version 0x%x)" % (args.base, len(d), osver))

    # ---------------------------------------------------------------- kernel
    gz = d[page:page + ks]
    dec = zlib.decompressobj(16 + zlib.MAX_WBITS)
    body = dec.decompress(gz)
    tail = dec.unused_data                      # dtb setelah stream gzip
    print("kernel gz : %d -> %d byte (+%d dtb)" % (ks, len(body), len(tail)))
    bootshim, fd = body[:144], body[144:]
    if fd[40:44] != b"_FVH":
        sys.exit("FD tidak diawali FV")

    # --------------------------------------------------- FFS yang berisi LZMA
    ffs2 = None
    for off in range(0x48, 0x40000, 8):
        if fd[off + 23] != 0xF8:
            continue
        typ = fd[off + 18]
        size = int.from_bytes(fd[off + 20:off + 23], "little")
        if typ != 0x0B or not (24 < size < FV_SIZE):
            continue
        s = off + 24
        if fd[s + 3] == 0x02 and fd[s + 4:s + 20] == LZMA_GUID:
            ffs2 = (off, size, s)
            break
    if not ffs2:
        sys.exit("FFS berisi section LZMA tidak ditemukan")
    off2, size2, sec = ffs2
    sec_size = int.from_bytes(fd[sec:sec + 3], "little")
    blob = fd[sec + 24:sec + sec_size]
    usize = struct.unpack_from("<Q", blob, 5)[0]
    fvmain = lzma.LZMADecompressor(
        format=lzma.FORMAT_RAW,
        filters=[{"id": lzma.FILTER_LZMA1, "dict_size": struct.unpack_from("<I", blob, 1)[0],
                  "lc": 3, "lp": 0, "pb": 2}],
    ).decompress(blob[LZMA_HEADER:])
    print("FFS2      : @0x%x size 0x%x, LZMA %d -> %d byte" % (off2, size2, len(blob), len(fvmain)))
    if len(fvmain) != usize:
        sys.exit("dekompresi tidak utuh (%d != %d)" % (len(fvmain), usize))

    # ------------------------------------------------------- cari FFS driver
    drv = open(args.driver, "rb").read()
    if drv[:2] != b"MZ":
        sys.exit("driver bukan PE32 (MZ)")
    # Penanda build yang benar: perbaikan APID per-peripheral + laporan layar.
    # Kalau salah satu hilang berarti yang ditanam build lama.
    for marker in (b"SPMI apid chgr=", "apid_ok".encode("utf-16-le")):
        if marker not in drv:
            sys.exit("driver tidak memuat penanda %r - ini build lama" % marker)

    goff = -1
    pos = 0
    while True:
        pos = fvmain.find(DRIVER_GUID, pos)
        if pos < 0:
            break
        if fvmain[pos + 23] == 0xF8 and fvmain[pos + 18] in (0x05, 0x06, 0x07, 0x09):
            goff = pos
            break
        pos += 1
    if goff < 0:
        sys.exit("FFS TissotUsbDxe tidak ditemukan di FVMAIN")
    tsize = int.from_bytes(fvmain[goff + 20:goff + 23], "little")
    target = None
    s = goff + 24
    while s + 4 <= goff + tsize:
        ssz = int.from_bytes(fvmain[s:s + 3], "little")
        if ssz < 4:
            break
        if fvmain[s + 3] == 0x10:                       # EFI_SECTION_PE32
            target = (goff, s, tsize, ssz)
            break
        s = (s + ssz + 3) & ~3
    if not target:
        sys.exit("section PE32 tidak ada di FFS TissotUsbDxe")
    toff, tsec, tsize, tssz = target
    if tssz - 4 != len(drv):
        sys.exit("ukuran PE beda: FVMAIN %d, driver %d" % (tssz - 4, len(drv)))
    print("driver    : FFS @0x%x size 0x%x, PE32 @0x%x (%d byte)"
          % (toff, tsize, tsec, tssz - 4))

    # --------------------------------------------------------------- ganti PE
    fvmain = bytearray(fvmain)
    old = bytes(fvmain[tsec + 4:tsec + 4 + len(drv)])
    fvmain[tsec + 4:tsec + 4 + len(drv)] = drv
    print("PE ditukar: %d byte (identik=%s)" % (len(drv), old == drv))

    # -------------------------------------------------------------- kompresi
    # WAJIB pakai LzmaCompress bawaan EDK2, BUKAN modul lzma Python.
    # liblzma selalu menambahkan "end marker" pada stream LZMA1; LzmaDecode
    # EDK2 dipanggil dengan LZMA_FINISH_END dan menolak stream semacam itu
    # (SZ_ERROR_DATA). Akibatnya FfsProcessFvFile gagal -> "Status = Not Found"
    # -> DXE core tidak pernah diload. LzmaCompress menulis header 13 byte
    # dengan ukuran asli dan tanpa end marker, persis seperti blob aslinya.
    lz = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "full", "work",
                      "edk2-msm", "Common", "edk2", "BaseTools", "Source", "C", "bin",
                      "LzmaCompress.exe")
    if not os.path.exists(lz):
        sys.exit("LzmaCompress.exe tidak ada: " + lz)
    raw_path = os.path.join(work, "fvmain-patched.bin")
    lz_path = os.path.join(work, "fvmain-patched.lzma")
    open(raw_path, "wb").write(bytes(fvmain))
    if os.path.exists(lz_path):
        os.remove(lz_path)
    subprocess.check_call([lz, "-e", "-o", lz_path, raw_path],
                          stdout=subprocess.DEVNULL)
    comp = open(lz_path, "rb").read()

    usize = struct.unpack_from("<Q", comp, 5)[0]
    print("LZMA baru : %d byte (lama %d), props 0x%02x dict 0x%x usize %d"
          % (len(comp), len(blob), comp[0], struct.unpack_from("<I", comp, 1)[0], usize))
    if usize != len(fvmain):
        sys.exit("ukuran LZMA salah: %d != %d" % (usize, len(fvmain)))
    if comp[13] != 0:
        sys.exit("stream LZMA tidak diawali 0x00 (bukan format EDK2)")

    # round-trip dengan decoder EDK2 sendiri: kalau ini lolos, decoder di
    # firmware juga akan lolos (keduanya memakai LzmaDec.c yang sama).
    chk = os.path.join(work, "fvmain-check.bin")
    subprocess.check_call([lz, "-d", "-o", chk, lz_path], stdout=subprocess.DEVNULL)
    if open(chk, "rb").read() != bytes(fvmain):
        sys.exit("round-trip LZMA EDK2 gagal")
    print("LZMA check: round-trip EDK2 OK")

    # ------------------------------------------------- bungkus ulang FFS2 + FD
    fd = bytearray(fd)
    new_sec = (24 + len(comp) + 3) & ~3
    new_ffs = (24 + new_sec + 7) & ~7
    hdr = bytearray(fd[off2:off2 + 24])
    hdr[20:23] = new_ffs.to_bytes(3, "little")
    # Checksum header WAJIB dihitung ulang: PrePiLib menolak file (EFI_NOT_FOUND)
    # kalau jumlah 8-bit header != 0. Nilai lama 0xAA4B hanya valid untuk size lama.
    hdr[16] = ffs_header_checksum(hdr)
    if ffs_header_sum(hdr) != 0:
        sys.exit("checksum header FFS2 tidak valid")
    print("FFS2 baru : size 0x%x (lama 0x%x), checksum header 0x%02x -> jumlah 0"
          % (new_ffs, size2, hdr[16]))

    sec_hdr = bytearray(fd[sec:sec + 24])
    sec_hdr[0:3] = new_sec.to_bytes(3, "little")

    fd[off2:off2 + 24] = hdr
    fd[sec:sec + 24] = sec_hdr
    fd[sec + 24:sec + 24 + len(comp)] = comp
    end = sec + new_sec
    fd[end:end + (FV_SIZE - end)] = b"\xff" * (FV_SIZE - end)
    assert len(fd) == FV_SIZE

    fd_path = os.path.join(work, "MSM8953_UEFI-proven.fd")
    open(fd_path, "wb").write(fd)

    # ---------------------------------------------- verifikasi semua header FFS
    # PrePiLib menolak file mana pun yang jumlah 8-bit header-nya != 0, dan
    # mengembalikan EFI_NOT_FOUND untuk SELURUH pencarian. Jadi setiap header
    # di FV harus lolos, bukan cuma yang kita ubah.
    walk = 0x48
    nfile = 0
    while walk + 24 <= FV_SIZE:
        h = bytearray(fd[walk:walk + 24])
        if h[23] == 0xFF:
            break
        if ffs_header_sum(h) != 0:
            sys.exit("checksum header FFS @0x%x tidak valid" % walk)
        sz = int.from_bytes(h[20:23], "little")
        if sz < 24:
            sys.exit("ukuran FFS @0x%x tidak masuk akal: 0x%x" % (walk, sz))
        print("  FFS @0x%06x type 0x%02x size 0x%06x  checksum OK" % (walk, h[18], sz))
        walk = (walk + sz + 7) & ~7
        nfile += 1
    if nfile < 3:
        sys.exit("hanya %d FFS ditemukan, struktur FV rusak" % nfile)

    # -------------------------------------------------------------- kernel
    raw = bootshim + bytes(fd)
    gz2 = zlib.compress(raw, 9)[2:-4]           # buang zlib header/adler
    gz2 = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x03" + gz2 + struct.pack(
        "<II", zlib.crc32(raw) & 0xFFFFFFFF, len(raw) & 0xFFFFFFFF)
    kernel = gz2 + tail
    kpath = os.path.join(work, "uefi-tissot-kernel-proven")
    open(kpath, "wb").write(kernel)
    print("kernel    : %d byte (gz %d + dtb %d)" % (len(kernel), len(gz2), len(tail)))

    rd = os.path.join(work, "ramdisk1")
    open(rd, "wb").write(b"\x00")

    mk = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                      "full", "work", "edk2-msm", "tools", "mkbootimg.py")
    cmd = [sys.executable, os.path.abspath(mk),
           "--kernel", kpath, "--ramdisk", rd,
           "--base", "0x80000000",
           "--kernel_offset", "0x00008000",
           "--ramdisk_offset", "0x01000000",
           "--tags_offset", "0x00000100",
           "--pagesize", "2048",
           "--header_version", "0",
           "-o", args.out]
    print("mkbootimg :", " ".join(cmd[2:]))
    subprocess.check_call(cmd)

    # ------------------------------------------------------------- verifikasi
    vd, vks, vrs, vss, vpage, vos = parse_bootimg(args.out)
    vbody = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(vd[vpage:vpage + vks])
    vfd = vbody[144:]
    ok_fv = vfd[40:44] == b"_FVH"
    print()
    print("== hasil ==")
    print("  %s : %d byte" % (args.out, len(vd)))
    print("  os_version : 0x%x" % vos)
    print("  FD _FVH    :", ok_fv)
    print("  decompressed: %d (harus %d)" % (len(vbody), 144 + FV_SIZE))
    if vos != 0 or not ok_fv or len(vbody) != 144 + FV_SIZE:
        sys.exit("verifikasi GAGAL")


if __name__ == "__main__":
    main()
