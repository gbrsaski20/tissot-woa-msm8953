# CLAUDE.md — dibaca otomatis saat membuka project ini

> **Baca file ini dulu, lalu `HANDOFF-OTG-TOUCH-v2-CLAUDE.md` (versi TERBARU,
> lebih akurat), lalu `HANDOFF-OTG-TOUCH.md` (versi awal), lalu `MEMORY.md`**
> (bagian §6, §12, §13, §33, §34, §35). Jangan menyentuh HP sebelum semuanya terbaca.
>
> Kalau dua handoff bertentangan, **pakai versi v2** — di §35 MEMORY.md ada daftar
> koreksinya.

## Proyek

Menjalankan **Windows 11 ARM64** di Xiaomi Mi A1 (`tissot`, MSM8953 / Snapdragon 625,
ARM64) dengan EDK2 UEFI **custom**. UEFI **hanya** dijalankan lewat
`fastboot boot <img>` — tidak pernah di-flash permanen.

## Aturan keras (TIDAK boleh dilanggar)

1. **Jangan `fastboot flash`.** Hanya `fastboot boot <img>`.
2. **Jangan ubah GPT / partisi.** Layout final:
   - p51 `pe` FAT32 @ LBA **59596800** (2000 MiB)
   - p52 `esp` FAT32 @ LBA **58593281** (489 MiB)
   - p53 `win` NTFS @ LBA **63692800**
   - disk GUID `98101b32-bbe2-4bf2-a06e-2bb33d000c20`
3. **Jangan hapus** `04-woa/backup-tissot-20261127/`.
4. Tulis ke eMMC dari UEFI hanya di atas `WRITE_FLOOR_LBA 58593281`.
5. Semua kompilasi **dari PowerShell**, bukan bash MSYS2.

## Status terakhir (2026-11-28 18:22)

| Hal | Status |
|---|---|
| eMMC baca (8-bit HS 50 MHz, ADMA2), GPT 53 partisi | ✅ jalan |
| `0xc000000d` Windows Boot Manager | ✅ **fixed** (`MSG_EMMC_DP 0x1D` → `VenHw`) |
| WinPE boot | ✅ jalan (`InstRoot` → `X:\`) |
| `boot.wim` p51 + p52, `install.esd` p53 | ✅ terpasang |
| `startnet.cmd` | ⚠️ versi baru sudah ditulis tapi **belum dipasang** |
| **USB OTG** | ❌ mati — `UsbBusDxe`/`UsbMouseDxe`/`UsbMassStorageDxe` **ada**, tapi **tidak ada `XhciDxe`, `UsbKbDxe`, atau driver DWC3** |
| **Touchscreen FT5435** | ❌ mati — I2C ACK + `TD_STATUS>0` terbukti, state tidak sampai ke GUI |
| Input apa pun di WinPE | ❌ tidak bisa mengetik (OTO mati + touch mati) |

## Tugas yang diminta sekarang

Kerjakan **OTG dan touchscreen dulu**, sesuai permintaan user.
Buka **`HANDOFF-OTG-TOUCH.md`** — dokumen 556 baris, self-contained, berisi:

- alamat hardware hasil baca DTB asli (DWC3 `0x07000000`, QUSB2 PHY `0x00079000`,
  tabel init PHY 11 pasangan value/offset, dll)
- rencana `TissotUsbDxe` + `XhciDxe`/`UsbBusDxe`/`UsbKbDxe` lewat
  `NonDiscoverablePciDeviceDxe`
- jebakan VBUS (PMI8940 SPMI) dan clock/regulator
- riwayat lengkap touch FT5435 + **peringatan: uji ulang `keyfix28` dulu,
  jangan langsung ubah kode**
- definisi selesai, toolchain, dan urutan kerja yang paling murah

### Urutan yang disarankan (dari dokumen itu)

1. **Touch dulu, 1 build**: uji ulang `keyfix28` + indikator
   `ActiveButtons != 0`. Kalau putih → touch sudah selesai, jangan sentuh I2C lagi.
2. **OTG dengan hub USB bertenaga** — jangan tunggu driver VBUS/PMIC.
   Kalau keyboard hidup lewat hub, xHCI sudah benar; sisa pekerjaan hanya VBUS.
3. Baru kerjakan SMB charger / SPMI untuk VBUS kalau langkah 2 lolos.

## Fakta yang sering bikin orang salah arah

- **Tidak ada serial console.** Semua hasil uji harus **digambar di layar**
  pakai `EFI_GRAPHICS_OUTPUT_PROTOCOL->Blt` (pola ada di
  `01-source/TissotKeyDxe.c` → `TissotDiagDraw`, dan `TissotEmmcDiagDxe.c`).
- `VirtualKeyboardDxe` di FDF **bukan** keyboard layar — cuma jembatan tombol
  fastboot → `SimpleTextIn`. Tidak ada on-screen keyboard di UEFI Shell.
- **`mountvol W: \\?\Volume{GUID-GPT}\` tidak pernah bekerja.** GUID partisi GPT
  ≠ volume GUID Windows. Pakai `diskpart`.
- **Jangan pakai `MSG_EMMC_DP (0x1D)`** — parser Windows tidak mengenalnya →
  `0xc000000d`. Pakai `VenHw`.
- **Jangan install `SimplePointer`** untuk touch; pakai `AbsolutePointer`.
- Jangan menambal FFS di image jadi untuk menambah driver baru — FVMAIN penuh.
  Tambah `INF` ke `tissot.fdf.inc` + `tissot.dsc`, lalu **build penuh**.
- `adb pull/push /mnt/...` dari bash MSYS2 ter-mangle → `export MSYS_NO_PATHCONV=1`.

## Path penting

```
MEMORY.md                         riwayat lengkap (2290 baris)
HANDOFF-OTG-TOUCH.md              tugas kamu sekarang (556 baris)
01-source/TissotKeyDxe.c          tombol + touch FT5435 + diagnostik layar
07-sdcc/TissotSdccDxe.c           pola NonDiscoverablePciDevice → tiru untuk USB
07-sdcc/tissot.fdf.inc            tambahkan INF driver di sini
07-sdcc/tissot.dsc                dan di sini
full/tissot.dtb                   sumber kebenaran semua alamat hardware
full/work/edk2-msm/               tree build sebenarnya
full/work/edk2-msm/Common/edk2/   EDK2 upstream (MdeModulePkg/Bus/Usb/... ada)
04-woa/winpe/_cfg/.../startnet.cmd  skrip installer baru (belum dipasang)
09-emmcdrv/tissot-emmc-driver/    driver eMMC aktif + build_keyfix51.py/verify_kf51.py
02-scripts/fdt_props.py           parser DTB baru
```

## Perintah cepat

```bash
# baca properti DTB
python 02-scripts/fdt_props.py full/tissot.dtb "ssusb|dwc3|qusb|ssphy"
python 02-scripts/fdt_props.py full/tissot.dtb "focaltech|i2c@78b7000"

# kirim image ke HP (JANGAN flash)
fastboot boot boot-tissot-debug-keyfix52-venhw.img

# verifikasi image sebelum dikirim: ikuti pola verify_kf51.py
```

## Catatan terakhir

Instalasi Windows sebenarnya **tidak membutuhkan input** — `startnet.cmd` otomatis.
Blocker terakhirnya adalah bug `mountvol` yang sudah diperbaiki; cukup satu siklus
recovery untuk memasang `boot.wim` baru. OTG/touch adalah investasi agar debugging
berikutnya tidak lagi butuh foto layar terus-menerus.
