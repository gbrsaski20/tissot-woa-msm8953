#!/usr/bin/env python3
"""Read a registry value out of an offline hive.

Usage: reg_get.py <hive> <key path with \\ separators> [value name]
       reg_get.py <hive> --find <value name>      # search every key for that value
"""
import sys, struct

BASE = 4096


class Hive:
    def __init__(self, data):
        if data[:4] != b'regf':
            raise SystemExit('not a hive')
        self.d = data
        self.root = struct.unpack_from('<I', data, 0x24)[0]

    def cell(self, off):
        p = BASE + off
        sz = struct.unpack_from('<i', self.d, p)[0]
        if sz >= 0:
            raise ValueError('cell %#x not allocated' % off)
        return self.d[p + 4: p - sz]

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

    def values(self, k):
        out = []
        if not k['n_val']:
            return out
        lst = self.cell(k['val'])
        for i in range(k['n_val']):
            voff = struct.unpack_from('<I', lst, i * 4)[0]
            b = self.cell(voff)
            nl = struct.unpack_from('<H', b, 2)[0]
            dsz = struct.unpack_from('<I', b, 4)[0]
            doff = struct.unpack_from('<I', b, 8)[0]
            vtype = struct.unpack_from('<I', b, 0x0C)[0]
            name = b[0x14:0x14 + nl].decode('latin-1')
            if dsz & 0x80000000:
                raw, dsz = b'', dsz & 0x7FFFFFFF
            elif dsz <= 4:
                raw = struct.pack('<I', doff)[:dsz]
            else:
                raw = self.cell(doff)[:dsz] if dsz else b''
            out.append((name, vtype, dsz, raw))
        return out

    def find_key(self, path):
        cur = self.root
        for part in [p for p in path.replace('/', '\\').split('\\') if p]:
            found = None
            for s in self.subkeys(self.key(cur)):
                k = self.key(s)
                if k['name'].lower() == part.lower():
                    found = s
                    break
            if found is None:
                return None
            cur = found
        return self.key(cur)

    def walk(self, off, depth=0, maxdepth=12):
        k = self.key(off)
        yield depth, k
        if depth >= maxdepth:
            return
        for s in self.subkeys(k):
            yield from self.walk(s, depth + 1, maxdepth)


def fmt(vtype, raw):
    if vtype == 1:
        return raw.decode('utf-16-le', 'replace').rstrip('\x00')
    if vtype == 4:
        return str(struct.unpack_from('<I', raw + b'\0\0\0\0', 0)[0])
    if vtype == 3:
        return raw.hex()
    if vtype == 7:
        return raw.decode('utf-16-le', 'replace').split('\x00')[0]
    return raw.hex()


def main():
    h = Hive(open(sys.argv[1], 'rb').read())
    if sys.argv[2] == '--find':
        want = sys.argv[3].lower()
        stack = [(h.root, '')]
        while stack:
            off, path = stack.pop()
            k = h.key(off)
            full = (path + '\\' + k['name']).strip('\\')
            try:
                for name, t, sz, raw in h.values(k):
                    if name.lower() == want:
                        print('%s\\%s = %r  (type %d)' % (full, name, fmt(t, raw), t))
            except ValueError:
                pass
            try:
                for s in h.subkeys(k):
                    stack.append((s, full))
            except ValueError:
                pass
        return
    k = h.find_key(sys.argv[2])
    if k is None:
        print('key not found:', sys.argv[2]); return
    print('key', sys.argv[2], 'values:', k['n_val'])
    for name, t, sz, raw in h.values(k):
        print('  %-24s type=%d  %r' % (name, t, fmt(t, raw)))


if __name__ == '__main__':
    main()
