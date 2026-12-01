#!/usr/bin/env bash
# deploy-msc.sh - pasang driver ke partisi Windows lewat eMMC mass-storage.
#
# Kenapa lewat MSC, bukan lewat mount NTFS di TWRP?
#   Driver NTFS di kernel TWRP menolak mount read-write selama restart page
#   $LogFile belum bersih ("$LogFile is not clean. Mounting read-only"),
#   dan ntfs-3g di /data/libtwrp selalu segfault di recovery ini.
#   Dengan /sbin/msc, seluruh eMMC tampil sebagai disk USB di PC, dan Windows
#   di PC punya driver NTFS penuh yang bisa mount read-write.
#
# Tiga jebakan yang sudah dilewati (JANGAN diulang):
#
#   1. SELinux memblokir proses file-storage membaca /dev/block/mmcblk0.
#      Gejalanya di PC: "Data error (cyclic redundancy check)" saat baca
#      sektor 0, padahal LUN sudah terpasang benar.
#      -> wajib `setenforce 0` sebelum host membaca.
#
#   2. Volume yang di-mount Windows di PC bersifat "timpa ditolak":
#      membuat file baru OK, menghapus OK, tapi MENIMPA file lama ditolak
#      walau owner sudah diambil alih dan FullControl sudah diberikan.
#      -> jangan coba timpa. Hapus dulu, baru buat.
#
#   3. /sbin/msc bawaan menghapus symlink f1 (ADB) lalu menautkannya lagi,
#      tapi init merebutnya kembali, jadi ADB mati dan LUN tidak pernah
#      tersambung. -> pakai msc_go.sh yang melepas ikatan UDC dulu.
#
# Pakai:
#   bash 14-driver-build/deploy-msc.sh install
#   bash 14-driver-build/deploy-msc.sh read-diag
#   bash 14-driver-build/deploy-msc.sh restore

set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BLD="$ROOT/14-driver-build"
SYS="$BLD/out/tissot_touch.sys"
ORIG="$BLD/deploy/cdrom.sys.orig"
DEST_NAME="cdrom.sys"
TMPHIVE="$BLD/deploy/SYSTEM"

export MSYS_NO_PATHCONV=1

