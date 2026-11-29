#!/usr/bin/env python3
"""Add a Run entry to an offline SOFTWARE hive so it executes at every logon.

Used here to run C:\\Windows\\woa-boot2.cmd as user `woa` right after autologon,
which is the only way to get diagnostics out of a device with no working input.

HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run\\<name> = <command>

Loads with RegLoadKey and unloads with RegUnLoadKeyW so cell allocation is
handled by Windows. The hive is left clean, which makes SOFTWARE.LOG1/LOG2
stale - delete them afterwards or Windows will replay them and corrupt the hive.

Usage: add_run_entry.py <SOFTWARE hive> <value name> <command>
"""
import ctypes
import os
import shutil
import sys

import winreg

MOUNT = "tissotSOFTWARE"
ROOT = winreg.HKEY_LOCAL_MACHINE
RUN_KEY = MOUNT + r"\Microsoft\Windows\CurrentVersion\Run"


def unload():
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.RegUnLoadKeyW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    advapi.RegUnLoadKeyW.restype = ctypes.c_long
    rc = advapi.RegUnLoadKeyW(ctypes.c_void_p(ROOT), MOUNT)
    if rc != 0:
        raise OSError("RegUnLoadKeyW failed: %d" % ctypes.get_last_error())


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    path, name, command = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3]

    backup = path + ".before-run-entry"
    if not os.path.exists(backup):
        shutil.copyfile(path, backup)
        print("backup : %s (%d B)" % (backup, os.path.getsize(backup)))

    winreg.LoadKey(ROOT, MOUNT, path)
    try:
        with winreg.CreateKeyEx(ROOT, RUN_KEY, 0, winreg.KEY_ALL_ACCESS) as k:
            try:
                old = winreg.QueryValueEx(k, name)[0]
            except FileNotFoundError:
                old = "<absent>"
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, command)
            print("run    : %s = %r  (sebelumnya %r)" % (name, command, old))
    finally:
        unload()
    print("unloaded, hive bersih")

    winreg.LoadKey(ROOT, MOUNT, path)
    try:
        with winreg.OpenKey(ROOT, RUN_KEY) as k:
            n_sub, n_val, _ = winreg.QueryInfoKey(k)
            for i in range(n_val):
                vn, vv, vt = winreg.EnumValue(k, i)
                print("verify : %-14s %r (type %d)" % (vn, vv, vt))
    finally:
        unload()


if __name__ == "__main__":
    main()
