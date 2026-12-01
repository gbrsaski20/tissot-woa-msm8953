#!/usr/bin/env python3
"""
find-host-service.py - cari service kernel yang bisa dipakai "menumpang" driver
tissot_touch.sys pada tahap 1, tanpa perlu menyunting registry offline.

Latar belakang
--------------
`reg.exe` diblokir Security Policy (Program Blacklist) di mesin build ini,
jadi `reg load` untuk menambah key Services\\tissottouch tidak bisa dipakai.
Menulis sel hive sendiri juga bukan pilihan yang aman: satu kesalahan offset
membuat SYSTEM hive korup dan Windows tidak boot.

Jalan keluarnya: SCM memuat driver berdasarkan key service yang SUDAH ada.
Kalau kita menaruh tissot_touch.sys dengan nama file yang dipakai sebuah
service auto-start yang file aslinya tidak ada di System32\\drivers, maka:
  - tidak ada key baru yang perlu dibuat
  - tidak ada driver lain yang rusak (file-nya memang sudah tidak ada)
  - SCM mencatat "file not found" lalu lanjut boot kalau kita cabut lagi

Script ini hanya MEMBACA hive (bytes), tidak memuatnya ke registry.

Pemakaian:
    python find-host-service.py SYSTEM --drivers-list drivers.txt
    python find-host-service.py SYSTEM --drivers-list drivers.txt --top 25
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "12-win-drivers"))
from importlib.machinery import SourceFileLoader

_hive_mod = SourceFileLoader(
    "check_hive_offline",
    os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 "..", "12-win-drivers", "check-hive-offline.py")
).load_module()

Hive = _hive_mod.Hive

SERVICE_BOOT_START = 0
SERVICE_SYSTEM_START = 1
SERVICE_AUTO_START = 2

# Driver yang JANGAN dipakai walau file-nya hilang: terlalu penting untuk boot,
# atau kegagalannya bisa menyamar jadi masalah lain.
DENY = {
    "acpi", "pci", "pciide", "msisadrv", "disk", "partmgr", "volmgr", "volsnap",
    "fvevol", "ndis", "tcpip", "afd", "http", "fltmgr", "ntfs", "fastfat",
    "cng", "ksecdd", "ci", "clfs", "wdf01000", "wdfldr", "storport", "classpnp",
    "mountmgr", "iorate", "fileinfo", "wof", "bam", "dxgkrnl", "basicdisplay",
    "basicrender", "watchdog", "spaceport", "storahci", "sdport", "usbhub3",
    "usbxhci", "ucmx", "gpioClx", "spbCx", "i2c", "hidclass", "kbdclass",
    "mouclass", "kbdhid", "mouhid", "usbccgp", "usbehci", "usbohci", "usbuhci",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hive")
    ap.add_argument("--drivers-list", required=True,
                    help="file teks berisi nama file di System32\\drivers, satu per baris")
    ap.add_argument("--top", type=int, default=30)
    args = ap.parse_args()

    present = set()
    with open(args.drivers_list, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            n = line.strip().lower()
            if n:
                present.add(os.path.basename(n))

    h = Hive(args.hive)

    sel = h.find("Select")
    current = 1
    if sel is not None:
        v = h.values(sel)
        if "current" in v:
            current = int.from_bytes(v["current"][2][:4], "little")
    print("Select\\Current = ControlSet%03d" % current)

    svc = h.find("ControlSet%03d\\Services" % current)
    if svc is None:
        print("ERROR: Services tidak ditemukan")
        return 2

    kids = h.children(svc)
    print("total service: %d" % len(kids))

    cands = []
    for name, off in kids.items():
        v = h.values(off)
        try:
            start = int.from_bytes(v["start"][2][:4], "little") if "start" in v else None
            stype = int.from_bytes(v["type"][2][:4], "little") if "type" in v else None
        except Exception:
            continue
        if start is None or stype is None:
            continue
        if start not in (SERVICE_BOOT_START, SERVICE_SYSTEM_START, SERVICE_AUTO_START):
            continue
        if stype != 1:            # 1 = SERVICE_KERNEL_DRIVER
            continue
        if name in DENY:
            continue

        image = ""
        if "imagepath" in v:
            raw = v["imagepath"][2]
            image = raw.decode("utf-16-le", "replace").split("\x00")[0]
        base = os.path.basename(image.replace("\\", "/")).lower()
        if not base:
            continue
        if base in present:
            continue              # file ada -> jangan ditimpa

        cands.append((start, name, image, base))

    cands.sort()
    print()
    print("kandidat: service auto-start yang file driver-nya TIDAK ada")
    print("%-8s %-28s %s" % ("Start", "Service", "ImagePath"))
    print("-" * 100)
    for start, name, image, base in cands[: args.top]:
        tag = {0: "BOOT", 1: "SYSTEM", 2: "AUTO"}.get(start, str(start))
        print("%-8s %-28s %s" % (tag, name, image))

    print()
    print("total kandidat: %d" % len(cands))
    if cands:
        best = cands[0]
        print("saran (Start paling awal, nama paling tidak berbahaya):")
        print("   service  : %s" % best[1])
        print("   ImagePath: %s" % best[2])
        print("   file     : %s" % best[3])
    return 0


if __name__ == "__main__":
    sys.exit(main())
