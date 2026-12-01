#!/usr/bin/env python3
"""
build-driver.py - kompilasi ulang SATU modul EDK2 (default TissotUsbDxe)
tanpa memanggil `build` / `make gen_libs`.

Kenapa tidak pakai `build -m`: perintah itu menjalankan `gen_libs` yang
mencoba membangun ulang BaseLib/CompilerIntrinsicsLib. Di host Windows ini
langkah tersebut gagal karena `Trim` adalah skrip shell (bukan .exe) sehingga
cmd.exe tidak bisa memanggilnya. Padahal semua .lib sudah ada dari build
penuh yang sukses.

Skrip ini meniru persis 4 langkah yang dilakukan GNUmakefile modul:
  1. clang -c  TissotUsbDxe.c   -> OUTPUT/TissotUsbDxe.obj
  2. clang -c  DEBUG/AutoGen.c  -> OUTPUT/AutoGen.obj
  3. llvm-ar cr TissotUsbDxe.lib (2 objek di atas)
  4. clang link -> DEBUG/TissotUsbDxe.dll
  5. GenFw -e DXE_DRIVER -> OUTPUT/TissotUsbDxe.efi

Semua flag dibaca langsung dari GNUmakefile hasil AutoGen, jadi tidak ada
flag yang dikarang sendiri.
"""

import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EDK = os.path.join(ROOT, "full", "work", "edk2-msm")
BUILD_ROOT = os.path.join(EDK, "workspace", "Build", "tissot", "RELEASE_CLANG38", "AARCH64")
MOD_DIR = os.path.join(BUILD_ROOT, "Platform", "Xiaomi", "msm8953", "TissotUsbDxe", "TissotUsbDxe")
SRC_DIR = os.path.join(EDK, "Platform", "Xiaomi", "msm8953", "TissotUsbDxe")

LLVM_BIN = ("C:/Users/Administrator/AppData/Local/Microsoft/WinGet/Packages/"
            "MartinStorsjo.LLVM-MinGW.UCRT_Microsoft.Winget.Source_8wekyb3d8bbwe/"
            "llvm-mingw-20261117-ucrt-x86_64/bin")
GENFW = os.path.join(EDK, "Common", "edk2", "BaseTools", "Source", "C", "bin", "GenFw.exe")


def die(msg):
    print("GAGAL: " + msg, file=sys.stderr)
    sys.exit(1)


def parse_makefile(path):
    """Ambil variabel yang kita butuh dari GNUmakefile hasil AutoGen."""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()

    single = {}
    for line in lines:
        m = re.match(r"^([A-Z0-9_]+)\s*=\s?(.*)$", line)
        if m and m.group(1) not in single:
            single[m.group(1)] = m.group(2)

    # INC bersifat multi-baris dan diakhiri backslash
    inc_parts = []
    grabbing = False
    for line in lines:
        if not grabbing:
            if line.startswith("INC ="):
                grabbing = True
                inc_parts.append(line[len("INC ="):].strip())
        else:
            if line.strip() == "":
                break
            inc_parts.append(line.strip())

    joined = " ".join(p.strip().rstrip("\\").strip() for p in inc_parts if p.strip())
    single["INC"] = " ".join(joined.split())
    return single


def subst(value, table):
    """Ganti $(VAR) sampai tidak ada lagi (menangani substitusi bersarang)."""
    for _ in range(8):
        new = re.sub(r"\$\(([A-Za-z0-9_]+)\)",
                     lambda m: table.get(m.group(1), m.group(0)), value)
        if new == value:
            break
        value = new
    return value


def run(cmd, cwd=None, what=""):
    printable = " ".join(cmd) if isinstance(cmd, list) else cmd
    print("\n>> %s" % (what or printable[:160]))
    res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    out = (res.stdout or "") + (res.stderr or "")
    if out.strip():
        print(out.rstrip()[:6000])
    if res.returncode != 0:
        die("%s keluar dengan kode %d" % (what, res.returncode))
    return out


