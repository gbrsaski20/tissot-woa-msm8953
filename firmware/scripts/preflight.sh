#!/usr/bin/env bash
# Host tooling check. Read-only; does not touch the device.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
missing=0

printf 'tissot-uefi preflight\n'
printf 'project root : %s\n\n' "$ROOT"
printf 'required:\n'

check_required() {
    if command -v "$1" >/dev/null 2>&1; then
        printf '  OK   %-24s %s\n' "$1" "$(command -v "$1")"
    else
        printf '  MISS %-24s\n' "$1"
        missing=$((missing + 1))
    fi
}

check_optional() {
    if command -v "$1" >/dev/null 2>&1; then
        printf '  OK   %-24s %s\n' "$1" "$(command -v "$1")"
    else
        printf '  --   %-24s (not needed yet)\n' "$1"
    fi
}

for tool in bash git curl python3 make; do check_required "$tool"; done

printf '\noptional / needed later:\n'
for tool in aarch64-linux-gnu-gcc clang iasl dtc fastboot adb mkbootimg unpack_bootimg; do
    check_optional "$tool"
done

printf '\n'
if [ "$missing" -ne 0 ]; then
    printf '%s required tool(s) missing. On Ubuntu: sudo apt install build-essential uuid-dev iasl git nasm gcc-aarch64-linux-gnu python3 android-tools-adb android-tools-fastboot\n' "$missing"
    exit 1
fi

printf 'Required tools present. Host check passed.\n'
printf 'Note: this project is developed on 64-bit Linux on a case-sensitive filesystem.\n'
