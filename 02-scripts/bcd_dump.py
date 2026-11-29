#!/usr/bin/env python3
"""Minimal BCD (registry hive) parser - dumps objects and their elements raw.

Usage: bcd_dump.py <BCD> [--element 21000001] [--guid {default}]
Purpose: verify that a BCD hive is structurally sane and that device elements
are well formed, without relying on bcdedit (which only prints "unknown").
"""
import sys, struct

BASE = 4096

class Hive:
    def __init__(self, data):
        self.d = data
        if data[:4] != b'regf':
            raise SystemExit('not a hive')
        self.root = struct.unpack_from('<I', data, 0x24)[0]
        self.hbins = struct.unpack_from('<I', data, 0x28)[0]

    def cell(self, off):
        p = BASE + off
        if p + 4 > len(self.d):
            raise ValueError('cell offset %#x out of range' % off)
        sz = struct.unpack_from('<i', self.d, p)[0]
        if sz >= 0:
            raise ValueError('cell %#x not allocated (size=%d)' % (off, sz))
        n = -sz
        if p + n > len(self.d):
            raise ValueError('cell %#x overruns file' % off)
        return self.d[p + 4: p + n]

    def key(self, off):
        b = self.cell(off)
        if b[:2] != b'nk':
            raise ValueError('cell %#x is not nk (%r)' % (off, b[:2]))
        name_len = struct.unpack_from('<H', b, 0x48)[0]
        name = b[0x4C:0x4C + name_len].decode('latin-1')
        n_sub = struct.unpack_from('<I', b, 0x14)[0]
        sub_off = struct.unpack_from('<I', b, 0x1C)[0]
        n_val = struct.unpack_from('<I', b, 0x24)[0]
        val_off = struct.unpack_from('<I', b, 0x28)[0]
        return dict(off=off, name=name, n_sub=n_sub, sub=sub_off, n_val=n_val, val=val_off)

    def subkeys(self, k):
        if not k['n_sub']:
            return []
        b = self.cell(k['sub'])
        if b[:2] == b'lf' or b[:2] == b'lh':
            n = struct.unpack_from('<H', b, 2)[0]
            return [struct.unpack_from('<I', b, 4 + i * 8)[0] for i in range(n)]
        if b[:2] == b'li':
            n = struct.unpack_from('<H', b, 2)[0]
            return [struct.unpack_from('<I', b, 4 + i * 4)[0] for i in range(n)]
        if b[:2] == b'ri':
            n = struct.unpack_from('<H', b, 2)[0]
            out = []
            for i in range(n):
                out += self.subkeys(dict(n_sub=1, sub=struct.unpack_from('<I', b, 4 + i * 4)[0]))
            return out
        raise ValueError('bad subkey list %r at %#x' % (b[:2], k['sub']))

    def values(self, k):
        out = []
        if not k['n_val']:
            return out
        lst = self.cell(k['val'])
        for i in range(k['n_val']):
            voff = struct.unpack_from('<I', lst, i * 4)[0]
            b = self.cell(voff)
            if b[:2] != b'vk':
                raise ValueError('value %#x not vk' % voff)
            nl = struct.unpack_from('<H', b, 2)[0]
            dsz = struct.unpack_from('<I', b, 4)[0]
            doff = struct.unpack_from('<I', b, 8)[0]
            vtype = struct.unpack_from('<I', b, 0x0C)[0]
            flags = struct.unpack_from('<H', b, 0x10)[0]
            name = b[0x14:0x14 + nl].decode('latin-1')
            if dsz & 0x80000000:               # big data (db cell)
                raw = b''
                dsz &= 0x7FFFFFFF
            elif dsz <= 4:                     # data lives in the offset field
                raw = struct.pack('<I', doff)[:dsz]
            else:
                raw = self.cell(doff)[:dsz] if dsz else b''
            out.append(dict(name=name, type=vtype, size=dsz, flags=flags, raw=raw))
        return out

    def walk(self, off, depth=0, maxdepth=6):
        k = self.key(off)
        yield depth, k
        if depth >= maxdepth:
            return
        for s in self.subkeys(k):
            yield from self.walk(s, depth + 1, maxdepth)


def guid_str(raw):
    if len(raw) < 16:
        return ''
    d1, d2, d3 = struct.unpack_from('<IHH', raw, 0)
    rest = raw[8:16]
    return '{%08x-%04x-%04x-%s-%s}' % (d1, d2, d3, rest[:2].hex(), rest[2:].hex())


def main():
    path = sys.argv[1]
    want = None
    if '--element' in sys.argv:
        want = int(sys.argv[sys.argv.index('--element') + 1], 16)
    h = Hive(open(path, 'rb').read())
    print('file      :', path, len(h.d), 'bytes')
    print('hbins     :', h.hbins, 'root cell %#x' % h.root)
    root = h.key(h.root)
    print('root key  : %r  subkeys=%d values=%d' % (root['name'], root['n_sub'], root['n_val']))
    bad = 0
    objs = {}
    for depth, k in h.walk(h.root):
        if k['name'].startswith('{') and len(k['name']) == 38:
            objs[k['name']] = k
    print('objects   :', len(objs))
    for g, k in objs.items():
        print('  %s  n_val=%d' % (g, k['n_val']))
    # elements live under Objects\{guid}\Elements
    for g, k in objs.items():
        try:
            elems = [s for s in h.subkeys(k) if h.key(s)['name'] == 'Elements']
        except ValueError as e:
            print('  !! %s subkey list broken: %s' % (g, e)); bad += 1; continue
        if not elems:
            continue
        ek = h.key(elems[0])
        for e in h.subkeys(ek):
            try:
                ename = h.key(e)['name']
            except ValueError as ex:
                print('  !! %s element cell broken: %s' % (g, ex)); bad += 1; continue
            if want is not None and int(ename, 16) != want:
                continue
            try:
                vals = h.values(h.key(e))
            except ValueError as ex:
                print('  !! %s element %s broken: %s' % (g, ename, ex)); bad += 1; continue
            for v in vals:
                print('  %s elem %s  type=%#x size=%d raw=%s' % (
                    g, ename, v['type'], v['size'], v['raw'].hex() if v['size'] <= 64 else v['raw'][:64].hex() + '...'))
                if v['type'] == 3 and len(v['raw']) >= 24:
                    print('      -> device object %s' % guid_str(v['raw'][4:20]))
    print('broken cells:', bad)


if __name__ == '__main__':
    main()
