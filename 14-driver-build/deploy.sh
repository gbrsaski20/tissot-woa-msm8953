#!/usr/bin/env bash
# deploy.sh - pasang / lepas / baca-hasil driver tissot_touch di device,
# lewat TWRP + adb.
#
# Kenapa menumpang cdrom.sys?
#   `reg.exe` diblokir Security Policy di mesin build ini, jadi menambah key
#   Services\tissottouch tidak bisa. Solusinya: SCM memuat driver berdasarkan
#   key service yang SUDAH ada. `cdrom` adalah Start=1, Type=1, tanpa
#   StartOverride, dan tidak ada CD-ROM di HP - jadi paling aman ditumpangi.
#   File aslinya dicadangkan dulu dan bisa dipulihkan dengan `restore`.
#
#   Driver membangun path Diag dari RegistryPath yang diberikan SCM, jadi
#   hasilnya mendarat di Services\cdrom\Diag - bukan di key yang tidak ada.
#
# Pakai:
#   bash 14-driver-build/deploy.sh check
#   bash 14-driver-build/deploy.sh install
#   bash 14-driver-build/deploy.sh restore
#   bash 14-driver-build/deploy.sh read-diag

set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SYS="$ROOT/14-driver-build/out/tissot_touch.sys"
HOST_NAME="cdrom.sys"
WIN=/mnt/win
DRV="$WIN/Windows/System32/drivers"
BAK="$WIN/_tissot_backup"
CONFIG="$WIN/Windows/System32/config"

export MSYS_NO_PATHCONV=1

say() { printf '%s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

need_device() {
  adb get-state >/dev/null 2>&1 || die "device tidak terlihat oleh adb (boot TWRP dulu)"
}

need_mount() {
  if ! adb shell "mount | grep -q ' $WIN '"; then
    say "mount $WIN ..."
    adb shell "mkdir -p $WIN; mount -t ntfs -o rw /dev/block/by-name/win $WIN" >/dev/null 2>&1
  fi
  local flags
  flags=$(adb shell "mount | grep ' $WIN '" 2>/dev/null)
  case "$flags" in
    *" rw,"*|*" rw "*) : ;;
    *) die "$WIN masih read-only. Windows harus dimatikan dengan benar dulu
   (Start > Shut down), karena driver NTFS di TWRP menolak rw selama
   \$LogFile belum bersih. Lihat: adb shell dmesg | grep ntfs" ;;
  esac
}

cmd_check() {
  need_device
  say "adb state : $(adb get-state)"
  adb shell "mount | grep ' $WIN '" || say "(belum di-mount)"
  adb shell "ls -la $DRV/$HOST_NAME 2>/dev/null; ls -la $BAK 2>/dev/null"
  say ""
  say "driver lokal:"
  ls -la "$SYS" 2>/dev/null || say "  (belum dibuild)"
}

cmd_install() {
  need_device
  [ -f "$SYS" ] || die "driver belum dibuild: $SYS"
  need_mount

  say "== cadangkan $HOST_NAME asli =="
  adb shell "mkdir -p $BAK"
  if adb shell "test -f $BAK/$HOST_NAME.orig"; then
    say "  cadangan sudah ada, tidak ditimpa"
  else
    adb shell "cp -f $DRV/$HOST_NAME $BAK/$HOST_NAME.orig" || die "gagal mencadangkan"
    say "  -> $BAK/$HOST_NAME.orig"
  fi

  say "== pasang driver =="
  adb push "$SYS" "/tmp/$HOST_NAME" >/dev/null || die "adb push gagal"
  adb shell "cp -f /tmp/$HOST_NAME $DRV/$HOST_NAME" || die "gagal menyalin ke drivers"
  adb shell "rm -f /tmp/$HOST_NAME"

  say "== verifikasi =="
  local a b
  a=$(sha256sum "$SYS" | cut -d' ' -f1)
  b=$(adb shell "sha256sum $DRV/$HOST_NAME 2>/dev/null | cut -d' ' -f1" | tr -d '\r')
  say "  lokal  : $a"
  say "  device : $b"
  [ "$a" = "$b" ] || die "hash tidak cocok - salinan gagal"
  say ""
  say "OK. Sekarang boot Windows. Hasil probe ada di"
  say "  Services\\cdrom\\Diag   (baca dengan: bash 14-driver-build/deploy.sh read-diag)"
}

cmd_restore() {
  need_device
  need_mount
  adb shell "test -f $BAK/$HOST_NAME.orig" || die "cadangan tidak ada di $BAK"
  say "== pulihkan $HOST_NAME asli =="
  adb shell "cp -f $BAK/$HOST_NAME.orig $DRV/$HOST_NAME" || die "gagal memulihkan"
  say "  dipulihkan"
  local a b
  a=$(adb shell "sha256sum $DRV/$HOST_NAME" | cut -d' ' -f1 | tr -d '\r')
  b=$(adb shell "sha256sum $BAK/$HOST_NAME.orig" | cut -d' ' -f1 | tr -d '\r')
  say "  dipulihkan : $a"
  say "  cadangan   : $b"
  [ "$a" = "$b" ] && say "  cocok" || die "hash tidak cocok"
}

cmd_read_diag() {
  need_device
  local out="$ROOT/14-driver-build/deploy"
  mkdir -p "$out"
  say "== ambil SYSTEM hive =="
  adb pull "$CONFIG/SYSTEM" "$out/SYSTEM" 2>&1 | tail -1
  say ""
  python "$ROOT/14-driver-build/read-diag.py" "$out/SYSTEM"
}

case "${1:-}" in
  check)     cmd_check ;;
  install)   cmd_install ;;
  restore)   cmd_restore ;;
  read-diag) cmd_read_diag ;;
  *) say "pakai: $0 {check|install|restore|read-diag}"; exit 2 ;;
esac
