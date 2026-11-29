#!/usr/bin/env bash
# Build the MSM8953 BootShim on Windows without WSL.
# Uses portable GNU make + Zig's bundled clang/objcopy from tools/win/.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT_WIN="$(cd "$ROOT" && pwd -W)"
TREE="$ROOT/work/edk2-msm"
MAKE="$ROOT/tools/win/make/bin/make.exe"
ZIG="$ROOT_WIN/tools/win/zig/ziglang/zig.exe"

[ -x "$MAKE" ] || { printf 'make belum ada: %s\n' "$MAKE"; exit 1; }
[ -x "$ZIG" ] || { printf 'zig belum ada: %s\n' "$ZIG"; exit 1; }
[ -f "$TREE/tools/BootShim/Makefile" ] || { printf 'BootShim tidak ditemukan\n'; exit 1; }

# shellcheck disable=SC1090
source "$TREE/configs/msm8953.conf"
: "${FD_BASE:?FD_BASE kosong}"
: "${FD_SIZE:?FD_SIZE kosong}"

printf 'BootShim: UEFI_BASE=%s UEFI_SIZE=%s\n' "$FD_BASE" "$FD_SIZE"
"$MAKE" -C "$TREE/tools/BootShim" \
  UEFI_BASE="$FD_BASE" \
  UEFI_SIZE="$FD_SIZE" \
  CC="\"$ZIG\" cc -target aarch64-linux-gnu" \
  OBJCOPY="\"$ZIG\" objcopy"

ls -l "$TREE/tools/BootShim/BootShim.bin" \
      "$TREE/tools/BootShim/BootShim.Dualboot.bin"
printf '\nBootShim.bin siap. Ini BUKAN UEFI FD — modul EDK2 masih perlu dibangun.\n'
