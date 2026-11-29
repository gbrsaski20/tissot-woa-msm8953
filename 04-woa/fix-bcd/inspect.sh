#!/usr/bin/env bash
# Read-only inspection of current BCD + WinPE install log from the phone.
# Run while the phone is booted into OrangeFox/TWRP recovery with ADB enabled.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

echo "=== waiting for adb recovery ==="
adb wait-for-device
adb shell 'mount -t vfat -o rw /dev/block/mmcblk0p52 /mnt/esp 2>/dev/null || true; mkdir -p /mnt/esp; mount -t vfat -o rw /dev/block/mmcblk0p52 /mnt/esp 2>/dev/null || true'
adb shell 'ls -la /mnt/esp/EFI/Microsoft/Boot/ 2>&1' | head -40

echo "=== pulling current BCD ==="
adb pull /mnt/esp/EFI/Microsoft/Boot/BCD BCD-current 2>&1 || echo "pull BCD failed"

echo "=== looking for install.log ==="
for mp in /mnt/win /mnt/wintissot /mnt/window /data/local/tmp/win; do
  out=$(adb shell "ls -l $mp/install.log 2>/dev/null" 2>/dev/null || true)
  if [ -n "$out" ]; then
    echo "found: $out"
    adb pull "$mp/install.log" install.log 2>&1 || true
    break
  fi
done
[ -f install.log ] && { echo "=== install.log ==="; cat install.log; } || echo "install.log not found"
