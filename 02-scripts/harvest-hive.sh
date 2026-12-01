#!/usr/bin/env bash
# harvest-hive.sh - tarik artefak diagnostik dari partisi Windows lewat TWRP.
#
# Pemakaian:
#   bash 02-scripts/harvest-hive.sh <label>
#
# Contoh:
#   bash 02-scripts/harvest-hive.sh after-D3a
#
# Prasyarat: HP sedang di TWRP dan `adb devices` menampilkan device.
# Partisi Windows = /dev/block/mmcblk0p53 (mount read-only ke /mnt/win).
# Gadget MSC TWRP tidak dipakai: gadget-nya rusak (CRC error, Partitions: 0).

set -u

LABEL="${1:-}"
if [ -z "$LABEL" ]; then
  echo "usage: bash 02-scripts/harvest-hive.sh <label>" >&2
  echo "contoh: bash 02-scripts/harvest-hive.sh after-D3a" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/12-win-drivers/logs"
mkdir -p "$DEST"

# MSYS mengubah path absolut (/mnt/win/...) jadi path Windows. Matikan konversi.
export MSYS_NO_PATHCONV=1

say() { printf '\n=== %s ===\n' "$1"; }

say "cek device"
adb devices
if ! adb devices | grep -q $'\tdevice$'; then
  echo "TIDAK ADA DEVICE. Pastikan HP di TWRP dan USB tersambung." >&2
  exit 1
fi

say "mount partisi Windows (read-only)"
adb shell "mkdir -p /mnt/win" >/dev/null 2>&1
adb shell "umount /mnt/win" >/dev/null 2>&1
adb shell "mount -t ntfs -o ro /dev/block/mmcblk0p53 /mnt/win" 2>&1
if ! adb shell "ls /mnt/win/Windows/System32/config/SYSTEM" >/dev/null 2>&1; then
  echo "GAGAL: SYSTEM hive tidak terlihat di /mnt/win." >&2
  echo "Cek manual: adb shell 'ls /mnt/win'" >&2
  exit 1
fi

pull() {
  local src="$1" dst="$2"
  if adb shell "test -f $src" >/dev/null 2>&1; then
    adb pull "$src" "$dst" 2>&1 | tail -1
  else
    echo "  (tidak ada) $src"
  fi
}

say "tarik SYSTEM hive"
pull "/mnt/win/Windows/System32/config/SYSTEM" "$DEST/SYSTEM-$LABEL.hive"

say "tarik event log System"
pull "/mnt/win/Windows/System32/winevt/Logs/System.evtx" "$DEST/System-$LABEL.evtx"

say "tarik setupapi.dev.log"
pull "/mnt/win/Windows/INF/setupapi.dev.log" "$DEST/setupapi-$LABEL.log"

say "tarik minidump (kalau ada)"
adb shell "ls /mnt/win/Windows/Minidump 2>/dev/null" | tr -d '\r' | while read -r f; do
  case "$f" in
    *.dmp) adb pull "/mnt/win/Windows/Minidump/$f" "$DEST/Minidump-$LABEL-$f" 2>&1 | tail -1 ;;
  esac
done

say "unmount"
adb shell "umount /mnt/win" 2>&1

say "hasil"
ls -la "$DEST" | grep -i "$LABEL" || true

say "hash"
for f in "$DEST"/*"$LABEL"*; do
  [ -f "$f" ] && sha256sum "$f"
done

say "analisa hive (read-only)"
if [ -f "$DEST/SYSTEM-$LABEL.hive" ]; then
  python "$ROOT/12-win-drivers/check-hive-offline.py" "$DEST/SYSTEM-$LABEL.hive" 2>&1
fi

echo
echo "Selesai. Label: $LABEL"
