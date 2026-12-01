#!/usr/bin/env python3
"""
read-service.py - daftar service driver (kernel) beserta Start/Type/ImagePath,
difokuskan pada yang berkaitan dengan USB, plus cek apakah filenya ada.

Kenapa perlu: kalau device USB tidak muncul di `Enum`, langkah berikutnya
adalah memastikan apakah **driver**-nya terdaftar dan bisa dimuat. Service
dengan Start=0 (boot) / 1 (system) yang file-nya hilang adalah penyebab
umum device tidak muncul.

Arti Start:
    0  Boot    - dimuat oleh kernel saat boot
    1  System  - dimuat saat inisialisasi
    2  Auto    - dimuat oleh SCM
    3  Demand  - dimuat saat dibutuhkan (PnP)
    4  Disabled

Arti Type (yang relevan): 1 = kernel driver, 2 = file system driver.

Pakai:
    python 14-driver-build/read-service.py SYSTEM
    python 14-driver-build/read-service.py SYSTEM --grep usb
    python 14-driver-build/read-service.py SYSTEM --drivers-dir "A:\\Windows\\System32\\drivers"
"""

import argparse
import os
import struct
import sys
from importlib.machinery import SourceFileLoader

_here = os.path.dirname(os.path.abspath(__file__))
_m = SourceFileLoader(
    "check_hive_offline",
    os.path.join(_here, "..", "12-win-drivers", "check-hive-offline.py")
).load_module()
Hive = _m.Hive

START = {0: "Boot", 1: "System", 2: "Auto", 3: "Demand", 4: "Disabled"}

# service yang berkaitan dengan USB pada platform Qualcomm / Windows ARM
USB_SVC = (
    "usbxhci", "usbhub3", "usbhub", "usbccgp", "usbport", "usbehci",
    "usbohci", "usbuhci", "usbprint", "usbvideo", "usbaudio", "usbccid",
    "usbscan", "usbstor", "uas", "qcusb", "qcusbc", "qcxhci", "qcpep",
    "qcusbhub", "xhci", "dwcusb", "usbd", "usbdrv", "usbdefaults",
    "usbncmfn", "usbnet", "mtp", "wudfUsbccidDriver",
)


def dword(v):
    raw = v[2]
    return struct.unpack_from("<I", raw[:4])[0] if len(raw) >= 4 else None


def sstr(v):
    return v[2].decode("utf-16-le", "replace").split("\x00")[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hive")
    ap.add_argument("--grep", default="usb",
                    help="filter nama service (default 'usb'; pakai '*' untuk semua)")
    ap.add_argument("--drivers-dir", default=None,
                    help="folder drivers untuk cek keberadaan file, mis. 'A:\\Windows\\System32\\drivers'")
    ap.add_argument("--all-start", action="store_true",
                    help="tampilkan semua Start 0..3, bukan hanya yang punya Start kecil")
    args = ap.parse_args()

    h = Hive(args.hive)

    sel = h.find("Select")
    current = 1
    if sel is not None:
        sv = h.values(sel)
        if "current" in sv:
            current = struct.unpack_from("<I", sv["current"][2][:4])[0]

    svc = h.find("ControlSet%03d\\Services" % current)
    if svc is None:
        print("ERROR: ControlSet%03d\\Services tidak ada" % current)
        return 2

    kids = h.children(svc)
    print("ControlSet%03d\\Services: %d service" % (current, len(kids)))
    print()

    needle = None if args.grep == "*" else args.grep.lower()

    rows = []
    for name, off in kids.items():
        if needle and needle not in name:
            continue
        v = h.values(off)
        start = dword(v["start"]) if "start" in v else None
        stype = dword(v["type"]) if "type" in v else None
        img = sstr(v["imagepath"]) if "imagepath" in v else ""
        desc = sstr(v["displayname"]) if "displayname" in v else ""

        # StartOverride menimpa Start
        so = h.find("ControlSet%03d\\Services\\%s\\StartOverride" % (current, name))
        override = None
        if so is not None:
            sov = h.values(so)
            if "0" in sov:
                override = dword(sov["0"])

        exists = None
        if args.drivers_dir and img:
            base = os.path.basename(img.replace("\\", "/"))
            exists = os.path.exists(os.path.join(args.drivers_dir, base))

        rows.append((name, start, stype, override, img, desc, exists))

    rows.sort(key=lambda r: (r[1] if r[1] is not None else 9, r[0]))

    print("%-22s %-8s %-7s %-8s %-9s %s"
          % ("service", "Start", "Type", "Override", "file?", "ImagePath"))
    print("-" * 110)
    for name, start, stype, override, img, desc, exists in rows:
        st = START.get(start, str(start))
        ov = "-" if override is None else START.get(override, str(override))
        ex = "-" if exists is None else ("ADA" if exists else "HILANG")
        print("%-22s %-8s %-7s %-8s %-9s %s" % (name, st, stype, ov, ex, img))

    print()
    if not rows:
        print("Tidak ada service yang cocok dengan %r." % args.grep)
        print("Artinya driver USB memang tidak terdaftar di Windows ini.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
