#!/usr/bin/env python3
"""Set an existing REG_DWORD value in an offline registry hive (in place).

Usage: reg_set_dword.py <hive> <key path> <value name> <decimal-or-0xhex>
"""
import struct
import sys

BASE = 4096


class Hive:
    def __init__(self, data):
        if data[:4] != b"regf":
            raise SystemExit("not a hive")
        self.d = bytearray(data)
        self.root = struct.unpack_from("<I", data, 0x24)[0]

    def cell(self, off):
        p = BASE + off
        sz = struct.unpack_from("<i", self.d, p)[0]
        if sz >= 0:
            raise ValueError("cell %#x not allocated" % off)
        return bytes(self.d[p + 4:p - sz])

    def key(self, off):
        b = self.cell(off)
        if b[:2] != b"nk":
            raise ValueError("cell %#x not nk" % off)
        nl = struct.unpack_from("<H", b, 0x48)[0]
        return dict(
            off=off,
            name=b[0x4C:0x4C + nl].decode("latin-1"),
            n_sub=struct.unpack_from("<I", b, 0x14)[0],
            sub=struct.unpack_from("<I", b, 0x1C)[0],
            n_val=struct.unpack_from("<I", b, 0x24)[0],
            val=struct.unpack_from("<I", b, 0x28)[0],
        )

    def subkeys(self, k):
        if not k["n_sub"]:
            return []
        b = self.cell(k["sub"])
        if b[:2] in (b"lf", b"lh"):
            n = struct.unpack_from("<H", b, 2)[0]
            return [struct.unpack_from("<I", b, 4 + i * 8)[0] for i in range(n)]
        if b[:2] == b"li":
            n = struct.unpack_from("<H", b, 2)[0]
            return [struct.unpack_from("<I", b, 4 + i * 4)[0] for i in range(n)]
        raise ValueError("bad subkey list %r" % b[:2])

    def find_key(self, path):
        cur = self.root
        for part in [p for p in path.replace("/", "\\").split("\\") if p]:
            hit = None
            for s in self.subkeys(self.key(cur)):
                if self.key(s)["name"].lower() == part.lower():
                    hit = s
                    break
            if hit is None:
                return None
            cur = hit
        return self.key(cur)

    def value_offsets(self, k):
        out = []
        if not k["n_val"]:
            return out
        lst = self.cell(k["val"])
        for i in range(k["n_val"]):
            voff = struct.unpack_from("<I", lst, i * 4)[0]
            b = self.cell(voff)
            nl = struct.unpack_from("<H", b, 2)[0]
            out.append((voff, b[0x14:0x14 + nl].decode("latin-1")))
        return out

    def read(self, voff):
        b = self.cell(voff)
        dsz_raw = struct.unpack_from("<I", b, 4)[0]
        inline = bool(dsz_raw & 0x80000000)
        dsz = dsz_raw & 0x7FFFFFFF
        doff = struct.unpack_from("<I", b, 8)[0]
        vtype = struct.unpack_from("<I", b, 0x0C)[0]
        if inline or dsz <= 4:
            raw = struct.pack("<I", doff)[:dsz]
        else:
            raw = self.cell(doff)[:dsz]
        return vtype, dsz, doff, raw

    def write_dword(self, voff, value):
        vtype, dsz, doff, old = self.read(voff)
        if vtype != 4:
            raise SystemExit("value is not REG_DWORD (type %d)" % vtype)
        if dsz != 4:
            raise SystemExit("unexpected DWORD size %d" % dsz)
        # inline data is stored in the vk data-offset field itself
        struct.pack_into("<I", self.d, BASE + voff + 4 + 8, value & 0xFFFFFFFF)
        return struct.unpack("<I", old)[0]


def main():
    path, keypath, name, raw = sys.argv[1:5]
    value = int(raw, 0)
    h = Hive(open(path, "rb").read())
    k = h.find_key(keypath)
    if k is None:
        raise SystemExit("key not found: " + keypath)
    for voff, vname in h.value_offsets(k):
        if vname.lower() == name.lower():
            old = h.write_dword(voff, value)
            open(path, "wb").write(bytes(h.d))
            print("%-40s %d -> %d" % (name, old, value))
            return
    raise SystemExit("value not found: " + name)


if __name__ == "__main__":
    main()
