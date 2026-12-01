#!/usr/bin/env python3
"""
read-diag.py - baca hasil diagnostik driver tissot_touch dari SYSTEM hive.

Driver menulis semua hasilnya ke registry karena di device ini tidak ada
serial/console/debugger. Key-nya ada di bawah service yang memuat driver:

    HKLM\\SYSTEM\\CurrentControlSet\\Services\\<host>\\Diag

Script ini hanya MEMBACA hive sebagai bytes (tidak memakai reg.exe, tidak
memuat hive ke registry), lalu menerjemahkan nilai-nilainya menjadi
kesimpulan yang bisa dibaca.

Pemakaian:
    python read-diag.py SYSTEM
    python read-diag.py SYSTEM --host cdrom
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

STAGE = {
    0: "NONE       - belum mulai",
    1: "MAPPED     - TLMM berhasil di-map",
    2: "PINS_CFG   - SCL/SDA/RST/INT sudah jadi GPIO",
    3: "RESET_DONE - pulsa reset ke chip selesai",
    4: "BUS_IDLE   - SCL & SDA terukur tinggi (pull-up hidup)",
    5: "ADDR_ACK   - chip menjawab ACK di 0x38",
    6: "CHIPID_OK  - chip ID == 0x54 (FT5435 terkonfirmasi)",
    7: "READY      - dump 32 register berhasil",
}

# urutan tampil supaya enak dibaca
ORDER = [
    "BuildStamp", "DriverLoaded", "DriverEntryRan",
    "Stage", "MapOk", "MapFailed",
    "Ctl10", "Ctl11", "Ctl64", "Ctl65",
    "Io10", "Io11", "Io65", "IntHigh",
    "SclStuck", "SdaStuck", "BusIdle",
    "AckAddr", "ChipId", "DevMode", "TdStatus", "FwVer", "FwId",
    "LastError", "RegDump", "ProbeDone",
    "PingDone", "PingMapFailed",
    "Ping1", "PingId1", "PingInt1",
    "Ping2", "PingId2", "PingInt2",
    "Ping3", "PingId3", "PingInt3",
    "Ping4", "PingId4", "PingInt4",
    "Ping5", "PingId5", "PingInt5",
    "Ping6", "PingId6", "PingInt6",
    "Ping7", "PingId7", "PingInt7",
    "Ping8", "PingId8", "PingInt8",
    "Ping9", "PingId9", "PingInt9",
    "Ping10", "PingId10", "PingInt10",
    "Ping11", "PingId11", "PingInt11",
    "Ping12", "PingId12", "PingInt12",
]


def fmt(name, vtype, raw):
    if vtype == 4 and len(raw) >= 4:
        v = struct.unpack_from("<I", raw)[0]
        if name == "Stage":
            return "%d  (%s)" % (v, STAGE.get(v, "?"))
        if name == "BuildStamp":
            return raw.decode("latin-1", "replace")
        return "0x%08X (%d)" % (v, v)
    if vtype == 3:
        if name == "BuildStamp":
            return raw.decode("latin-1", "replace")
        return raw.hex()
    if vtype in (1, 2):
        return raw.decode("utf-16-le", "replace").split("\x00")[0]
    return raw.hex()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hive")
    ap.add_argument("--host", default=None,
                    help="nama service (default: cari otomatis semua yang punya subkey Diag)")
    args = ap.parse_args()

    h = Hive(args.hive)

    sel = h.find("Select")
    current = 1
    if sel is not None:
        v = h.values(sel)
        if "current" in v:
            current = int.from_bytes(v["current"][2][:4], "little")

    svc = h.find("ControlSet%03d\\Services" % current)
    if svc is None:
        print("ERROR: Services tidak ditemukan")
        return 2

    hosts = []
    if args.host:
        hosts = [args.host]
    else:
        # Jangan asal ambil service yang punya subkey "Diag": Windows sudah
        # punya beberapa (mis. Services\vss\Diag). Yang kita cari hanya key
        # yang berisi nilai buatan driver kita.
        for name, off in h.children(svc).items():
            path = "ControlSet%03d\\Services\\%s\\Diag" % (current, name)
            doff = h.find(path)
            if doff is None:
                continue
            dvals = h.values(doff)
            if "driverloaded" in dvals or "buildstamp" in dvals or "stage" in dvals:
                hosts.append(name)

    if not hosts:
        print("Tidak ada service yang punya \\Diag berisi hasil driver.")
        print("Artinya driver belum pernah jalan (belum termuat, atau ProbeEnable=0,")
        print("atau file .sys tidak ada di tempat yang diharapkan).")
        return 1

    for host in hosts:
        path = "ControlSet%03d\\Services\\%s\\Diag" % (current, host)
        off = h.find(path)
        if off is None:
            print("== %s : tidak ada \\Diag ==" % host)
            continue

        vals = h.values(off)
        print("=" * 68)
        print("hasil probe: Services\\%s\\Diag" % host)
        print("=" * 68)

        def show(key):
            if key.lower() in vals:
                n, t, raw = vals[key.lower()]
                print("  %-14s %s" % (n, fmt(n, t, raw)))
                return True
            return False

        shown = set()
        for k in ORDER:
            if show(k):
                shown.add(k.lower())
        rest = [k for k in sorted(vals) if k not in shown]
        for k in rest:
            show(vals[k][0])

        # ---- kesimpulan ----
        print()
        print("-" * 68)
        stage = struct.unpack_from("<I", vals["stage"][2])[0] if "stage" in vals else -1
        chip = struct.unpack_from("<I", vals["chipid"][2])[0] if "chipid" in vals else None
        ping_ok = [i for i in range(1, 13)
                   if ("ping%d" % i) in vals
                   and struct.unpack_from("<I", vals["ping%d" % i][2])[0] == 1]

        if chip == 0x54:
            print("KESIMPULAN: FT5435 terdeteksi di 0x38 (chip ID 0x54).")
            print("  Bit-bang I2C pada GPIO10/11 BEKERJA. Lanjut ke tahap 2 (VHF/HID).")
        elif stage >= 5:
            print("KESIMPULAN: chip menjawab di 0x38, tapi chip ID = %s" % chip)
            print("  Bus benar. Chip mungkin varian lain - cek RegDump.")
        elif stage >= 4:
            print("KESIMPULAN: bus sehat (SCL/SDA tinggi) tapi tidak ada ACK di 0x38.")
            print("  Kemungkinan: chip belum dapat daya, atau reset belum lepas,")
            print("  atau alamat I2C berbeda. Cek IntHigh: kalau 0, chip mati.")
        elif stage >= 1:
            print("KESIMPULAN: berhenti di tahap %d (%s)." % (stage, STAGE.get(stage, "?")))
            print("  Pin/mapping bermasalah - cek Ctl10/Ctl11 dan SclStuck/SdaStuck.")
        else:
            print("KESIMPULAN: driver jalan tapi probe tidak sampai mapping TLMM.")

        if ping_ok:
            print("  Ping susulan yang berhasil: %s" % ping_ok)
            print("  -> chip hidup setelah beberapa detik (masalah urutan daya).")
        elif "pingdone" in vals:
            print("  Semua ping susulan gagal juga -> bukan sekadar urutan daya.")
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
