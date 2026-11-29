#!/usr/bin/env python3
"""Build 05-logs/SYSTEM-oobebypass from SYSTEM-clean.

Purpose: replace the Setup CmdLine so winlogon runs our diagnostic script
instead of oobe\\windeploy.exe. This bypasses OOBE entirely and gives us a
SYSTEM-level shell that can write results to C:\\woa-diag.txt.
"""
import ctypes
import os
import shutil
import sys

import winreg

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGS = os.path.join(BASE, "05-logs")
SRC = os.path.join(LOGS, "SYSTEM-clean")
DST = os.path.join(LOGS, "SYSTEM-oobebypass")
MOUNT = "tissotHIVE"
ROOT = winreg.HKEY_LOCAL_MACHINE

CMDLINE = "cmd.exe /c C:\\Windows\\woa-boot.cmd"

EDITS = [
    ("Setup", "CmdLine", winreg.REG_SZ, CMDLINE),
    ("Setup", "SetupType", winreg.REG_DWORD, 2),
    ("Setup", "SetupPhase", winreg.REG_DWORD, 0),
    ("Setup", "OOBEInProgress", winreg.REG_DWORD, 1),
    ("Setup", "SystemSetupInProgress", winreg.REG_DWORD, 1),
    ("Setup\\Status\\SysprepStatus", "GeneralizationState", winreg.REG_DWORD, 4),
]


def unload():
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.RegUnLoadKeyW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    advapi.RegUnLoadKeyW.restype = ctypes.c_long
    rc = advapi.RegUnLoadKeyW(ctypes.c_void_p(ROOT), MOUNT)
    if rc != 0:
        raise OSError("RegUnLoadKeyW failed: %d" % ctypes.get_last_error())


def main():
    shutil.copyfile(SRC, DST)
    winreg.LoadKey(ROOT, MOUNT, DST)
    try:
        for key, name, typ, val in EDITS:
            with winreg.CreateKeyEx(ROOT, MOUNT + "\\" + key, 0,
                                    winreg.KEY_ALL_ACCESS) as k:
                try:
                    old = winreg.QueryValueEx(k, name)[0]
                except FileNotFoundError:
                    old = "<absent>"
                winreg.SetValueEx(k, name, 0, typ, val)
                print("%-46s %r -> %r" % (key + "\\" + name, old, val))
    finally:
        unload()
    print("wrote", DST)


if __name__ == "__main__":
    sys.exit(main())
