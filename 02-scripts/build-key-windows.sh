#!/usr/bin/env bash
# Build only TissotKeyDxe with the same Windows/Portable-Zig environment
# used by build-uefi-windows.sh, so its .ffs can be injected into the
# prebuilt Renegade FVMAIN.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$ROOT/work/edk2-msm"
BIN="$ROOT/tools/win/bin"
WRAPPERS="$WORK/Common/edk2/BaseTools/BinWrappers/PosixLike"
BASETOOLS_BIN="$WORK/Common/edk2/BaseTools/Source/C/bin"

export PATH="$BIN:$ROOT/tools/win/make/bin:$WRAPPERS:$BASETOOLS_BIN:$PATH"
export PYTHONHASHSEED=1
export PYTHON_COMMAND=python
export BASE_TOOLS_PATH="$(cygpath -w "$WORK/Common/edk2/BaseTools")"
export SKIP_BASETOOLS=1
export SHELL=cmd.exe
export ZIG="$ROOT/tools/win/zig/ziglang/zig.exe"

short_mixed() { cygpath -m "$(cygpath -d "$1")"; }
SHORT_WORK="$(short_mixed "$WORK")"
SHORT_EDK2="$(short_mixed "$WORK/Common/edk2")"
SHORT_PLATFORMS="$(short_mixed "$WORK/Common/edk2-platforms")"
SHORT_SIMPLEINIT="$(short_mixed "$WORK/GPLDrivers/Library/SimpleInit")"
export WORKSPACE="$SHORT_WORK/workspace"
export PACKAGES_PATH="$SHORT_EDK2;$SHORT_PLATFORMS;$SHORT_SIMPLEINIT;$SHORT_WORK;$SHORT_WORK/GPLDrivers"
export EDK_TOOLS_PATH="$SHORT_EDK2/BaseTools"
mkdir -p "$WORKSPACE/Conf"

WIN_BIN="$(cygpath -w "$BIN")"
export CLANG38_BIN="${WIN_BIN}\\"
export CLANG38_AARCH64_PREFIX="${WIN_BIN}\\llvm-"

cd "$WORK"
MODULE="${1:-Platform/Xiaomi/msm8953/TissotKeyDxe/TissotKeyDxe.inf}"
build -s -n 0 -a AARCH64 -t CLANG38 \
  -p Platform/Xiaomi/msm8953/tissot.dsc \
  -b RELEASE \
  -m "$MODULE" \
  -D FD_BASE=0xC0000000 -D FD_SIZE=0x00800000 \
  -D ENABLE_LINUX_UTILS=0 -D USE_UART=0 \
  -D FIX_CLANG=0 -D NO_EXCEPTION_DISPLAY=0
