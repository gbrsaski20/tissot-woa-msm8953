#!/usr/bin/env python3
"""
Read-only offline registry hive inspector (regf format).

Menggantikan check-enumeration.ps1 yang memakai `reg.exe load` -- dan
`reg.exe` diblokir Security Policy Program Blacklist di mesin ini.
Script ini TIDAK memakai reg.exe, TIDAK memakai API registry, TIDAK
memuat hive ke dalam registry. Hanya membaca file hive sebagai bytes.

Pemakaian:
    python check-hive-offline.py A:\\Windows\\System32\\config\\SYSTEM
    python check-hive-offline.py A:\\Windows\\System32\\config\\SYSTEM --full

Tujuan utama: menjawab apakah binding QCOM0237 / service qcpep masih
tertinggal di image Windows, yang menentukan apakah keyfix86 akan BSOD
di qcpep850.sys atau tidak.
"""

import argparse
import os
import struct
import sys

HBIN_BASE = 0x1000

REG_TYPES = {
    0: "REG_NONE",
    1: "REG_SZ",
    2: "REG_EXPAND_SZ",
    3: "REG_BINARY",
    4: "REG_DWORD",
    5: "REG_DWORD_BIG_ENDIAN",
    6: "REG_LINK",
    7: "REG_MULTI_SZ",
    11: "REG_QWORD",
}


class Hive:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.d = f.read()
        if len(self.d) < 0x1000 or self.d[:4] != b"regf":
            raise ValueError("bukan hive regf: %s" % path)
        self.seq1, self.seq2 = struct.unpack_from("<II", self.d, 0x04)
        self.major = struct.unpack_from("<I", self.d, 0x14)[0]
        self.minor = struct.unpack_from("<I", self.d, 0x18)[0]
        self.root_off = struct.unpack_from("<I", self.d, 0x24)[0]
        self.hbins_size = struct.unpack_from("<I", self.d, 0x28)[0]
        self.checksum = struct.unpack_from("<I", self.d, 0x1FC)[0]

    # ---- primitives -------------------------------------------------

    def cell(self, off):
        a = HBIN_BASE + off
        if a + 4 > len(self.d):
            raise IndexError("cell di luar file: 0x%X" % off)
        size = struct.unpack_from("<i", self.d, a)[0]
        if size < 0:
            size = -size
        if size < 4:
            raise ValueError("ukuran cell tidak valid di 0x%X" % off)
        return self.d[a + 4: a + size]

    def nk(self, off):
        c = self.cell(off)
        if c[:2] != b"nk":
            raise ValueError("bukan nk di 0x%X (sig=%r)" % (off, c[:2]))
        flags = struct.unpack_from("<H", c, 0x02)[0]
        nsub = struct.unpack_from("<I", c, 0x14)[0]
        sublist = struct.unpack_from("<I", c, 0x1C)[0]
        nval = struct.unpack_from("<I", c, 0x24)[0]
        vallist = struct.unpack_from("<I", c, 0x28)[0]
        namelen = struct.unpack_from("<H", c, 0x48)[0]
        raw = c[0x4C: 0x4C + namelen]
        # flag 0x20 = KEY_COMP_NAME: nama disimpan sebagai ASCII/compressed.
        # TANPA flag itu, nama disimpan UTF-16LE.
        if flags & 0x20:
            name = raw.decode("latin-1", "replace")
        else:
            name = raw.decode("utf-16-le", "replace")
        return {
            "flags": flags, "nsub": nsub, "sublist": sublist,
            "nval": nval, "vallist": vallist, "name": name,
        }

    def subkey_offsets(self, off, depth=0):
        k = self.nk(off)
        if not k["nsub"] or not k["sublist"]:
            return []
        return self._sublist(k["sublist"], depth)

    def _sublist(self, off, depth):
        if depth > 6:
            return []
        c = self.cell(off)
        sig = c[:2]
        count = struct.unpack_from("<H", c, 0x02)[0]
        out = []
        if sig in (b"lf", b"lh"):
            for i in range(count):
                out.append(struct.unpack_from("<I", c, 0x04 + i * 8)[0])
        elif sig == b"li":
            for i in range(count):
                out.append(struct.unpack_from("<I", c, 0x04 + i * 4)[0])
        elif sig == b"ri":
            for i in range(count):
                sub = struct.unpack_from("<I", c, 0x04 + i * 4)[0]
                out.extend(self._sublist(sub, depth + 1))
        return out

    def children(self, off):
        """dict nama(lower) -> offset"""
        res = {}
        for o in self.subkey_offsets(off):
            try:
                k = self.nk(o)
            except Exception:
                continue
            res[k["name"].lower()] = o
        return res

    def values(self, off):
        k = self.nk(off)
        res = {}
        if not k["nval"] or not k["vallist"]:
            return res
        lst = self.cell(k["vallist"])
        for i in range(k["nval"]):
            if (i + 1) * 4 > len(lst):
                break
            voff = struct.unpack_from("<I", lst, i * 4)[0]
            try:
                v = self.cell(voff)
            except Exception:
                continue
            if v[:2] != b"vk":
                continue
            nlen = struct.unpack_from("<H", v, 0x02)[0]
            dsize = struct.unpack_from("<I", v, 0x04)[0]
            doff = struct.unpack_from("<I", v, 0x08)[0]
            vtype = struct.unpack_from("<I", v, 0x0C)[0]
            name = v[0x14: 0x14 + nlen].decode("latin-1", "replace")
            inline = bool(dsize & 0x80000000)
            real = dsize & 0x7FFFFFFF
            if inline:
                raw = struct.pack("<I", doff)[:real]
            elif real == 0:
                raw = b""
            else:
                try:
                    raw = self.cell(doff)[:real]
                except Exception:
                    raw = b""
            res[name.lower()] = (name, vtype, raw)
        return res

    def find(self, path):
        """path relatif ke root, dipisah backslash. Return offset atau None."""
        cur = self.root_off
        for part in [p for p in path.split("\\") if p]:
            ch = self.children(cur)
            key = part.lower()
            if key not in ch:
                return None
            cur = ch[key]
        return cur

    def name_of(self, off):
        return self.nk(off)["name"]


