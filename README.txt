========================================================
 TISSOT UEFI — BACKUP PROYEK (FULL)
 Dibuat: 2026-11-26 18:25 (GMT+7)
 Total: 1.65 GB
========================================================

BACA DULU:  MEMORY.md   <-- semua detail, path, angka, sha256, roadmap driver

--------------------------------------------------------
ISI FOLDER
--------------------------------------------------------
MEMORY.md          Dokumen handoff lengkap (17 bagian)
README.txt         File ini

01-source\         Source yang kita modifikasi (akses cepat)
                   - ArmSmcPsciResetSystemLib.c/.inf  (reset + reboot reason)
                   - ResetSystem.c                    (patched, hook reason)
                   - TissotKeyDxe.c/.inf              (driver input + touch)

02-scripts\        Script build & tools
                   - build15.py          builder image utama
                   - build-key-windows.sh build 1 module
                   - build-uefi-windows.sh build full
                   - build-fb-windows.sh  build framebuffer driver
                   - dtb.py, a64dis.py, bootimg-info.py, build14.py

03-images\         Image penting
                   - keyfix2-24bpp.img         BOOT, base menu+shell
                   - keyfix19-reason-fix.img   BOOT, reboot system WORK
                   - keyfix20-diag.img         diagnostik (belum dites)
                   - SHA256SUMS.txt
                   all\                        SEMUA 31 image + SHA256SUMS-all.txt

04-woa\            Bagian buatan-sendiri dari staging pack WOA
                   - tissot-minimal-INTERNAL.xml, tissot-minimal-PE.xml
                   - OfflineUpdater.cmd, OnlineUpdater.cmd

05-logs\           Log build terakhir

full\              SALINAN LENGKAP WORKSPACE (1.48 GB, 68.754 file)
                   - work\         738 MB  source edk2 + edk2-platforms +
                                             SimpleInit + build output
                   - tools\        742 MB  toolchain (clang/zig/basetools)
                                             + woa-tissot pack (379 MB)
                   - scripts\      10 file
                   - .workbuddy-ai\ memory
                   - file root: .gitignore, CHECKLIST.md, README.md, tissot.dtb

--------------------------------------------------------
CARA RESTORE / PINDAH KOMPUTER
--------------------------------------------------------
1. Baca MEMORY.md sampai habis.
2. Copy seluruh isi full\ ke lokasi kerja baru, misalnya:
      C:\Users\<user>\WorkBuddy AI\<tanggal>\tissot-uefi\
   Strukturnya sudah persis sama dengan workspace asli.
3. Toolchain clang/zig sudah ikut di full\tools\ — tidak perlu install ulang.
   Script build memakai path relatif, jadi jalan selama struktur di atas sama.
4. Builder image: copy 02-scripts\build15.py ke
      C:\Users\<user>\WorkBuddyAI\tissot\
   (build15.py memakai path absolut ke Downloads — sesuaikan SRC/OUT di baris atas
    kalau nama user berbeda).
5. Verifikasi image sebelum dipakai: MEMORY.md bagian 11.

--------------------------------------------------------
STATUS SINGKAT
--------------------------------------------------------
JALAN : boot menu + shell, layar 24bpp, power=Enter, volume atas/bawah,
        reboot system.
BELUM : TOUCHSCREEN, driver eMMC/storage, USB, ACPI, PMIC/SPMI/I2C/clock.
DITUNDA: reboot recovery / reboot bootloader.
NANTI : semua driver ditulis sendiri (binary Qualcomm msm8953 tidak ada).
BATAS : Qualcomm tidak pernah rilis driver WOA untuk MSM8953 (termasuk GPU
        Adreno 506) — ini batas keras untuk Windows yang benar-benar usable.

LANGKAH BERIKUTNYA: keyfix22 HANYA kotak hitam+biru = tidak ada ACK I2C.
TEST keyfix23-i2cscan: grid 16x8 di pojok kiri atas (10 detik), PUTIH = ACK.
Alamat = 0x08 + baris*16 + kolom (0-based). Screenshot/laporkan sel putihnya.
Kalau semua abu: I2C bit-bang/pinmux/power rusak → I2C hardware 0x078B7000.
VirtualKeyboardDxe BUKAN keyboard on-screen, jadi jangan diharapkan di Shell.
Setelah touch jalan, baru driver eMMC (SDCC1 0x07824900) lalu ACPI tables.
========================================================