say() { printf '%s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# ------------------------------------------------------------------ adb helpers

need_recovery() {
  local s
  s=$(adb get-state 2>/dev/null || true)
  [ "$s" = "recovery" ] || die "device tidak di TWRP (state=$s). Boot TWRP dulu:
   fastboot boot 04-woa/OrangeFox-R12.0-Enchanted-tissot-msc.img"
}

# aktifkan mass-storage: SELinux off + msc_go.sh detached
start_msc() {
  say "== aktifkan mass-storage =="
  adb shell "setenforce 0; getenforce" | tail -1
  # /tmp di TWRP adalah tmpfs yang dibuat ulang; /data persisten.
  adb push "$ROOT/02-scripts/msc_go.sh" /data/msc_go.sh >/dev/null 2>&1 \
    || die "gagal push msc_go.sh"
  adb shell "chmod 755 /data/msc_go.sh"
  adb shell "setsid /data/msc_go.sh < /dev/null > /dev/null 2>&1 &" >/dev/null 2>&1 || true
  say "  menunggu host mengenali disk..."
  sleep 10
  adb shell "tail -4 /data/msc_go.log 2>/dev/null" | sed 's/^/  /'
}

# PS: cari drive letter partisi Windows (label WINTISSOT)
ps_find_drive() {
  pwsh_exists=1
}

# ------------------------------------------------------------------- PowerShell

PS() { powershell.exe -NoProfile -NonInteractive -Command "$1" 2>&1; }

drive_letter() {
  PS "(Get-Volume | Where-Object { \$_.FileSystemLabel -eq 'WINTISSOT' } | Select-Object -First 1).DriveLetter"
}

# ------------------------------------------------------------------------ install

cmd_install() {
  need_recovery
  [ -f "$SYS" ] || die "driver belum dibuild: $SYS"

  start_msc

  local dl
  dl=$(drive_letter | tr -d ' \r\n')
  [ -n "$dl" ] || die "partisi WINTISSOT tidak muncul di PC. Cek:
   - adb shell dmesg | grep -i avc     (SELinux masih blokir?)
   - PowerShell: Get-Disk                (disk USB muncul?)"
  say "  drive: $dl:"

  # backup asli ke PC (bukan ke volume, karena menimpa ditolak di sana)
  if [ ! -f "$ORIG" ]; then
    say "== cadangkan $DEST_NAME asli ke PC =="
    PS "Copy-Item -LiteralPath '${dl}:\\Windows\\System32\\drivers\\$DEST_NAME' -Destination '$ORIG' -Force" >/dev/null
    [ -f "$ORIG" ] || die "gagal mencadangkan"
    say "  -> $ORIG ($(stat -c%s "$ORIG") byte)"
  else
    say "  cadangan sudah ada: $ORIG"
  fi

  say "== pasang driver (hapus dulu, baru buat) =="
  # Menimpa file lama DITOLAK walau ACL sudah diperbaiki. Hapus lalu buat.
  PS "\$d='${dl}:\\Windows\\System32\\drivers'
      Remove-Item -LiteralPath \"\$d\\$DEST_NAME\" -Force -ErrorAction SilentlyContinue
      if (Test-Path \"\$d\\$DEST_NAME\") { throw 'gagal menghapus file lama' }
      Copy-Item -LiteralPath '$SYS' -Destination \"\$d\\$DEST_NAME\" -Force"

  say "== verifikasi =="
  local a b
  a=$(sha256sum "$SYS" | cut -d' ' -f1)
  b=$(PS "(Get-FileHash -LiteralPath '${dl}:\\Windows\\System32\\drivers\\$DEST_NAME' -Algorithm SHA256).Hash" | tr -d ' \r\n' | tr 'A-Z' 'a-z')
  say "  lokal  : $a"
  say "  device : $b"
  [ "$a" = "$b" ] || die "hash tidak cocok"

  say "== flush + lepas volume =="
  PS "Write-VolumeCache -DriveLetter $dl -ErrorAction SilentlyContinue" >/dev/null
  PS "Remove-PartitionAccessPath -DiskNumber (Get-Partition -DriveLetter $dl).DiskNumber -PartitionNumber (Get-Partition -DriveLetter $dl).PartitionNumber -AccessPath '${dl}:\\'" >/dev/null
  adb shell "sync"
  say "  selesai"
  say ""
  say "OK. Reboot ke Windows, lalu jalankan:"
  say "  bash 14-driver-build/deploy-msc.sh read-diag"
}

# ----------------------------------------------------------------------- restore

cmd_restore() {
  need_recovery
  [ -f "$ORIG" ] || die "cadangan tidak ada: $ORIG"

  start_msc
  local dl
  dl=$(drive_letter | tr -d ' \r\n')
  [ -n "$dl" ] || die "partisi WINTISSOT tidak muncul"

  say "== pulihkan $DEST_NAME asli =="
  PS "\$d='${dl}:\\Windows\\System32\\drivers'
      Remove-Item -LiteralPath \"\$d\\$DEST_NAME\" -Force -ErrorAction SilentlyContinue
      Copy-Item -LiteralPath '$ORIG' -Destination \"\$d\\$DEST_NAME\" -Force"

  local a b
  a=$(sha256sum "$ORIG" | cut -d' ' -f1)
  b=$(PS "(Get-FileHash -LiteralPath '${dl}:\\Windows\\System32\\drivers\\$DEST_NAME' -Algorithm SHA256).Hash" | tr -d ' \r\n' | tr 'A-Z' 'a-z')
  say "  cadangan : $a"
  say "  device   : $b"
  [ "$a" = "$b" ] && say "  cocok" || die "hash tidak cocok"

  PS "Write-VolumeCache -DriveLetter $dl -ErrorAction SilentlyContinue" >/dev/null
  PS "Remove-PartitionAccessPath -DiskNumber (Get-Partition -DriveLetter $dl).DiskNumber -PartitionNumber (Get-Partition -DriveLetter $dl).PartitionNumber -AccessPath '${dl}:\\'" >/dev/null
  adb shell "sync"
  say "  dipulihkan"
}

# --------------------------------------------------------------------- read-diag

cmd_read_diag() {
  need_recovery
  start_msc
  local dl
  dl=$(drive_letter | tr -d ' \r\n')
  [ -n "$dl" ] || die "partisi WINTISSOT tidak muncul"

  say "== ambil SYSTEM hive =="
  mkdir -p "$BLD/deploy"
  PS "Copy-Item -LiteralPath '${dl}:\\Windows\\System32\\config\\SYSTEM' -Destination '$TMPHIVE' -Force" >/dev/null
  [ -f "$TMPHIVE" ] || die "gagal menyalin hive"
  say "  $(stat -c%s "$TMPHIVE") byte"
  PS "Write-VolumeCache -DriveLetter $dl -ErrorAction SilentlyContinue" >/dev/null

  say ""
  say "################ hasil probe touch ################"
  python "$BLD/read-diag.py" "$TMPHIVE" || true

  say ""
  say "################ Device Manager (Enum) ################"
  python "$BLD/read-enum.py" "$TMPHIVE" 2>&1 | tail -40 || true
}

# panen lengkap: hive + driver yang terpasang + log setupapi kalau ada
cmd_collect() {
  need_recovery
  start_msc
  local dl out
  dl=$(drive_letter | tr -d ' \r\n')
  [ -n "$dl" ] || die "partisi WINTISSOT tidak muncul"
  out="$BLD/deploy"
  mkdir -p "$out"

  say "== salin berkas diagnostik =="
  PS "Copy-Item -LiteralPath '${dl}:\\Windows\\System32\\config\\SYSTEM' -Destination '$out\\SYSTEM' -Force" >/dev/null
  say "  SYSTEM : $(stat -c%s "$out/SYSTEM" 2>/dev/null || echo gagal) byte"

  # log setupapi hari terakhir: di sinilah Windows mencatat kenapa device gagal
  PS "\$f = Get-ChildItem '${dl}:\\Windows\\INF\\setupapi*.log' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
      if (\$f) { Copy-Item -LiteralPath \$f.FullName -Destination '$out\\setupapi.log' -Force; Write-Output \$f.Name }" 2>&1 | sed 's/^/  /'
  if [ -f "$out/setupapi.log" ]; then
    say "  setupapi: $(stat -c%s "$out/setupapi.log") byte"
  fi
  PS "Write-VolumeCache -DriveLetter $dl -ErrorAction SilentlyContinue" >/dev/null

  say ""
  say "################ touch ################"
  python "$BLD/read-diag.py" "$out/SYSTEM" || true
  say ""
  say "################ device manager ################"
  python "$BLD/read-enum.py" "$out/SYSTEM" 2>&1 | tail -45 || true
  say ""
  say "################ service USB di registry ################"
  python "$BLD/read-service.py" "$out/SYSTEM" 2>/dev/null || true
}

case "${1:-}" in
  install)   cmd_install ;;
  restore)   cmd_restore ;;
  read-diag) cmd_read_diag ;;
  collect)   cmd_collect ;;
  msc)       need_recovery; start_msc ;;
  *) say "pakai: $0 {install|restore|read-diag|collect|msc}"; exit 2 ;;
esac
