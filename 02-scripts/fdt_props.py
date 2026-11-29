#!/usr/bin/env python3
"""Minimal FDT parser: print every node whose name matches a regex, with props."""
import re, struct, sys

path = sys.argv[1]
pat = re.compile(sys.argv[2], re.I) if len(sys.argv) > 2 else re.compile(".")

d = open(path, 'rb').read()
magic, totalsize, off_struct, off_strings = struct.unpack_from('>IIII', d, 0)
assert magic == 0xD00DFEED, hex(magic)

strings = d[off_strings:]
pos = off_struct
stack = []

def s(off):
    end = strings.index(b'\x00', off)
    return strings[off:end].decode('ascii', 'replace')

def prop_val(name, raw):
    if name in ('compatible', 'status', 'model', 'qcom,usb-role-switch') or \
       name.endswith('-names') or name in ('pins', 'function', 'label'):
        parts = [p for p in raw.split(b'\x00') if p]
        return ' | '.join(p.decode('ascii', 'replace') for p in parts)
    if name in ('reg', '#address-cells', '#size-cells', 'interrupts',
                'qcom,phy-version', 'qcom,init-seq') or 'init-seq' in name \
       or 'reg-offset' in name or 'voltage-level' in name:
        n = len(raw) // 4
        return ' '.join('0x%x' % v for v in struct.unpack_from('>%dI' % n, raw, 0))
    if len(raw) <= 8:
        n = len(raw) // 4
        return ' '.join('0x%x' % v for v in struct.unpack_from('>%dI' % n, raw, 0))
    return '<%d bytes>' % len(raw)

out = []
while pos < totalsize:
    tok = struct.unpack_from('>I', d, pos)[0]; pos += 4
    if tok == 1:                                   # FDT_BEGIN_NODE
        end = d.index(b'\x00', pos)
        name = d[pos:end].decode('ascii', 'replace'); pos = (end + 4) & ~3
        stack.append(name or '/')
    elif tok == 2:                                 # FDT_END_NODE
        stack.pop()
    elif tok == 3:                                 # FDT_PROP
        ln, noff = struct.unpack_from('>II', d, pos); pos += 8
        raw = d[pos:pos + ln]; pos = (pos + ln + 3) & ~3
        pname = s(noff)
        full = '/' + '/'.join([x for x in stack if x != '/'])
        if pat.search(full) or pat.search(pname):
            out.append('%-46s %-22s = %s' % (full, pname, prop_val(pname, raw)))
    elif tok == 4:
        pos += 4
    elif tok == 9:
        break

print('\n'.join(out))
