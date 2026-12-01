#!/usr/bin/env python3
"""pe-imports.py - baca import table + subsystem + machine dari file PE.

Hanya baca (read-only). Tidak butuh dumpbin/Visual Studio.

Pemakaian:
    python 02-scripts/pe-imports.py <file.sys> [file2 ...]
"""
import struct
import sys


def parse(path):
    d = open(path, 'rb').read()
    if d[:2] != b'MZ':
        return {'error': 'bukan MZ'}
    e_lfanew = struct.unpack_from('<I', d, 0x3C)[0]
    if d[e_lfanew:e_lfanew + 4] != b'PE\0\0':
        return {'error': 'bukan PE'}
    coff = e_lfanew + 4
    machine, nsec, _, _, _, optsz, chars = struct.unpack_from('<HHIIIHH', d, coff)
    opt = coff + 20
    magic = struct.unpack_from('<H', d, opt)[0]
    pe32plus = magic == 0x20B
    subsystem = struct.unpack_from('<H', d, opt + (0x44 if pe32plus else 0x44))[0]
    dllchars = struct.unpack_from('<H', d, opt + (0x46 if pe32plus else 0x46))[0]

    # data directory index 1 = import, 13 = delay import
    ddoff = opt + (0x70 if pe32plus else 0x60)
    imp_rva, imp_sz = struct.unpack_from('<II', d, ddoff + 8)

    nsec_off = opt + optsz
    secs = []
    for i in range(nsec):
        b = nsec_off + i * 40
        name = d[b:b + 8].rstrip(b'\0').decode('latin-1')
        vsz, va, rsz, rptr = struct.unpack_from('<IIII', d, b + 8)
        secs.append((name, va, vsz, rptr, rsz))

    def rva2off(rva):
        for name, va, vsz, rptr, rsz in secs:
            if va <= rva < va + max(vsz, rsz):
                return rptr + (rva - va)
        return None

    def cstr(off):
        e = d.index(b'\0', off)
        return d[off:e].decode('latin-1')

    imports = []
    if imp_rva:
        off = rva2off(imp_rva)
        if off:
            i = 0
            while True:
                b = off + i * 20
                oft, ts, fc, name_rva, ft = struct.unpack_from('<IIIII', d, b)
                if name_rva == 0 and ft == 0:
                    break
                noff = rva2off(name_rva)
                dll = cstr(noff) if noff else '?'
                funcs = []
                thunk = oft or ft
                toff = rva2off(thunk)
                if toff:
                    j = 0
                    while True:
                        if pe32plus:
                            val = struct.unpack_from('<Q', d, toff + j * 8)[0]
                            if val == 0:
                                break
                            if not (val >> 63):
                                fo = rva2off(val & 0x7FFFFFFF)
                                if fo:
                                    funcs.append(d[fo + 2:d.index(b'\0', fo + 2)].decode('latin-1'))
                            else:
                                funcs.append('#ord%d' % (val & 0xFFFF))
                        else:
                            val = struct.unpack_from('<I', d, toff + j * 4)[0]
                            if val == 0:
                                break
                            if not (val >> 31):
                                fo = rva2off(val & 0x7FFFFFFF)
                                if fo:
                                    funcs.append(d[fo + 2:d.index(b'\0', fo + 2)].decode('latin-1'))
                            else:
                                funcs.append('#ord%d' % (val & 0xFFFF))
                        j += 1
                imports.append((dll, funcs))
                i += 1

    return {
        'machine': machine, 'subsystem': subsystem, 'dllchars': dllchars,
        'pe32plus': pe32plus, 'imports': imports, 'sections': secs,
    }


MACH = {0x8664: 'x64', 0xAA64: 'ARM64', 0x14C: 'x86'}

if __name__ == '__main__':
    for p in sys.argv[1:]:
        r = parse(p)
        print('=' * 70)
        print(p)
        if 'error' in r:
            print('  ERROR:', r['error'])
            continue
        print('  machine   : %s (0x%X)' % (MACH.get(r['machine'], '?'), r['machine']))
        print('  subsystem : %d   pe32+=%s' % (r['subsystem'], r['pe32plus']))
        for dll, funcs in r['imports']:
            print('  IMPORT %s  (%d fungsi)' % (dll, len(funcs)))
            for f in funcs:
                print('      %s' % f)
