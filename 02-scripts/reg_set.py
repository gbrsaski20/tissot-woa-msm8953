#!/usr/bin/env python3
"""Set an existing REG_SZ value inside an offline registry hive (in place, shrink only).

Usage: reg_set.py <hive> <key path> <value name> <new string>

Why not regedit: the hives live inside a WIM, and this keeps the change to a few bytes
so the base block checksum (0x1FC) and the sequence numbers stay untouched.
"""
import struct, sys

BASE = 4096


class Hive:
    def __init__(self, data):
        if data[:4] != b'regf':
            raise SystemExit('not a hive')
        self.d = bytearray(data)
        self.root = struct.unpack_from('<I', data, 0x24)[0]

    def cell(self, off):
        p = BASE + off
        sz = struct.unpack_from('<i', self.d, p)[0]
        if sz >= 0:
            raise ValueError('cell %#x not allocated' % off)
        return bytes(self.d[p + 4: p - sz])

    def key(self, off):
        b = self.cell(off)
        if b[:2] != b'nk':
            raise ValueError('cell %#x not nk' % off)
        nl = struct.unpack_from('<H', b, 0x48)[0]
        return dict(off=off, name=b[0x4C:0x4C + nl].decode('latin-1'),
                    n_sub=struct.unpack_from('<I', b, 0x14)[0],
                    sub=struct.unpack_from('<I', b, 0x1C)[0],
                    n_val=struct.unpack_from('<I', b, 0x24)[0],
                    val=struct.unpack_from('<I', b, 0x28)[0])

    def subkeys(self, k):
        if not k['n_sub']:
            return []
        b = self.cell(k['sub'])
        if b[:2] in (b'lf', b'lh'):
            n = struct.unpack_from('<H', b, 2)[0]
            return [struct.unpack_from('<I', b, 4 + i * 8)[0] for i in range(n)]
        if b[:2] == b'li':
            n = struct.unpack_from('<H', b, 2)[0]
            return [struct.unpack_from('<I', b, 4 + i * 4)[0] for i in range(n)]
        raise ValueError('bad subkey list %r' % b[:2])

    def find_key(self, path):
        cur = self.root
        for part in [p for p in path.replace('/', '\\').split('\\') if p]:
            hit = None
            for s in self.subkeys(self.key(cur)):
                if self.key(s)['name'].lower() == part.lower():
                    hit = s
                    break
            if hit is None:
                return None
            cur = hit
        return self.key(cur)

    def value_offsets(self, k):
        out = []
        if not k['n_val']:
            return out
        lst = self.cell(k['val'])
        for i in range(k['n_val']):
            voff = struct.unpack_from('<I', lst, i * 4)[0]
            b = self.cell(voff)
            nl = struct.unpack_from('<H', b, 2)[0]
            out.append((voff, b[0x14:0x14 + nl].decode('latin-1')))
        return out

    def read_sz(self, voff):
        b = self.cell(voff)
        dsz = struct.unpack_from('<I', b, 4)[0]
        doff = struct.unpack_from('<I', b, 8)[0]
        vtype = struct.unpack_from('<I', b, 0x0C)[0]
        if dsz <= 4:
            raw = struct.pack('<I', doff)[:dsz]
        else:
            raw = self.cell(doff)[:dsz]
        return vtype, dsz, doff, raw

    def write_sz(self, voff, new):
        vtype, dsz, doff, old = self.read_sz(voff)
        if vtype != 1:
            raise SystemExit('value is not REG_SZ (type %d)' % vtype)
        if dsz <= 4:
            raise SystemExit('inline data, not supported')
        if len(new) > dsz:
            raise SystemExit('new data %d B > allocated %d B' % (len(new), dsz))
        data_at = BASE + doff + 4
        self.d[data_at:data_at + dsz] = new + b'\x00' * (dsz - len(new))
        # dsz lives at vk_data_offset 4; vk data starts after the 4-byte cell size header
        struct.pack_into('<I', self.d, BASE + voff + 4 + 4, len(new))
        return old, dsz


def main():
    path, keypath, name, newstr = sys.argv[1:5]
    h = Hive(open(path, 'rb').read())
    k = h.find_key(keypath)
    if k is None:
        raise SystemExit('key not found: ' + keypath)
    for voff, vname in h.value_offsets(k):
        if vname.lower() == name.lower():
            new = (newstr + '\x00').encode('utf-16-le')
            old, alloc = h.write_sz(voff, new)
            open(path, 'wb').write(bytes(h.d))
            print('%-40s %r -> %r  (alloc %d B, wrote %d B)'
                  % (name, old.decode('utf-16-le', 'replace').rstrip('\x00'), newstr, alloc, len(new)))
            return
    raise SystemExit('value not found: ' + name)


if __name__ == '__main__':
    main()
