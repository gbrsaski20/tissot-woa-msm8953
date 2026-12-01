#!/usr/bin/env bash
# build-uefi-fixed.sh - bangun firmware UEFI tissot (32 MB FD + boot.img)
#
# Kenapa script ini ada
# ---------------------
# `02-scripts/build-uefi-windows.sh` mengasumsikan `work/edk2-msm` dan
# toolchain nuget yang tidak ada di mesin ini. Yang benar-benar bisa
# dibangun adalah `full/work/edk2-msm`, dengan dua penyesuaian:
#
#   1. Toolchain memakai clang.exe native (LLVM-MinGW), BUKAN wrapper bash
#      `full/tools/win/bin/clang`. Wrapper itu memanggil zig-tool.py yang
#      rapuh dan membuat make gagal dengan pesan "'""' is not recognized".
#
#   2. `aarch64-linux-gnu-gcc` (dipakai BootShim) belum ada, jadi dibuat
#      shim di toolshim/ yang meneruskan ke clang.exe --target=aarch64-linux-gnu.
#
# Tanpa kedua hal itu, build selalu berhenti di CompilerIntrinsicsLib atau
# BootShim - dan itu bukan kesalahan kode kita.
#
# Pakai:
#   bash 02-scripts/build-uefi-fixed.sh            # RELEASE
#   bash 02-scripts/build-uefi-fixed.sh DEBUG      # DEBUG

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
EDK="$ROOT/full/work/edk2-msm"
SHIM="$ROOT/toolshim"
LLVM="/c/Users/Administrator/AppData/Local/Microsoft/WinGet/Packages/MartinStorsjo.LLVM-MinGW.UCRT_Microsoft.Winget.Source_8wekyb3d8bbwe/llvm-mingw-20261117-ucrt-x86_64/bin"
MODE="${1:-RELEASE}"

if [ ! -d "$EDK" ]; then
  echo "ERROR: $EDK tidak ada." >&2
  echo "Sumber EDK2 tissot yang bisa dibangun ada di full/work/edk2-msm." >&2
  exit 1
fi

# ---------------------------------------------------------------- shim toolchain

mkdir -p "$SHIM"

# BootShim Makefile memanggil nama ini; teruskan ke clang native.
cat > "$SHIM/aarch64-linux-gnu-gcc" <<EOF
#!/bin/sh
exec "$LLVM/clang.exe" --target=aarch64-linux-gnu "\$@"
EOF

cat > "$SHIM/aarch64-linux-gnu-objcopy" <<EOF
#!/bin/sh
exec "$LLVM/llvm-objcopy.exe" "\$@"
EOF

chmod +x "$SHIM/aarch64-linux-gnu-gcc" "$SHIM/aarch64-linux-gnu-objcopy"

# ------------------------------------------------------------------------ build

export PATH="$SHIM:$EDK/Common/edk2/BaseTools/BinWrappers/PosixLike:$ROOT/full/tools/win/make/bin:$LLVM:$PATH"
export PYTHON_COMMAND=python
# BaseTools sudah terbangun. Self-test-nya (TianoCompress/Lzma) gagal di
# Windows dan membuat `make -C BaseTools` keluar != 0, padahal alatnya ada.
export SKIP_BASETOOLS=1

cd "$EDK"
echo "== build $MODE =="
bash build.sh -d tissot -r "$MODE" --skip-rootfs-gen 2>&1 | tail -20

OUT="$EDK/boot-tissot.img"
if [ -f "$OUT" ]; then
  echo
  echo "== hasil =="
  ls -la "$OUT"
  echo
  echo "Verifikasi cepat:"
  python - "$OUT" <<'PY'
import sys, zlib, struct
p = sys.argv[1]
d = open(p, 'rb').read()
ks = struct.unpack_from('<I', d, 8)[0]
o = zlib.decompressobj(16 + zlib.MAX_WBITS)
body = o.decompress(d[0x800:0x800 + ks])
print('  kernel gz   :', ks)
print('  decompressed:', len(body))
print('  _FVH        :', body.count(b'_FVH'))
print('  CHGR_CFG    :', b'CHGR_CFG' in body)
PY
else
  echo "GAGAL: $OUT tidak dihasilkan." >&2
  exit 1
fi
