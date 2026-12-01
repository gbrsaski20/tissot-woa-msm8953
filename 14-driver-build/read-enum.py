#!/usr/bin/env python3
"""
read-enum.py - "Device Manager" tanpa membuka Device Manager.

Membaca SYSTEM hive offline dan menampilkan isi `Enum`, yaitu persis apa
yang ditampilkan Device Manager: device apa yang dikenali PnP, driver apa
yang mengikatnya, dan problem code-nya.

Kenapa ini penting: di tissot layarnya tidak bisa disentuh (touch belum
jalan), jadi Device Manager tidak bisa dibuka. Tapi semua datanya ada di
registry, dan registry bisa dibaca dari PC lewat TWRP + mass storage.

Struktur yang dibaca:

    Enum\\ACPI\\<InstanceId>\\<instance>\\DeviceDesc / Service / Driver
    Enum\\ACPI\\<InstanceId>\\<instance>\\Problem   (kalau ada masalah)

Kode Problem yang perlu diingat:
      0  berfungsi normal
     10  device tidak bisa start (driver gagal load / resource bentrok)
     18  driver harus diinstal ulang
     28  driver belum terinstal (belum ada yang cocok)
     43  driver melaporkan kegagalan

Pakai:
    python 14-driver-build/read-enum.py SYSTEM
    python 14-driver-build/read-enum.py SYSTEM --grep PNP0D10
    python 14-driver-build/read-enum.py SYSTEM --class usb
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

PROBLEM = {
    0: "OK",
    1: "tidak dikonfigurasi",
    3: "driver rusak",
    10: "TIDAK BISA START",
    12: "tidak cukup resource",
    18: "perlu install ulang",
    19: "gagal enumerasi",
    22: "nonaktif",
    24: "device tidak ada",
    28: "driver BELUM terinstal",
    31: "tidak bisa load driver",
    43: "driver lapor GAGAL",
    45: "dilepas",
}

# driver service yang relevan untuk USB
USB_HINTS = ("usbxhci", "usbhub3", "usbccgp", "usbhub", "qcpep", "usbport",
             "usbxhci", "xhci", "qcusbc", "qcxhci", "usbdev", "usbvideo")


def val_str(v):
    """Ambil string dari tuple value hive, buang terminasi."""
    return v[2].decode("utf-16-le", "replace").split("\x00")[0]


def val_dword(v):
    raw = v[2]
    if len(raw) >= 4:
        return struct.unpack_from("<I", raw)[0]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hive")
    ap.add_argument("--grep", default=None,
                    help="hanya tampilkan InstanceId yang mengandung teks ini")
    ap.add_argument("--class", dest="klass", default=None,
                    help="filter kelas: usb | acpi | all (default all)")
    ap.add_argument("--all-props", action="store_true",
                    help="tampilkan semua properti tiap device")
    args = ap.parse_args()

    h = Hive(args.hive)

    # Enum bukan di root hive: letaknya di ControlSet00X\Enum
    # (HKLM\SYSTEM\CurrentControlSet\Enum). Ambil Current dari Select.
    sel = h.find("Select")
    current = 1
    if sel is not None:
        sv = h.values(sel)
        if "current" in sv:
            current = struct.unpack_from("<I", sv["current"][2][:4])[0]

    enum = h.find("ControlSet%03d\\Enum" % current)
    if enum is None:
        print("ERROR: tidak ada ControlSet%03d\\Enum di hive ini" % current)
        return 2
    print("membaca ControlSet%03d\\Enum" % current)

    bus_keys = h.children(enum)
    print("bus di Enum: %s" % ", ".join(sorted(bus_keys.keys())))
    print()

    total = 0
    shown = 0

    for bus in sorted(bus_keys):
        if args.klass and args.klass != "all" and bus != args.klass:
            continue

        bus_off = bus_keys[bus]
        for inst_name, inst_off in sorted(h.children(bus_off).items()):
            total += 1

            if args.grep and args.grep.lower() not in inst_name.lower():
                continue

            # pilih instance pertama (biasanya "1")
            subs = h.children(inst_off)
            if not subs:
                continue
            sub_name = sorted(subs)[0]
            sub_off = subs[sub_name]
            props = h.values(sub_off)

            desc = val_str(props["devicedesc"]) if "devicedesc" in props else ""
            svc = val_str(props["service"]) if "service" in props else ""
            drv = val_str(props["driver"]) if "driver" in props else ""
            prob = val_dword(props["problem"]) if "problem" in props else 0

            flag = ""
            if prob:
                flag = "  [Problem %d: %s]" % (prob, PROBLEM.get(prob, "?"))

            if not args.grep and args.klass == "all" and bus != "ACPI":
                # ringkas: hanya device yang punya Service atau Problem
                if not svc and not prob:
                    continue

            print("%-6s %-32s" % (bus.upper(), inst_name))
            if desc:
                print("       desc    : %s" % desc)
            if svc:
                print("       service : %s" % svc)
            if drv:
                print("       driver  : %s" % drv)
            print("       problem : %d %s" % (prob, PROBLEM.get(prob, "")))
            if args.all_props:
                for k in sorted(props):
                    if k in ("devicedesc", "service", "driver", "problem"):
                        continue
                    n, t, raw = props[k]
                    if t == 4:
                        print("       %-8s: %d" % (n, val_dword((n, t, raw))))
                    elif t in (1, 2):
                        print("       %-8s: %s" % (n, val_str((n, t, raw))))
            print()
            shown += 1

    print("total %d device di Enum, %d ditampilkan" % (total, shown))

    if args.grep:
        if shown == 0:
            print()
            print("TIDAK DITEMUKAN. Artinya ACPI/PNP belum membuat device ini,")
            print("jadi node DSDT-nya belum diterima Windows.")
        return 0

    # ringkasan USB
    print()
    print("=" * 60)
    print("ringkasan device USB")
    print("=" * 60)
    found_any = False
    for bus in sorted(bus_keys):
        for inst_name, inst_off in sorted(h.children(bus_keys[bus]).items()):
            subs = h.children(inst_off)
            if not subs:
                continue
            sub_off = subs[sorted(subs)[0]]
            props = h.values(sub_off)
            svc = val_str(props["service"]) if "service" in props else ""
            desc = val_str(props["devicedesc"]) if "devicedesc" in props else ""
            blob = (inst_name + " " + svc + " " + desc).lower()
            if any(k in blob for k in USB_HINTS):
                prob = val_dword(props["problem"]) if "problem" in props else 0
                print("  %-6s %-30s svc=%-14s prob=%d" %
                      (bus.upper(), inst_name, svc or "-", prob))
                found_any = True
    if not found_any:
        print("  (tidak ada device USB sama sekali)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
