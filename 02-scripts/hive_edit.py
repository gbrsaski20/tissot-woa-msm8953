#!/usr/bin/env python3
"""Edit an offline registry hive with full read/write (cell allocation handled by Windows).

Loads the hive with RegLoadKeyW, edits through winreg, then unloads with
RegUnLoadKeyW so the hive is written back in a clean (committed) state.

Usage:
  hive_edit.py <hive> dump   <key>
  hive_edit.py <hive> get    <key> <name>
  hive_edit.py <hive> set    <key> <name> <type> <value>
  hive_edit.py <hive> del    <key> <name>
  hive_edit.py <hive> mkdir  <key>

<type> is one of: sz, expand, dword, qword, multi, binary
For binary, <value> is hex bytes, e.g. 0102ff.

The hive must be CLEAN (Sequence1 == Sequence2) or LoadKey fails with
"configuration registry database is corrupt". Use oobe_state.py to check.
"""
import ctypes
import sys

import winreg

MOUNT = "tissotHIVE"
ROOT = winreg.HKEY_LOCAL_MACHINE

TYPES = {
    "sz": winreg.REG_SZ,
    "expand": winreg.REG_EXPAND_SZ,
    "dword": winreg.REG_DWORD,
    "qword": winreg.REG_QWORD,
    "multi": winreg.REG_MULTI_SZ,
    "binary": winreg.REG_BINARY,
}


def load(path):
    winreg.LoadKey(ROOT, MOUNT, path)


def unload():
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.RegUnLoadKeyW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    advapi.RegUnLoadKeyW.restype = ctypes.c_long
    rc = advapi.RegUnLoadKeyW(ctypes.c_void_p(ROOT), MOUNT)
    if rc != 0:
        raise OSError("RegUnLoadKeyW failed: %d" % ctypes.get_last_error())


def full(key):
    return MOUNT + ("\\" + key.strip("\\") if key.strip("\\") else "")


def cmd_dump(key):
    with winreg.OpenKey(ROOT, full(key)) as k:
        n_sub, n_val, _ = winreg.QueryInfoKey(k)
        print("== subkeys ==")
        for i in range(n_sub):
            print("  " + winreg.EnumKey(k, i))
        print("== values ==")
        for i in range(n_val):
            name, val, typ = winreg.EnumValue(k, i)
            if isinstance(val, bytes):
                val = val.hex()
            print("  %-32s %-6d %r" % (name or "(default)", typ, val))


def cmd_get(key, name):
    with winreg.OpenKey(ROOT, full(key)) as k:
        val, typ = winreg.QueryValueEx(k, name)
    if isinstance(val, bytes):
        val = val.hex()
    print("%s = %r (type %d)" % (name, val, typ))


def cmd_set(key, name, kind, raw):
    typ = TYPES[kind]
    if kind == "dword":
        val = int(raw, 0)
    elif kind == "qword":
        val = int(raw, 0)
    elif kind == "multi":
        val = raw.split("|")
    elif kind == "binary":
        val = bytes.fromhex(raw)
    else:
        val = raw
    with winreg.CreateKeyEx(ROOT, full(key), 0, winreg.KEY_ALL_ACCESS) as k:
        try:
            old = winreg.QueryValueEx(k, name)[0]
        except FileNotFoundError:
            old = "<absent>"
        winreg.SetValueEx(k, name, 0, typ, val)
    print("%s\\%s : %r -> %r" % (key, name, old, val))


def cmd_del(key, name):
    with winreg.OpenKey(ROOT, full(key), 0, winreg.KEY_ALL_ACCESS) as k:
        winreg.DeleteValue(k, name)
    print("deleted %s\\%s" % (key, name))


def cmd_mkdir(key):
    with winreg.CreateKeyEx(ROOT, full(key), 0, winreg.KEY_ALL_ACCESS):
        pass
    print("created %s" % key)


def main():
    path, op = sys.argv[1], sys.argv[2]
    args = sys.argv[3:]
    load(path)
    try:
        if op == "dump":
            cmd_dump(*args)
        elif op == "get":
            cmd_get(*args)
        elif op == "set":
            cmd_set(*args)
        elif op == "del":
            cmd_del(*args)
        elif op == "mkdir":
            cmd_mkdir(*args)
        else:
            raise SystemExit("unknown op " + op)
    finally:
        unload()


if __name__ == "__main__":
    main()
