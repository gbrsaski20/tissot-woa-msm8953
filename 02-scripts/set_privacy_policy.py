#!/usr/bin/env python3
"""Set the OOBE privacy-experience policy in an offline SOFTWARE hive.

HKLM\\SOFTWARE\\Policies\\Microsoft\\Windows\\OOBE\\DisablePrivacyExperience = 1
is the registry equivalent of the GPO "Don't launch privacy settings
experience on user logon" (Windows 10 1809+), which is exactly the
"Choose privacy settings for your device" page that blocks first logon here.

The hive is loaded with RegLoadKey so cell allocation is handled by Windows,
then unloaded with RegUnLoadKeyW. Because a clean unload rewrites the hive
with matching sequence numbers, the leftover SOFTWARE.LOG1/LOG2 are STALE
afterwards and must be deleted, otherwise Windows replays them and corrupts
the hive. The script refuses to touch the hive if a backup is missing.

Usage: set_privacy_policy.py <SOFTWARE hive path> [--force]
"""
import ctypes
import os
import shutil
import sys

import winreg

MOUNT = "tissotSOFTWARE"
ROOT = winreg.HKEY_LOCAL_MACHINE
POLICY_KEY = MOUNT + r"\Policies\Microsoft\Windows\OOBE"
VALUE = "DisablePrivacyExperience"


def unload():
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.RegUnLoadKeyW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    advapi.RegUnLoadKeyW.restype = ctypes.c_long
    rc = advapi.RegUnLoadKeyW(ctypes.c_void_p(ROOT), MOUNT)
    if rc != 0:
        raise OSError("RegUnLoadKeyW failed: %d" % ctypes.get_last_error())


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    path = os.path.abspath(sys.argv[1])
    force = "--force" in sys.argv[2:]

    backup = path + ".before-privacy-policy"
    if not os.path.exists(backup):
        shutil.copyfile(path, backup)
        print("backup : %s (%d B)" % (backup, os.path.getsize(backup)))
    else:
        print("backup : %s (sudah ada)" % backup)
    if not os.path.exists(backup) and not force:
        raise SystemExit("backup gagal, berhenti")

    winreg.LoadKey(ROOT, MOUNT, path)
    try:
        with winreg.CreateKeyEx(ROOT, POLICY_KEY, 0, winreg.KEY_ALL_ACCESS) as k:
            try:
                old = winreg.QueryValueEx(k, VALUE)[0]
            except FileNotFoundError:
                old = "<absent>"
            winreg.SetValueEx(k, VALUE, 0, winreg.REG_DWORD, 1)
            print("policy : %s -> 1  (sebelumnya %r)" % (VALUE, old))
    finally:
        unload()
    print("unloaded, hive sekarang bersih")

    # verifikasi dengan membuka ulang
    winreg.LoadKey(ROOT, MOUNT, path)
    try:
        with winreg.OpenKey(ROOT, POLICY_KEY) as k:
            val, typ = winreg.QueryValueEx(k, VALUE)
        print("verify : %s = %r (type %d)" % (VALUE, val, typ))
    finally:
        unload()


if __name__ == "__main__":
    main()
