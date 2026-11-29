#!/usr/bin/env bash
# fastboot BOOT ONLY. This script never calls `fastboot flash`.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
YES=0
IMAGE=""

for arg in "$@"; do
    case "$arg" in
        --yes) YES=1 ;;
        -h|--help)
            printf 'Usage: %s [boot-tissot.img] [--yes]\n' "$0"
            printf 'Boots the image into RAM for one boot. Never flashes.\n'
            exit 0 ;;
        *) IMAGE="$arg" ;;
    esac
done

if [ -z "$IMAGE" ]; then
    IMAGE="$ROOT/work/edk2-msm/boot-tissot.img"
fi

if [ ! -f "$IMAGE" ]; then
    printf 'Image not found: %s\n' "$IMAGE"
    exit 1
fi

if ! command -v fastboot >/dev/null 2>&1; then
    printf 'fastboot not found. Install android-tools-fastboot.\n'
    exit 1
fi

printf 'Image : %s\n' "$IMAGE"
printf 'SHA256: %s\n' "$(sha256sum "$IMAGE" | awk '{print $1}')"
printf '\nDevices in fastboot:\n'
fastboot devices

if [ "$YES" -ne 1 ]; then
    printf '\nThis loads the image into RAM for ONE boot. Nothing is flashed.\n'
    printf 'Type BOOT (uppercase) to continue: '
    read -r answer
    if [ "$answer" != "BOOT" ]; then
        printf 'Cancelled.\n'
        exit 1
    fi
fi

printf '\nBooting test image (no flash)...\n'
fastboot boot "$IMAGE"
printf '\nTo return to stock: fastboot reboot\n'
