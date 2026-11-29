#!/usr/bin/env bash
# Prepare the Windows/Portable-Zig environment and call upstream build.sh.
# Refuses to run until the MSM8953 platform DSC/FDF actually exist.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$ROOT/work/edk2-msm"
BIN="$ROOT/tools/win/bin"
WRAPPERS="$WORK/Common/edk2/BaseTools/BinWrappers/PosixLike"
BASETOOLS_BIN="$WORK/Common/edk2/BaseTools/Source/C/bin"

DSC="$WORK/Platform/Xiaomi/msm8953/tissot.dsc"
FDF="$WORK/Platform/Qualcomm/msm8953/msm8953.fdf"

if [ ! -f "$DSC" ] || [ ! -f "$FDF" ]; then
  echo "Refusing to build: missing Platform/Xiaomi/msm8953/tissot.dsc or .fdf" >&2
  echo "BaseTools and toolchain wrappers are ready, but the SoC platform layer" >&2
  echo "is not written yet. Do not fake a DSC just to get a boot image." >&2
  exit 1
fi

for f in "$BIN/clang" "$BIN/llvm-ar" "$BIN/llvm-objcopy" "$BASETOOLS_BIN/GenFv.exe"; do
  if [ ! -f "$f" ]; then
    echo "missing: $f" >&2
    exit 1
  fi
done

# SimpleInit.dec validates every [Includes] path even when its GUI libraries
# are disabled. The nested freetype submodule is not needed for serial boot.
mkdir -p "$WORK/GPLDrivers/Library/SimpleInit/libs/freetype/include"

# Upstream build.sh calls `build` (the PosixLike wrapper) and plain `make`.
# Make invokes some EDK2 Python tools (Trim) directly through CreateProcess,
# so it needs a .bat wrapper, not the extensionless PosixLike script.
export PATH="$BIN:$ROOT/tools/win/make/bin:$WRAPPERS:$BASETOOLS_BIN:$PATH"
export PYTHONHASHSEED=1
export PYTHON_COMMAND=python
export BASE_TOOLS_PATH="$(cygpath -w "$WORK/Common/edk2/BaseTools")"
# BaseTools are already built and smoke-tested by build-basetools-windows.sh.
# Skipping the upstream rebuild avoids rerunning its Python test suite.
export SKIP_BASETOOLS=1
# EDK2 generates WIN32 recipes (del/mkdir) and backslash paths. Git Bash eats
# those backslashes, so let make use cmd.exe with the .bat tool wrappers.
export SHELL=cmd.exe
# BootShim's local Makefile uses this instead of a PATH wrapper (spaces).
export ZIG="$ROOT/tools/win/zig/ziglang/zig.exe"

# EDK2 build.py refuses spaces in WORKSPACE/PACKAGES_PATH. Use Windows 8.3
# short paths (forward-slash form) which native Python and bash both accept.
short_mixed() { cygpath -m "$(cygpath -d "$1")"; }
SHORT_WORK="$(short_mixed "$WORK")"
SHORT_EDK2="$(short_mixed "$WORK/Common/edk2")"
SHORT_PLATFORMS="$(short_mixed "$WORK/Common/edk2-platforms")"
SHORT_SIMPLEINIT="$(short_mixed "$WORK/GPLDrivers/Library/SimpleInit")"
export WORKSPACE="$SHORT_WORK/workspace"
export PACKAGES_PATH="$SHORT_EDK2;$SHORT_PLATFORMS;$SHORT_SIMPLEINIT;$SHORT_WORK;$SHORT_WORK/GPLDrivers"
export EDK_TOOLS_PATH="$SHORT_EDK2/BaseTools"
mkdir -p "$WORKSPACE/Conf"

# tools_def.txt resolves CLANG38 paths by string concatenation. Python on
# Windows needs native paths here, not Git Bash /c/... paths.
WIN_BIN="$(cygpath -w "$BIN")"
export CLANG38_BIN="${WIN_BIN}\\"
export CLANG38_AARCH64_PREFIX="${WIN_BIN}\\llvm-"

cd "$WORK"
# Rootfs generation uses host gcc and a realpath call that breaks on spaces;
# it is irrelevant for a serial-only first boot.
./build.sh --device tissot --toolchain CLANG38 --release DEBUG --skip-rootfs-gen "$@"
