#!/usr/bin/env python3
"""
dtb-dump-node.py - cetak properti sebuah node dari DTB (FDT) tanpa dtc.

Dipakai untuk memverifikasi pin/alamat touch langsung dari stock DTB,
bukan dari ingatan. Nilai 32-bit di-decode sebagai integer dan, kalau
masuk akal, sebagai GPIO specifier (<&tlmm N flags>).

Pakai:
    python dtb-dump-node.py 13-stock-ref/stock-dtb.dtb focaltech
    python dtb-dump-node.py 13-stock-ref/stock-dtb.dtb i2c_3
"""

import struct
import sys


def parse(d):
    (magic, totalsize, off_struct, off_strings, off_rsv,
     version, last_comp, boot_cpuid, size_strings, size_struct) = struct.unpack_from(">10I", d, 0)
    if magic != 0xD00DFEED:
        raise ValueError("bukan FDT (magic=%08X)" % magic)

    strings = d[off_strings:off_strings + size_strings]

    def sname(o):
        e = strings.find(b"\x00", o)
        return strings[o:e].decode("latin-1")

    nodes = []          # (path, [(name, raw_bytes)])
    path = []
    p = off_struct
    cur_props = None

    while p < len(d):
        tag = struct.unpack_from(">I", d, p)[0]

        if tag == 1:                                  # FDT_BEGIN_NODE
            e = d.find(b"\x00", p + 4)
            name = d[p + 4:e].decode("latin-1")
            path.append(name if name else "/")
            cur_props = []
            nodes.append(("/".join(path), cur_props))
            p = p + 4 + (((e - (p + 4)) + 1 + 3) // 4) * 4

        elif tag == 2:                                # FDT_END_NODE
            if path:
                path.pop()
            p += 4

        elif tag == 3:                                # FDT_PROP
            ln, noff = struct.unpack_from(">II", d, p + 4)
            raw = d[p + 12:p + 12 + ln]
            if cur_props is not None:
                cur_props.append((sname(noff), raw))
            p = p + 12 + ((ln + 3) // 4) * 4

        elif tag == 4:                                # FDT_NOP
            p += 4

        elif tag == 9:                                # FDT_END
            break
        else:
            break

    return nodes


def show(path, props):
    print("=" * 70)
    print(path)
    print("=" * 70)
    for name, raw in props:
        if raw == b"":
            print("  %-28s <kosong>" % name)
            continue
        if len(raw) % 4 == 0 and len(raw) <= 64:
            vals = struct.unpack(">%dI" % (len(raw) // 4), raw)
            txt = " ".join("0x%X" % v for v in vals)
            # coba tampilkan juga sebagai desimal untuk nilai kecil
            dec = " ".join(str(v) for v in vals if v < 0x10000)
            extra = ""
            if len(vals) == 1:
                extra = "  (%d)" % vals[0]
            print("  %-28s %s%s" % (name, txt, extra))
        else:
            # string?
            try:
                s = raw.split(b"\x00")[0].decode("latin-1")
                if s and all(32 <= ord(c) < 127 for c in s):
                    print("  %-28s \"%s\"" % (name, s))
                else:
                    raise ValueError
            except Exception:
                print("  %-28s hex:%s" % (name, raw.hex()))


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2

    d = open(sys.argv[1], "rb").read()
    nodes = parse(d)

    needle = sys.argv[2].lower()
    hits = [(p, pr) for p, pr in nodes if needle in p.lower()]

    if not hits:
        print("tidak ada node yang cocok dengan %r" % sys.argv[2])
        print("\nkandidat node:")
        for p, _ in nodes:
            if any(k in p.lower() for k in ("i2c", "touch", "focal", "tlmm", "pinctrl")):
                print("  " + p)
        return 1

    for p, pr in hits:
        show(p, pr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
