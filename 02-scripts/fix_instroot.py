#!/usr/bin/env python3
"""Set HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\WinPE\\InstRoot = "X:\\".

Hardcoded on purpose: passing a Windows path with a trailing backslash through the
MSYS2 shell mangles it (backslash -> forward slash), which silently produced "X:/"
and made winpeshl compare against "X:/Windows".

Usage: fix_instroot.py <hive>
"""
import subprocess, sys, os

HIVE = sys.argv[1]
NEW = 'X:\\'          # InstRoot + "Windows" must equal the real %SYSTEMROOT% = X:\Windows

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reg_set

h = reg_set.Hive(open(HIVE, 'rb').read())
key = h.find_key('Microsoft\\Windows NT\\CurrentVersion\\WinPE')
if key is None:
    raise SystemExit('WinPE key not found')
for voff, name in h.value_offsets(key):
    if name.lower() == 'instroot':
        old, alloc = h.write_sz(voff, (NEW + '\x00').encode('utf-16-le'))
        open(HIVE, 'wb').write(bytes(h.d))
        print('InstRoot %r -> %r (alloc %d B)' % (
            old.decode('utf-16-le', 'replace').rstrip('\x00'), NEW, alloc))
        raise SystemExit(0)
raise SystemExit('InstRoot value not found')
