#!/usr/bin/env bash
# Full audit of the two FAT32 partitions that both contain \EFI (p51 "pe" and p52 "esp").
# Run while the phone is in OrangeFox/TWRP recovery with ADB enabled.
# Read-only: it only mounts, lists and pulls. Nothing is written to the device.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$HERE/esp-audit"
mkdir -p "$OUT"
cd "$OUT"

echo "=== waiting for adb ==="
adb wait-for-device
adb shell 'id' 2>&1 | head -2

mount_one() {   # $1=partition node  $2=mountpoint
  adb shell "mkdir -p $2; umount $2 2>/dev/null; mount -t vfat -o rw,utf8 /dev/block/$1 $2 2>&1 || mount -t vfat -o ro,utf8 /dev/block/$1 $2 2>&1 || echo MOUNT_FAIL_$1"
  adb shell "df -h $2 2>&1"
}

echo
echo "=== p51 (pe) -> /mnt/pe ==="
mount_one mmcblk0p51 /mnt/pe
echo "=== p52 (esp) -> /mnt/esp ==="
mount_one mmcblk0p52 /mnt/esp

for mp in /mnt/pe /mnt/esp; do
  tag=$(basename "$mp")
  echo
  echo "############ $mp ############"
  echo "--- top level ---"
  adb shell "ls -la $mp 2>&1"
  echo "--- EFI tree ---"
  adb shell "find $mp/EFI -maxdepth 4 2>/dev/null | head -60"
  echo "--- sizes of key files ---"
  adb shell "ls -l $mp/EFI/Microsoft/Boot/ 2>&1"
  echo "--- sources / boot ---"
  adb shell "ls -l $mp/sources/ 2>&1; echo ---; ls -l $mp/boot/ 2>&1"
  echo "--- free space ---"
  adb shell "df -k $mp 2>&1"
  echo "--- BCD pull ---"
  MSYS2_ARG_CONV_EXCL='*' adb pull "$mp/EFI/Microsoft/Boot/BCD" "BCD-$tag" 2>&1
  MSYS2_ARG_CONV_EXCL='*' adb pull "$mp/EFI/Microsoft/Boot/bootmgfw.efi" "bootmgfw-$tag.efi" 2>&1
done

echo
echo "=== md5 of pulled BCDs ==="
md5sum BCD-* 2>/dev/null
echo
echo "=== summary ==="
for mp in /mnt/pe /mnt/esp; do
  tag=$(basename "$mp")
  bcd=$(adb shell "stat -c %s $mp/EFI/Microsoft/Boot/BCD 2>/dev/null" | tr -d '\r')
  wim=$(adb shell "stat -c %s $mp/sources/boot.wim 2>/dev/null" | tr -d '\r')
  sdi=$(adb shell "stat -c %s $mp/boot/boot.sdi 2>/dev/null" | tr -d '\r')
  bmg=$(adb shell "stat -c %s $mp/EFI/Microsoft/Boot/bootmgfw.efi 2>/dev/null" | tr -d '\r')
  aa=$(adb shell "stat -c %s $mp/EFI/BOOT/BOOTAA64.EFI 2>/dev/null" | tr -d '\r')
  printf '%-6s BCD=%-8s boot.wim=%-12s boot.sdi=%-8s bootmgfw=%-8s BOOTAA64=%s\n' "$tag" "${bcd:-none}" "${wim:-none}" "${sdi:-none}" "${bmg:-none}" "${aa:-none}"
done
echo
echo "=== done, report in $OUT ==="
