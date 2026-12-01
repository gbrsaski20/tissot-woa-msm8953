#!/usr/bin/env bash
# build.sh - build tissot_touch.sys (ARM64, WDM) dengan clang + link.exe MSVC.
#
# Tidak memakai MSBuild/WDK build system. Semua path dikonversi ke bentuk
# Windows (cygpath -w) karena clang.exe/link.exe adalah binary Windows dan
# MSYS_NO_PATHCONV dimatikan agar flag seperti /nologo tidak dirusak.
#
# Pakai:
#   bash 14-driver-build/build.sh

set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BLD="$ROOT/14-driver-build"
SRC="$BLD/src"
OUT="$BLD/out"

WDK="/c/Program Files (x86)/Windows Kits/10"

LLVM="/c/Users/Administrator/AppData/Local/Microsoft/WinGet/Packages/MartinStorsjo.LLVM-MinGW.UCRT_Microsoft.Winget.Source_8wekyb3d8bbwe/llvm-mingw-20261117-ucrt-x86_64/bin"
MSVC="/c/Program Files/Microsoft Visual Studio/18/Community/VC/Tools/MSVC/14.52.37025"

CLANG="$LLVM/clang.exe"
LINK="$MSVC/bin/Hostx64/x64/link.exe"

# MSYS mengubah "/nologo" jadi path. Matikan.
export MSYS_NO_PATHCONV=1

# konversi ke path Windows
W() { cygpath -w "$1"; }

mkdir -p "$OUT"

# ------------------------------------------------------------------ cek input

for f in "$CLANG" "$LINK"; do
  if [ ! -x "$f" ]; then
    echo "ERROR: tidak ditemukan: $f" >&2
    exit 1
  fi
done

if [ ! -f "$WDK/Include/10.0.26100.0/km/wdm.h" ]; then
  echo "ERROR: header WDK km tidak ada di $WDK" >&2
  exit 1
fi

KM_INC="$WDK/Include/10.0.26100.0/km"
KM_CRT="$WDK/Include/10.0.26100.0/km/crt"
KM_SHR="$WDK/Include/10.0.26100.0/shared"
KM_LIB="$WDK/Lib/10.0.26100.0/km/arm64"

# ------------------------------------------------------------------- compile

CFLAGS=(
  --target=aarch64-pc-windows-msvc
  -c
  -ffreestanding
  -fno-stack-protector
  -fno-builtin
  -fms-extensions
  -Wno-microsoft-anon-tag
  -Wno-ignored-attributes
  -Wno-visibility
  -Wno-pragma-pack
  # wdm.h memakai "&##_variable" (ekstensi MSVC) di ARM64_PREVENT_REGISTER_WRITEBACK.
  # clang menganggapnya error; turunkan jadi warning.
  -Wno-invalid-token-paste
  -D_ARM64_
  -D_WIN64
  -DNT=1
  -D_KERNEL_MODE=1
  -I"$(W "$KM_INC")"
  -I"$(W "$KM_CRT")"
  -I"$(W "$KM_SHR")"
  -I"$(W "$SRC")"
  -O2
  -fno-asynchronous-unwind-tables
)

echo "== compile =="
"$CLANG" "${CFLAGS[@]}" "$(W "$SRC/tissot_touch.c")" -o "$(W "$OUT/tissot_touch.obj")"
"$CLANG" "${CFLAGS[@]}" "$(W "$SRC/tissot_hw.c")"    -o "$(W "$OUT/tissot_hw.obj")"
"$CLANG" "${CFLAGS[@]}" "$(W "$SRC/tissot_spmi.c")"  -o "$(W "$OUT/tissot_spmi.obj")"
"$CLANG" "${CFLAGS[@]}" "$(W "$SRC/tissot_vbus.c")"  -o "$(W "$OUT/tissot_vbus.obj")"

# ---------------------------------------------------------------------- link

echo "== link =="
"$LINK" \
  -nologo \
  -DRIVER \
  -MACHINE:ARM64 \
  -SUBSYSTEM:NATIVE \
  -ENTRY:DriverEntry \
  -NODEFAULTLIB \
  -OPT:REF \
  -OUT:"$(W "$OUT/tissot_touch.sys")" \
  "$(W "$OUT/tissot_touch.obj")" \
  "$(W "$OUT/tissot_hw.obj")" \
  "$(W "$OUT/tissot_spmi.obj")" \
  "$(W "$OUT/tissot_vbus.obj")" \
  "$(W "$KM_LIB/ntoskrnl.lib")" \
  "$(W "$KM_LIB/hal.lib")" \
  "$(W "$KM_LIB/bufferoverflowfastfailk.lib")"

echo "== hasil =="
ls -la "$OUT/tissot_touch.sys"
sha256sum "$OUT/tissot_touch.sys"

# ------------------------------------------------------------------ arsip

# Simpan setiap build dengan hash-nya. Tanpa ini, kalau satu versi gagal boot
# kita tidak punya versi sebelumnya untuk dipulihkan - sudah terjadi sekali
# dan memaksa build ulang sambil menebak.
if [ -f "$OUT/tissot_touch.sys" ]; then
  sha=$(sha256sum "$OUT/tissot_touch.sys" | cut -c1-12)
  cp "$OUT/tissot_touch.sys" "$OUT/tissot_touch-${sha}.sys"
  echo "arsip: out/tissot_touch-${sha}.sys"
fi
