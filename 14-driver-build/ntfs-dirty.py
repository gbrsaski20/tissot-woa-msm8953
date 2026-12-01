#!/usr/bin/env python3
"""
ntfs-dirty.py - baca/ubah flag "dirty" NTFS pada partisi Windows di device,
lewat adb (TWRP), tanpa ntfs-3g dan tanpa reg.exe.

Kenapa perlu
------------
TWRP di device ini hanya punya driver NTFS kernel. Driver itu menolak mount
read-write kalau $LogFile tidak bersih:

    ntfs: load_system_files(): $LogFile is not clean. Mounting read-only.

Akibatnya kita tidak bisa menaruh file ke C:\\Windows\\System32\\drivers.
ntfs-3g ada di /data/libtwrp tapi selalu segfault di recovery ini, jadi
tidak bisa dipakai.

Yang dilakukan script ini persis sama dengan `ntfsfix`: membersihkan bit
VOLUME_DIRTY pada atribut $VOLUME_INFORMATION di MFT record 3. Setelah itu
driver kernel mau mount rw.

Sengaja TIDAK memakai operasi tulis pada seluruh volume. Yang ditulis hanya
2 byte di dalam satu MFT record, dan hanya kalau semua pemeriksaan lolos:
  - signature record harus "FILE"
  - nomor record di header harus 3
  - atribut 0x70 harus ketemu dan resident
Kalau salah satu gagal, script berhenti tanpa menulis apa pun.

Pemakaian
---------
    python ntfs-dirty.py show
    python ntfs-dirty.py clear
    python ntfs-dirty.py set

    # opsional
    --dev /dev/block/by-name/win
"""

import argparse
import base64
import struct
import subprocess
import sys

ADB = "adb"
DEFAULT_DEV = "/dev/block/by-name/win"

VOLUME_INFORMATION = 0x70
ATTR_END = 0xFFFFFFFF
VOLUME_DIRTY = 0x0001


def sh(cmd, binary=False):
    p = subprocess.run([ADB, "shell", cmd], stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError("adb shell gagal (rc=%d): %s\n%s"
                           % (p.returncode, cmd, p.stderr.decode("utf-8", "replace")))
    return p.stdout if binary else p.stdout.decode("utf-8", "replace")


def read_bytes(dev, offset, size):
    """baca `size` byte di `offset` byte partisi, lewat base64 (aman dari PTY)"""
    out = sh("dd if=%s bs=1 skip=%d count=%d 2>/dev/null | base64 | tr -d '\\n'"
             % (dev, offset, size))
    return base64.b64decode(out.strip())


def write_bytes(dev, offset, data):
    b64 = base64.b64encode(data).decode()
    sh("printf '%%s' '%s' | base64 -d | dd of=%s bs=1 seek=%d conv=notrunc 2>/dev/null"
       % (b64, dev, offset))


def parse_bpb(boot):
    if boot[3:11] != b"NTFS    ":
        raise RuntimeError("bukan NTFS (OEM=%r)" % boot[3:11])
    bps = struct.unpack_from("<H", boot, 0x0B)[0]
    spc = boot[0x0D]
    mft_lcn = struct.unpack_from("<Q", boot, 0x30)[0]
    cpr = struct.unpack_from("<b", boot, 0x40)[0]
    cluster = bps * spc
    rec_size = (1 << (-cpr)) if cpr < 0 else (cpr * cluster)
    return {
        "bytes_per_sector": bps,
        "sectors_per_cluster": spc,
        "cluster_size": cluster,
        "mft_lcn": mft_lcn,
        "mft_offset": mft_lcn * cluster,
        "record_size": rec_size,
    }


def find_volume_info(rec):
    if rec[:4] != b"FILE":
        raise RuntimeError("record bukan FILE (sig=%r)" % rec[:4])
    rec_no = struct.unpack_from("<I", rec, 0x2C)[0]
    if rec_no != 3:
        raise RuntimeError("nomor record %d, harusnya 3 ($Volume)" % rec_no)

    off = struct.unpack_from("<H", rec, 0x14)[0]
    while off + 4 <= len(rec):
        atype = struct.unpack_from("<I", rec, off)[0]
        if atype == ATTR_END or atype == 0:
            break
        alen = struct.unpack_from("<I", rec, off + 4)[0]
        if alen < 0x18 or off + alen > len(rec):
            break
        if atype == VOLUME_INFORMATION:
            non_res = rec[off + 0x08]
            if non_res:
                raise RuntimeError("$VOLUME_INFORMATION non-resident, tidak didukung")
            vlen = struct.unpack_from("<I", rec, off + 0x10)[0]
            voff = struct.unpack_from("<H", rec, off + 0x14)[0]
            if vlen < 12:
                raise RuntimeError("panjang $VOLUME_INFORMATION aneh: %d" % vlen)
            return off + voff + 10          # offset field flags (u16)
        off += alen

    raise RuntimeError("atribut $VOLUME_INFORMATION (0x70) tidak ditemukan")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["show", "clear", "set"])
    ap.add_argument("--dev", default=DEFAULT_DEV)
    args = ap.parse_args()

    boot = read_bytes(args.dev, 0, 512)
    info = parse_bpb(boot)
    print("cluster      : %d byte" % info["cluster_size"])
    print("mft offset   : 0x%X" % info["mft_offset"])
    print("record size  : %d byte" % info["record_size"])

    rec_off = info["mft_offset"] + 3 * info["record_size"]
    rec = read_bytes(args.dev, rec_off, info["record_size"])
    flags_off = find_volume_info(rec)

    flags = struct.unpack_from("<H", rec, flags_off)[0]
    print("record 3 off : 0x%X" % rec_off)
    print("flags offset : 0x%X (di dalam record)" % flags_off)
    print("flags        : 0x%04X  dirty=%s"
          % (flags, "YA" if flags & VOLUME_DIRTY else "tidak"))

    if args.action == "show":
        return 0

    want = (flags & ~VOLUME_DIRTY) if args.action == "clear" else (flags | VOLUME_DIRTY)
    if want == flags:
        print("tidak ada perubahan")
        return 0

    rec2 = bytearray(rec)
    struct.pack_into("<H", rec2, flags_off, want)

    write_bytes(args.dev, rec_off, bytes(rec2))

    # verifikasi: baca ulang
    rec3 = read_bytes(args.dev, rec_off, info["record_size"])
    got = struct.unpack_from("<H", rec3, flags_off)[0]
    ok = (got == want) and rec3[:4] == b"FILE"
    print("tulis ulang  : flags 0x%04X  %s" % (got, "OK" if ok else "GAGAL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