# ---- formatting ----------------------------------------------------


def decode(vtype, raw):
    if vtype == 4 and len(raw) >= 4:
        return "0x%08X (%d)" % (struct.unpack_from("<I", raw)[0],
                                struct.unpack_from("<I", raw)[0])
    if vtype == 11 and len(raw) >= 8:
        return "0x%016X" % struct.unpack_from("<Q", raw)[0]
    if vtype in (1, 2):
        s = raw.decode("utf-16-le", "replace")
        return s.split("\x00")[0]
    if vtype == 7:
        s = raw.decode("utf-16-le", "replace")
        return " | ".join([x for x in s.split("\x00") if x])
    if vtype == 3:
        if len(raw) <= 16:
            return raw.hex()
        return "%d bytes: %s..." % (len(raw), raw[:16].hex())
    return raw.decode("latin-1", "replace")[:120]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("hive", help="path ke file SYSTEM hive")
    ap.add_argument("--full", action="store_true",
                    help="tampilkan semua instance + nilai detail")
    ap.add_argument("--out", default=None, help="simpan laporan ke file")
    args = ap.parse_args()

    h = Hive(args.hive)
    out = []

    def w(s=""):
        print(s)
        out.append(s)

    w("Hive     : %s" % args.hive)
    w("Signature: regf  seq %d/%d  version %d.%d  hbins %d bytes"
      % (h.seq1, h.seq2, h.major, h.minor, h.hbins_size))
    w("Root     : %s (cell 0x%X)" % (h.name_of(h.root_off), h.root_off))
    w()

    # control set
    current = 1
    sel = h.find("Select")
    if sel is not None:
        v = h.values(sel)
        if "current" in v:
            current = struct.unpack_from("<I", v["current"][2])[0]
            w("Select\\Current = %d" % current)
        else:
            w("Select ada tapi value Current tidak ditemukan, pakai 1")
    else:
        w("Select tidak ditemukan, pakai ControlSet001")
    cs = "ControlSet%03d" % current
    w("Control set   : %s" % cs)
    w()

    # ---- pertanyaan inti ----
    w("=" * 62)
    w("PERTANYAAN INTI: sisa binding qcpep / QCOM0237")
    w("=" * 62)

    verdict = []

    acpi = h.find("%s\\Enum\\ACPI" % cs)
    if acpi is None:
        w("Enum\\ACPI tidak ditemukan -- hive tidak lengkap?")
        verdict.append("UNKNOWN")
    else:
        for hwid in ("QCOM0237", "QCOM0220", "QCOM0217", "FTTS8719",
                     "QCOM24BF", "QCOM02D0", "QCOM2430"):
            off = h.children(acpi).get(hwid.lower())
            if off is None:
                w("MISSING  Enum\\ACPI\\%s" % hwid)
                continue
            insts = h.children(off)
            w("FOUND    Enum\\ACPI\\%s   instances=%d" % (hwid, len(insts)))
            for iname, ioff in sorted(insts.items()):
                vals = h.values(ioff)
                drv = vals.get("driver")
                drv_s = decode(drv[1], drv[2]) if drv else "(tidak ada)"
                svc = vals.get("service")
                svc_s = decode(svc[1], svc[2]) if svc else ""
                w("         %-6s Driver=%-28s Service=%s"
                  % (iname, drv_s, svc_s))
                prob = vals.get("problem")
                prob_s = decode(prob[1], prob[2]) if prob else "0 (tidak ada)"
                cfg = vals.get("configflags")
                cfg_s = decode(cfg[1], cfg[2]) if cfg else "?"
                w("                Problem=%-22s ConfigFlags=%s"
                  % (prob_s, cfg_s))
                if args.full:
                    for k in sorted(vals):
                        n, t, raw = vals[k]
                        w("                %-16s %-12s %s"
                          % (n, REG_TYPES.get(t, t), decode(t, raw)))
            if hwid == "QCOM0237":
                verdict.append("QCOM0237_PRESENT")

    w()
    w("=" * 62)
    w("SERVICES")
    w("=" * 62)

    svcs = h.find("%s\\Services" % cs)
    if svcs is None:
        w("Services tidak ditemukan")
    else:
        ch = h.children(svcs)
        for svc in ("qcpep", "qci2c", "qcgpio", "FocalTechTouch",
                    "qcusbc", "QcXhciFilter"):
            off = ch.get(svc.lower())
            if off is None:
                w("MISSING  %s" % svc)
                continue
            vals = h.values(off)
            start = vals.get("start")
            img = vals.get("imagepath")
            typ = vals.get("type")
            start_s = decode(start[1], start[2]) if start else "?"
            img_s = decode(img[1], img[2]) if img else "?"
            typ_s = decode(typ[1], typ[2]) if typ else "?"
            w("FOUND    %-16s Start=%-14s Type=%-14s %s"
              % (svc, start_s, typ_s, img_s))
            if svc == "qcpep":
                verdict.append("QCPEP_SERVICE_PRESENT")
            if args.full:
                for k in sorted(vals):
                    n, t, raw = vals[k]
                    w("                %-16s %-12s %s"
                      % (n, REG_TYPES.get(t, t), decode(t, raw)))

    # ---- URS ----
    w()
    w("=" * 62)
    w("URS (xHCI filter)")
    w("=" * 62)
    urs = h.find("%s\\Enum\\URS" % cs)
    if urs is None:
        w("Enum\\URS tidak ditemukan")
    else:
        uch = h.children(urs)
        for hwid in ("QCOM0304", "QCOM0305"):
            off = uch.get(hwid.lower())
            if off is None:
                w("MISSING  Enum\\URS\\%s" % hwid)
            else:
                w("FOUND    Enum\\URS\\%s  instances=%d"
                  % (hwid, len(h.children(off))))

    # ---- driver store ----
    w()
    w("=" * 62)
    w("DRIVERSTORE FileRepository (cek file fisik)")
    w("=" * 62)
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(args.hive))))
    repo = os.path.join(root, "Windows", "System32", "DriverStore",
                        "FileRepository")
    if os.path.isdir(repo):
        names = os.listdir(repo)
        for pat in ("qcpep", "qci2c", "qcgpio", "focaltech", "qcusb",
                    "qcxhci"):
            hit = [n for n in names if n.lower().startswith(pat)]
            if hit:
                w("FOUND    %-12s -> %s" % (pat, ", ".join(sorted(hit))))
            else:
                w("MISSING  %-12s" % pat)
        if any(n.lower().startswith("qcpep") for n in names):
            verdict.append("QCPEP_IN_DRIVERSTORE")
    else:
        w("FileRepository tidak ada di %s" % repo)

    # ---- vonis ----
    w()
    w("=" * 62)
    w("VONIS")
    w("=" * 62)
    bad = [v for v in verdict if v != "UNKNOWN"]
    if not bad:
        w("BERSIH. Tidak ada QCOM0237, tidak ada service qcpep, tidak ada")
        w("qcpep di DriverStore. keyfix86 seharusnya boot normal tanpa BSOD.")
    else:
        w("MASIH ADA SISA: %s" % ", ".join(bad))
        w("Selama sisa ini ada, keyfix86 berisiko BSOD qcpep850.sys.")
        w("Tindakan: hapus oem*.inf terkait via DISM /Remove-Driver.")

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
        print("\nSaved: %s" % args.out)


if __name__ == "__main__":
    sys.exit(main())