def main():
    mk = os.path.join(MOD_DIR, "GNUmakefile")
    if not os.path.isfile(mk):
        die("GNUmakefile tidak ada: %s (pernah jalankan build -m sekali?)" % mk)

    v = parse_makefile(mk)
    v["PLATFORM_FLAGS"] = ""
    for k in ("DEBUG_DIR", "OUTPUT_DIR", "IMAGE_ENTRY_POINT", "MODULE_TYPE", "BASE_NAME"):
        if k not in v:
            die("variabel %s tidak ditemukan di GNUmakefile" % k)

    table = dict(v)
    cc_flags = subst(v["CC_FLAGS"], table)
    inc = subst(v["INC"], table)
    dlink_flags = subst(v["DLINK_FLAGS"], table)
    dlink2_flags = subst(v["DLINK2_FLAGS"], table)

    debug_dir = subst(v["DEBUG_DIR"], table).replace("\\", "/")
    output_dir = subst(v["OUTPUT_DIR"], table).replace("\\", "/")
    module_type = subst(v["MODULE_TYPE"], table)
    base_name = subst(v["BASE_NAME"], table)

    clang = os.path.join(LLVM_BIN, "clang.exe")
    llvm_ar = os.path.join(LLVM_BIN, "llvm-ar.exe")
    for tool in (clang, llvm_ar, GENFW):
        if not os.path.isfile(tool):
            die("tool tidak ada: %s" % tool)

    src = os.path.join(SRC_DIR, base_name + ".c")
    autogen_c = os.path.join(debug_dir, "AutoGen.c")
    autogen_h = os.path.join(debug_dir, "AutoGen.h")
    for f in (src, autogen_c, autogen_h):
        if not os.path.isfile(f):
            die("sumber tidak ada: %s" % f)

    obj_main = os.path.join(output_dir, base_name + ".obj")
    obj_autogen = os.path.join(output_dir, "AutoGen.obj")
    lib_out = os.path.join(output_dir, base_name + ".lib")
    dll_out = os.path.join(debug_dir, base_name + ".dll")
    efi_out = os.path.join(output_dir, base_name + ".efi")

    os.makedirs(output_dir, exist_ok=True)

    common = cc_flags.split() + inc.split()

    # 1. objek modul
    run([clang] + common + ["-c", "-o", obj_main, src],
        cwd=debug_dir, what="compile %s" % os.path.basename(src))

    # 2. objek AutoGen
    run([clang] + common + ["-c", "-o", obj_autogen, autogen_c],
        cwd=debug_dir, what="compile AutoGen.c")

    # 3. arsip modul
    if os.path.exists(lib_out):
        os.remove(lib_out)
    run([llvm_ar, "cr", lib_out, obj_main, obj_autogen],
        cwd=output_dir, what="llvm-ar %s" % os.path.basename(lib_out))

    # 4. link ELF
    libs_lst = os.path.join(output_dir, "static_library_files.lst")
    if not os.path.isfile(libs_lst):
        die("daftar pustaka tidak ada: %s" % libs_lst)
    with open(libs_lst, "r", encoding="utf-8", errors="replace") as f:
        libs = [ln.strip().replace("\\", "/") for ln in f if ln.strip()]
    missing = [l for l in libs if not os.path.isfile(l)]
    if missing:
        die("pustaka hilang:\n  " + "\n  ".join(missing))

    run([clang, "-o", dll_out] + dlink_flags.split()
        + ["-Wl,--start-group"] + libs + ["-Wl,--end-group"]
        + cc_flags.split() + dlink2_flags.split(),
        cwd=debug_dir, what="link %s.dll (%d pustaka)" % (base_name, len(libs)))

    # 5. PE32
    run([GENFW, "-e", module_type, "-o", efi_out, dll_out],
        cwd=output_dir, what="GenFw -> %s.efi" % base_name)

    if not os.path.isfile(efi_out):
        die("%s tidak dihasilkan" % efi_out)

    size = os.path.getsize(efi_out)
    print("\n== hasil ==")
    print("%s  (%d byte)" % (efi_out, size))
    # salin ke lokasi ringkas supaya skrip inject gampang
    final = os.path.join(ROOT, "02-scripts", "out", base_name + ".efi")
    os.makedirs(os.path.dirname(final), exist_ok=True)
    shutil.copyfile(efi_out, final)
    print("disalin ke: %s (%d byte)" % (final, os.path.getsize(final)))
    if size != 32768:
        print("CATATAN: ukuran bukan 32768 byte; PE akan di-align saat ditanam.")


if __name__ == "__main__":
    main()
