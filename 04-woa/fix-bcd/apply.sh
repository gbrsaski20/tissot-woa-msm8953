#!/usr/bin/env bash
# Replace the broken BCD on the ESP with the offline-built BCD-windows.
# Run while the phone is booted into OrangeFox/TWRP recovery with ADB enabled.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

adb wait-for-device
echo "=== mount ESP (p52) ==="
adb shell 'mkdir -p /mnt/esp; mount -t vfat -o rw /dev/block/mmcblk0p52 /mnt/esp' || true
adb shell 'df -h /mnt/esp'

echo "=== backup current BCD on device ==="
adb shell 'cp -f /mnt/esp/EFI/Microsoft/Boot/BCD /mnt/esp/EFI/Microsoft/Boot/BCD.bak 2>/dev/null || true'

echo "=== push new BCD ==="
MSYS2_ARG_CONV_EXCL='*' adb push BCD-windows //mnt/esp/EFI/Microsoft/Boot/BCD
MSYS2_ARG_CONV_EXCL='*' adb push BCD-windows //mnt/esp/EFI/Microsoft/Boot/BCD.bak-new

echo "=== verify ==="
adb shell 'ls -l /mnt/esp/EFI/Microsoft/Boot/BCD*'
adb pull /mnt/esp/EFI/Microsoft/Boot/BCD BCD-installed
sha256sum BCD-windows BCD-installed

echo "=== done; reboot to fastboot for UEFI boot ==="
adb reboot bootloader
