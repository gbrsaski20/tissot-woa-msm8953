#!/usr/bin/env bash
# Step 1: audit both FAT32 partitions, then optionally disable the duplicate \EFI on p51
# so that ONLY the real ESP (p52) can be booted by firmware.
#
# Usage:  ./esp_fix1.sh audit      # read-only, safe
#         ./esp_fix1.sh disable    # renames /mnt/pe/EFI -> /mnt/pe/EFI.off  (reversible)
#         ./esp_fix1.sh restore    # renames it back
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
MODE="${1:-audit}"
OUT="$HERE/../04-woa/fix-bcd/esp-audit"
mkdir -p "$OUT"
cd "$OUT"

adb wait-for-device
echo "device: $(adb shell getprop ro.product.device 2>/dev/null | tr -d '\r')"

mnt() {  # $1=node $2=mp
  adb shell "mkdir -p $2; umount $2 2>/dev/null; mount -t vfat -o rw /dev/block/$1 $2 2>&1 || echo MOUNT_FAIL_$1"
}
mnt mmcblk0p51 /mnt/pe
mnt mmcblk0p52 /mnt/esp

stat_of() { adb shell "stat -c %s '$1' 2>/dev/null" | tr -d '\r'; }

echo
echo "=================== SUMMARY ==================="
printf '%-6s %-8s %-12s %-9s %-9s %-9s\n' MP BCD boot.wim boot.sdi bootmgfw BOOTAA64
for mp in /mnt/pe /mnt/esp; do
  tag=$(basename "$mp")
  printf '%-6s %-8s %-12s %-9s %-9s %-9s\n' "$tag" \
    "$(stat_of $mp/EFI/Microsoft/Boot/BCD)" \
    "$(stat_of $mp/sources/boot.wim)" \
    "$(stat_of $mp/boot/boot.sdi)" \
    "$(stat_of $mp/EFI/Microsoft/Boot/bootmgfw.efi)" \
    "$(stat_of $mp/EFI/BOOT/BOOTAA64.EFI)"
done
echo "==============================================="
echo
echo "--- free space ---"
adb shell "df -k /mnt/pe /mnt/esp 2>&1"
echo
echo "--- /mnt/pe top level ---"
adb shell "ls -la /mnt/pe 2>&1"
echo "--- /mnt/esp top level ---"
adb shell "ls -la /mnt/esp 2>&1"
echo
echo "--- pulling BCDs ---"
MSYS2_ARG_CONV_EXCL='*' adb pull /mnt/pe/EFI/Microsoft/Boot/BCD  BCD-pe-now  2>&1
MSYS2_ARG_CONV_EXCL='*' adb pull /mnt/esp/EFI/Microsoft/Boot/BCD BCD-esp-now 2>&1
md5sum BCD-pe-now BCD-esp-now 2>/dev/null

case "$MODE" in
  disable)
    echo
    echo "=== disabling duplicate \\EFI on p51 (pe) ==="
    adb shell "ls -d /mnt/pe/EFI.off 2>/dev/null && echo already-disabled"
    adb shell "mv /mnt/pe/EFI /mnt/pe/EFI.off 2>&1 && echo renamed-ok"
    adb shell "ls -la /mnt/pe 2>&1 | head -20"
    ;;
  restore)
    echo
    echo "=== restoring \\EFI on p51 (pe) ==="
    adb shell "mv /mnt/pe/EFI.off /mnt/pe/EFI 2>&1 && echo restored-ok"
    ;;
esac

adb shell "umount /mnt/pe 2>/dev/null; umount /mnt/esp 2>/dev/null; sync"
echo
echo "=== done ==="
