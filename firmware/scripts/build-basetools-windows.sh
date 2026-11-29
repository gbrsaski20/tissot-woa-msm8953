#!/usr/bin/env bash
# Build EDK2 BaseTools C tools on Windows with portable Make + Zig.
# No WSL, no system LLVM, no MinGW install.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EDK2="$ROOT/work/edk2-msm/Common/edk2"
BASETOOLS="$EDK2/BaseTools/Source/C"

MAKE="$ROOT/tools/win/make/bin/make.exe"
ZIG="$ROOT/tools/win/zig/ziglang/zig.exe"
WRAPPER="$ROOT/tools/win/bin/zigcc.py"
PATCH="$ROOT/patches/basetools-windows.patch"

for f in "$MAKE" "$ZIG" "$WRAPPER" "$BASETOOLS/GNUmakefile"; do
  if [ ! -f "$f" ]; then
    echo "missing: $f" >&2
    exit 1
  fi
done

# Local portability patch: EDK2 assumes GNU == Linux for _filelength.
if ! grep -q "LOCAL WINDOWS PATCH" "$BASETOOLS/Common/CommonLib.h"; then
  echo "Applying BaseTools Windows portability patch..."
  git -C "$EDK2" apply "$PATCH"
fi

# Sub-makes in VfrCompile call plain `make`.
export PATH="$(dirname "$MAKE"):$PATH"

# Quoted CC string survives the space in this workspace path.
CC="python \"$WRAPPER\""

"$MAKE" MAKE=make -C "$BASETOOLS" \
  HOST_ARCH=X64 \
  BUILD_CC="$CC" \
  BUILD_CXX="$CC" \
  LINKER="$CC" \
  BUILD_AR="\"$ZIG\" ar" \
  EXTRA_OPTFLAGS="-Wno-unknown-warning-option -Wno-unused-but-set-variable -Wno-unused-function"

echo "BaseTools built: $BASETOOLS/bin"
