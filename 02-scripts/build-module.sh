#!/usr/bin/env bash
# build-module.sh - bangun SATU modul EDK2 tanpa build penuh.
#
# Latar belakang: build penuh (build.sh) butuh ~20 menit dan menghasilkan
# FVMAIN 6 MB yang tidak dipakai untuk uji. Untuk iterasi driver cukup
# kompilasi modulnya saja lalu tanam PE-nya ke firmware yang sudah terbukti
# boot lewat 02-scripts/inject-usb-proven.py.
#
# Pakai:
#   bash 02-scripts/build-module.sh                     # TissotUsbDxe
#   bash 02-scripts/build-module.sh <path/to/x.inf>
#
# Hasil: workspace/Build/tissot/<MODE>_CLANG38/AARCH64/<Nama>.efi

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
EDK="$ROOT/full/work/edk2-msm"
SHIM="$ROOT/toolshim"
LLVM="/c/Users/Administrator/AppData/Local/Microsoft/WinGet/Packages/MartinStorsjo.LLVM-MinGW.UCRT_Microsoft.Winget.Source_8wekyb3d8bbwe/llvm-mingw-20261117-ucrt-x86_64/bin"
MODULE="${1:-Platform/Xiaomi/msm8953/TissotUsbDxe/TissotUsbDxe.inf}"
MODE="${2:-RELEASE}"

export PATH="$SHIM:$EDK/Common/edk2/BaseTools/BinWrappers/PosixLike:$EDK/Common/edk2/BaseTools/Source/C/bin:$ROOT/full/tools/win/make/bin:$LLVM:$PATH"
export PYTHON_COMMAND=python
export PYTHONPATH="$EDK/Common/edk2/BaseTools/Source/Python"
export EDK_TOOLS_PATH="$EDK/Common/edk2/BaseTools"
export EDK_TOOLS_BIN="$EDK/Common/edk2/BaseTools/BinWrappers/PosixLike"
export WORKSPACE="$EDK/workspace"
export PACKAGES_PATH="$EDK/Common/edk2:$EDK/Common/edk2-platforms:$EDK/GPLDrivers/Library/SimpleInit:$EDK:$EDK/GPLDrivers"
export CROSS_COMPILE=aarch64-linux-gnu-
export CLANG38_AARCH64_PREFIX="$LLVM/"
export SKIP_BASETOOLS=1

cd "$EDK"

build \
  -a AARCH64 \
  -t CLANG38 \
  -b "$MODE" \
  -p Platform/Xiaomi/msm8953/tissot.dsc \
  -m "$MODULE" \
  -D FD_BASE=0xCE000000 \
  -D FD_SIZE=0x02000000 \
  -D FIRMWARE_VER=localbuild \
  -D USE_UART=0 \
  -D FIX_CLANG=0 \
  -D NO_EXCEPTION_DISPLAY=0 \
  -D ENABLE_LINUX_UTILS=0

NAME="$(basename "$MODULE" .inf)"
OUT="$WORKSPACE/Build/tissot/${MODE}_CLANG38/AARCH64/$NAME.efi"
echo
if [ -f "$OUT" ]; then
  echo "== hasil =="
  ls -la "$OUT"
else
  echo "GAGAL: $OUT tidak ada" >&2
  exit 1
fi
