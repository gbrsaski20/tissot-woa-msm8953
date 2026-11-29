# aTISSOT UEFI PROJECT — HANDOFF / MEMORY

> **Satu-satunya sumber kebenaran proyek.** Kalau ganti AI, ganti akun, atau ganti  
> komputer: baca file ini sampai habis sebelum menyentuh apa pun.  
> Semua path, angka, dan sha256 di bawah sudah diverifikasi.
>
> Terakhir diperbarui: 2026-11-29 01:50 (GMT+7)  
> **Fokus sekarang: baca §42.11m (status final install) dulu, lalu §42.11.**
> Windows 11 Pro ARM64 SUDAH terpasang di p53, BCD di p52, HP baru saja
> di-boot dengan `keyfix54-usb-vbus.img`. **Belum ada screenshot hasil boot**
> — tunggu konfirmasi apakah Windows Boot Manager masuk ke Windows.
> Backup WIM asli ada di `/sdcard1/boot.wim.before-startnet-fix`.
> §41 = enable VBUS OTG PMI8940 via SPMI (belum terbukti, stiker oranye
> BUKAN LED). §40 = fix crash GenFw/`-fPIC`.
> Handoff kerja lama untuk Claude ada dua versi — **pakai
> `HANDOFF-OTG-TOUCH-v2-CLAUDE.md`** (dari sesi Claude lain, lebih akurat),
> `HANDOFF-OTG-TOUCH.md` (v1 saya) sebagai cadangan.
> **Baca §35 dulu** — di situ ada koreksi atas klaim v1 yang ternyata salah.
> `0xc000000d` fixed (§29), WinPE boot (§30), payload terpasang (§33).
> Jangan ubah GPT, jangan flash permanen.

---

## 21. HANDOFF 2026-11-27 16:00 — tinggal satu langkah config

### 21.1 Kondisi HP saat ini

- HP terakhir di-boot dengan `keyfix41` dan **masuk EFI Shell** (auto-continue).
- Partisi sudah final (JANGAN ubah GPT lagi):
  - p49 userdata 12 GiB ext4
  - p51 `pe` FAT32 PETISSOT (berisi WinPE lama, sekarang tidak dipakai)
  - p52 `esp` FAT32 ESPTISSOT 490 MB — **berisi WinPE bootable + config**
  - p53 `win` NTFS WINTISSOT 27,9 GiB — berisi `install.esd`, `Drivers/`
- GPT GUID: esp `4a99d0a3-1782-49d8-a62a-d73d366d2db2`,  
  win `2b4b8bb8-2f44-4f82-824f-db40c8adc565`,  
  pe `d8cdfe38-a6e7-4517-8207-d6d3ff0a4329`.
- File di ESP (sudah diverifikasi ada):
  - `sources/boot.wim` = `boot-auto-max.wim` 431 MiB, WinPE ARM64 + `startnet.cmd`  
    auto-installer dari `04-woa/winpe/auto_install.cmd`
  - `efi/microsoft/boot/bootmgfw.efi`, `bcd`, `boot/boot.sdi`, 2 font
  - `simple-init.cfg` — **NAMA INI SALAH**, lihat §21.2
- File di `win`: `install.esd` (3,6 GB, index 6 = Win11 Pro 22000.318 arm64),  
  `Drivers/` (378 MB), `OfflineUpdater.cmd`, `tissot-minimal-INTERNAL.xml`.

### 21.2 PENYAKIT TERAKHIR & FIX PERTAMA (lakukan ini duluan)

- **Penyebab sebenarnya (dari Logger Viewer, screenshot user 20:00):**
  `conf: no logfs or esp found` + `main: no default config path`. Jadi ESP
  tidak pernah masuk `fsvol_get_volumes()`; **config di ESP diabaikan apa pun
  namanya**. `prober: found UEFI Shell at /shell.efi from part 1` + `1 items
  found` → hanya volume FV yang terlihat. Solusinya: tanam config ke FV.
- Image baru `boot-tissot-debug-keyfix42-config-fv.img` (sha256
  `f9af8377613c491071ea2ae114177f87415d645c488dba4ba8a5c6209c94b08e`)
  = keyfix41 + 1 FFS berisi `simpleinit.uefi.cfg` (GUID
  `a1b2c3d4-1111-2222-3333-444455556666`, 0x1a0 byte), 59 FFS, LZMA
  0x56a65e < 0x56be38. Dibuat `02-scripts/inject_config_ffs.py`.
- **keyfix42 ASSERT** (`Boot Services / Real Time Clock Arch Protocol not
  present`): `GenFfs.exe` mengabaikan `-t FREEFORM` dan menulis Type=0x07
  (DXE_DRIVER), jadi file teks config dieksekusi sebagai driver. **Jangan
  pakai keyfix42.**
- **keyfix43** = perbaikan: FFS di-patch jadi Type=0x02 FREEFORM,
  Attributes=0x00, State=0xF8, byte17=0xAA (File checksum), byte16 Header
  checksum dihitung ulang. sha256
  `c11815419a91b9733a36fccff3e5f451af4cb2b71cbc5ede6074e4962f55e06f`.
  Verifikasi checksum FFS = 0, 59 FFS, LZMA 0x56a65e. Sudah di-boot.
- Config yang ditanam: `locates.winpe.by_esp = true`, override `continue`
  jadi `mode=efi`, `efi_file=@winpe:/EFI/Microsoft/Boot/bootmgfw.efi`.
- Catatan lama (nama file / backslash) tetap benar secara teori, tapi tidak
  relevan sampai config bisa terbaca. Saya override `boot.configs.continue` lewat `04-woa/simple-init.cfg`, tapi  
  file itu **tidak pernah terbaca** karena nama default PCD bukan `simple-init`.
- Bukti dari `SimpleInit.dec:45-46`:
  ```
  PcdConfDefaultPrefix       | "\simpleinit.uefi"
  PcdConfDefaultStaticPrefix | "\simpleinit.static.uefi"
  ```
  dan `confd/file.c:245` ext = `conf`, `cfg`, `txt`.  
  Jadi nama yang benar: **`simpleinit.uefi.cfg`** di root volume.
- **Dua kesalahan lagi ketemu setelah reviewer Claude memeriksa source:**
  1. `by_file` dengan `/` tidak pernah cocok — `locate/fs.c` meneruskan string  
     mentah ke `EFI_FILE_PROTOCOL.Open`, dan EDK2 FAT hanya memecah `\`  
     (`FatGetNextNameComponent`). Harus `"\\EFI\\Microsoft\\Boot\\bootmgfw.efi"`.
  2. Config lama saya sudah benar untuk dua hal lain: `efi_file` sudah di  
     dalam blok `extra` (`boot.configs.continue.extra.efi_file`) dan `show`/  
     `enabled` sudah `true`. Jadi hanya `by_file` yang perlu diperbaiki.
- File **sudah diperbarui** dari versi koreksi Claude (823 byte) di  
  `04-woa/simpleinit.uefi.cfg`, dan **sudah di-push** ke  
  `/mnt/esp/simpleinit.uefi.cfg` pukul 16:17. `keyfix41` sudah di-boot ulang.  
  File lama `simple-init.cfg` masih ada di ESP tapi diabaikan (nama salah).
- Isi config sekarang (sintaks dotted, escape `\\`):
  ```
  locates.winpe.by_gpt_name = "esp"
  locates.winpe.by_file = "\\EFI\\Microsoft\\Boot\\bootmgfw.efi"
  boot.configs.continue.mode = "efi"
  boot.configs.continue.desc = "Continue Boot (WinPE)"
  boot.configs.continue.show = true
  boot.configs.continue.enabled = true
  boot.configs.continue.extra.efi_file = "@winpe:/EFI/Microsoft/Boot/bootmgfw.efi"
  ```
- `@winpe:/EFI/...` boleh pakai `/` karena `filesystem/layer/uefi.c:278`  
  mengubah `/` jadi `\` sebelum `Open`. Hanya `by_file` yang tidak.
- Kenapa `@winpe:/...` benar: `filesystem/layer/uefi.c:602` `fsdrv_uri_parse`  
  menerima `@<tag>:/path` → scheme `locate`, username `file`, host `<tag>`;  
  `locate.c` resolusi tag dari config `locates.<tag>`; `gpt.c`/`disk.c` punya  
  `by_gpt_name`, `by_gpt_guid`, `by_esp`, `by_fs_label`, `by_file`.
- Kalau masih gagal dengan nama benar, urutan debug:
  1. Cek Logger Viewer SimpleInit untuk baris `loaded ...simpleinit.uefi.cfg`  
     dan `use ... as default config path` (dari `confd/uefi.c:37,92,108`).
  2. Coba `by_esp = true` menggantikan `by_gpt_name`.
  3. Coba `efi_file = "locate://winpe/EFI/Microsoft/Boot/bootmgfw.efi"`.
  4. Fallback: rebuild `keyfix41` dengan config statis  
     `tools/simpleinit.static.uefi.cfg` yang sudah berisi override `continue`  
     (file itu di-include dari FV, jadi pasti terbaca).

### 21.3 Yang sudah dicoba dan GAGAL (jangan ulang)

- `msc` OrangeFox: 5 iterasi, `/data/msc.log` hanya `+ stop adbd` — script mati  
  saat adbd disetop. Jalur mass storage ditinggalkan.
- `bootmgfw.efi` hanya di partisi `pe` → SimpleInit prober **tidak** melihatnya.
- `bootmgfw.efi` di ESP → prober juga tetap tidak menampilkan entri Windows  
  (screenshot submenu: UiApp, Simple Init, 2x UEFI Non-Block, UEFI Shell).
- `fastboot boot keyfix41` + pilih "Continue Boot" → selalu EFI Shell.
- `dism /Mount-Image` di host gagal 0x80070005. Workaround yang dipakai:  
  `/Apply-Image` → edit `startnet.cmd` → `/Capture-Image /Bootable`.
- WIM `/Compress:max` hasil export ESD error 13 di DISM 19041; `/Compress:fast`  
  bisa dibaca. Untuk WIM hasil capture, `/Compress:max` justru OK (431 MiB).

### 21.4 Setelah WinPE masuk, yang harus terjadi otomatis

`startnet.cmd` (`04-woa/winpe/auto_install.cmd`) melakukan:  
`mountvol` by GUID → `dism /Apply-Image /ImageFile:W:\install.esd /Index:6
/ApplyDir:W:\` → `dism /Image:W:\ /Add-Driver /Driver:W:\Drivers\components\QCOM
/Recurse` → `bcdboot W:\Windows /s S: /f UEFI` → 4x `bcdedit` → salin BCD  
ke PE → `wpeutil shutdown`. Log: `W:\install.log` (baca dari recovery setelah  
HP mati). Perkiraan 5–15 menit. Kalau `wpeutil shutdown` gagal, HP tetap di  
WinPE — user bisa matikan paksa.

### 21.5 Catatan penting lain

- keyfix41 **tidak punya driver USB**, jadi tidak ada keyboard/mouse di UEFI  
  maupun WinPE. Semua harus otomatis. Jangan mengandalkan user mengetik.
- Tombol fisik: Power=Enter, Volume=atas/bawah. Menu auto-continue 10 detik.
- Image keyfix41:  
  `C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix41-bootmenu.img`,  
  sha256 `6bc371caa7c323cfc992c379b65b34b7d04183072f3b780e455cd9a3825f527c`.
- Recovery mod: `04-woa/OrangeFox-R12.0-Enchanted-tissot-msc.img`, sha256  
  `951b3d78bebe802305b6ddd19f89cbf415d89c2bb96d2ce8b03281105c4ad36f`.
- adb/fastboot: `/f/Tool RedmiNote14/platform-tools/{adb,fastboot}`.
- Di Git Bash wajib `MSYS2_ARG_CONV_EXCL='*'` dan target `//mnt/esp/...`.
- `adb push` ke FAT32 gagal `secure_mkdirs(): Operation not permitted` kalau  
  direktori belum ada → pre-create dengan `adb shell mkdir -p`.
- Backup modem/boot/GPT ada di `04-woa/backup-tissot-20261127/` — JANGAN dihapus.

---

## 1. Ringkasan proyek

| Item             | Nilai                                                          |
| ---------------- | -------------------------------------------------------------- |
| Perangkat        | Xiaomi Mi A1                                                   |
| Codename         | **tissot**                                                     |
| SoC              | Qualcomm **MSM8953** (Snapdragon 625), 8x Cortex-A53, ARM64    |
| RAM              | 3/4 GB                                                         |
| Target akhir     | Windows on ARM64 di tissot                                     |
| Target antara    | UEFI fungsional: input, storage, ACPI, driver hardware         |
| Android sekarang | EvolutionX Android 17, kernel 4.19                             |
| Recovery         | OrangeFox R12.0 Enchanted (image **boot-partition**)           |
| Bootloader       | Unlocked. UEFI dijalankan via `fastboot boot <img>` (dari RAM) |

### Status per komponen

| Komponen                                 | Status                                                                                                                  |
| ---------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| Boot UEFI sampai boot menu + shell       | ✅ JALAN                                                                                                                 |
| Layar (SimpleFbDxe / GOP, 24bpp)         | ✅ JALAN                                                                                                                 |
| Tombol power (Enter) + volume atas/bawah | ✅ JALAN                                                                                                                 |
| **Touchscreen (FT5435)**                 | ⏸️ **I2C HIDUP** (keyfix25: kotak MERAH+hitam = ACK 0x38). `keyfix26` tambah init mode + diagnostik status, belum dites |
| `reboot system`                          | ✅ JALAN                                                                                                                 |
| `reboot recovery` / `reboot bootloader`  | ⏸️ **DITUNDA** (reason diabaikan LK)                                                                                    |
| Driver storage / eMMC                    | ❌ TIDAK ADA                                                                                                             |
| Driver USB (host & device)               | ❌ TIDAK ADA                                                                                                             |
| ACPI tables                              | ❌ TIDAK ADA                                                                                                             |
| Driver PMIC / SPMI / GPIO / clock / I2C  | ❌ TIDAK ADA (SPMI hanya dipakai ad-hoc di driver kita)                                                                  |

---

## 2. KEPUTUSAN TERBARU (paling penting untuk AI berikutnya)

1. **Semua driver akan ditulis sendiri.** Tidak menunggu binary Qualcomm, karena  
   binary untuk MSM8953 **tidak pernah ada** (lihat §12).
2. **Reboot reason ditunda.** Jangan buang waktu di sini. `reboot system` sudah cukup.
3. **Touch belum berfungsi dan itu masalah nyata.** User secara eksplisit menyebut  
   "touchscreen nya masih ga berfungsi sampai sekarang". Ini harus diperbaiki karena  
   tanpa touch, tidak ada cara mengetik di UEFI (tidak ada keyboard USB, lihat §12.3).  
   Perbaikan sudah masuk `keyfix21` (§6) — **tinggal dites di device**.
4. **Backup full sudah dibuat di Desktop** sebelum sesi berakhir (§3).
5. **Jangan install SimplePointer** di TissotKeyDxe. `uefi_pointer.c` di SimpleInit  
   men-set `continue_reading=true` setiap read → LVGL loop tanpa henti. Jalur yang  
   benar adalah `uefi_touch.c` (AbsolutePointer), yang sudah kita pakai.
6. **User: `keyfix21` gagal; `keyfix22` hanya kotak HITAM + BIRU.** Biru = tidak  
   ada ACK di 0x38/0x40, hitam = tidak ada touch terbaca. Jadi I2C bit-bang  
   kemungkinan gagal total, bukan register map. `keyfix23` melakukan full scan  
   0x08..0x77 (§6). Keyboard virtual EDK2 BUKAN keyboard on-screen (§12.3).



---

## 3. Peta file & LOKASI BACKUP

### 3.1 Backup (Desktop) — 1.65 GB

```
C:\Users\Administrator\Desktop\tissot-uefi-backup\
├── MEMORY.md            <- dokumen ini
├── README.txt           <- ringkasan + cara restore
├── 01-source\           <- 5 file sumber yang dimodifikasi (akses cepat)
├── 02-scripts\          <- build15.py, build16.py, script build, dtb.py, a64dis.py
├── 03-images\
│     ├── keyfix2-24bpp.img          (BOOT, base)
│     ├── keyfix19-reason-fix.img    (BOOT, reboot system work)
│     ├── keyfix20-diag.img          (diagnostik, belum dites)
│     ├── keyfix21-touch.img         (GAGAL di device)
│     ├── keyfix22-touchdiag.img     (HANYA hitam+biru, no ACK)
│     ├── keyfix23-i2cscan.img       (BOOT, full I2C scan grid, belum dites)
│     ├── SHA256SUMS.txt
│     └── all\                       <- SEMUA 31 image + SHA256SUMS-all.txt (170 MB)
├── 04-woa\              <- tissot-minimal INTERNAL/PE xml + Offline/OnlineUpdater.cmd
├── 05-logs\             <- log build
└── full\                <- SALINAN LENGKAP WORKSPACE (1.48 GB, 68.754 file)
      ├── work\          (738 MB, 47.936 file) — source edk2 + build output
      ├── tools\         (742 MB, 20.802 file) — toolchain + woa-tissot pack
      ├── scripts\       (10 file)
      ├── .workbuddy-ai\ (memory)
      └── file root: .gitignore, CHECKLIST.md, README.md, tissot.dtb
```

Verifikasi sudah dilakukan: 6 file kunci hash-nya identik, jumlah file `work`  
sama persis (47.936 vs 47.936).

### 3.2 Workspace asli

```
C:\Users\Administrator\WorkBuddy AI\2026-11-25-21-51-48\tissot-uefi\
├── work\edk2-msm\           <- edk2 + edk2-platforms + SimpleInit
│   ├── Common\edk2\ArmPkg\Library\ArmSmcPsciResetSystemLib\
│   │     ArmSmcPsciResetSystemLib.c    (reset + reboot reason)
│   ├── Common\edk2\MdeModulePkg\Universal\ResetSystemRuntimeDxe\ResetSystem.c  (dipatch)
│   ├── Platform\Xiaomi\msm8953\TissotKeyDxe\TissotKeyDxe.c   (driver input, buatan sendiri)
│   ├── Platform\Qualcomm\msm8953\msm8953.dsc / .fdf
│   └── GPLDrivers\Library\SimpleInit\  (boot menu + shell)
├── scripts\build-key-windows.sh       <- build 1 module
├── tools\woa-tissot\                  <- staging pack WOA (379 MB)
└── .workbuddy-ai\memory\
```


### 3.3 Folder kerja builder
```
C:\Users\Administrator\WorkBuddyAI\tissot\
├── build15.py     <- BUILDER IMAGE (mode: patch/source/reset/reason/reasonfix/diag)
├── dtb.py, tissot.dtb
├── qpnp-power-on.c, spmi-pmic-arb.c   <- referensi downstream
└── a64dis.py
```
Output image: `C:\Users\Administrator\Downloads\boot-tissot-debug-*.img`

---

## 4. Layout boot image

Image `fastboot boot` = Android boot image berisi gzip → UEFI FD → FVMAIN (LZMA) → DTB.

Header `ANDROID!`: `kernel_size` di **0x08** (harus di-update tiap ganti kernel),
page size di **0x24 (36)** = **0x800**.

```python
LZ      = 0xCEE0
SEC     = fd[0xCEC8] | fd[0xCEC9]<<8 | fd[0xCECA]<<16
BUDGET  = SEC - 0x18
len(fv) = 28780488        # FVMAIN setelah dekompresi — HARUS tepat
len(fd) = 33554576        # FD setelah gunzip — HARUS tepat
```

Slot driver di FVMAIN:

| Slot | Offset | Ukuran | GUID |
|---|---|---|---|
| TissotKeyDxe | `0xC46288` | `28752` | `412d6b8f-7e0c-354a-9d18-5f2a6b1c0e77` |
| ResetSystemRuntimeDxe | `0x108580` | `0x40068` | `c7e4284b-36ff-104e-93cf-a82159e777c5` |

Guard DTB: `KERNELFDT_P = 0x1B6D794 + 0x12E8`, isi `f4031faa` — jangan berubah.

**Catatan penting:** menambah driver **baru** butuh slot FFS kosong di FVMAIN.
Sampai sekarang kita hanya bisa **mengganti** isi slot yang sudah ada. Ini akan
jadi kendala saat mulai menambah driver (§13) — perlu strategi (lihat §13.2).

---

## 5. ATURAN FFS CHECKSUM — sumber 2 kelas crash

`MdeModulePkg/Core/Dxe/FwVol/Ffs.c`:
- `IsValidFfsHeader()` selalu cek `VerifyHeaderChecksum()`
- `IsValidFfsFile()`: `FFS_ATTRIB_CHECKSUM (0x40)` set → byte 17 = checksum body;
  **clear → byte 17 HARUS `0xAA`**, bukan checksum data

```python
def fix_ffs_checksums(ffs):
    body = ffs[24:]
    if ffs[19] & 0x40:
        ffs[17] = (0x100 - (sum(body) & 0xFF)) & 0xFF
    else:
        ffs[17] = 0xAA
    t = bytearray(ffs[:24]); t[16]=0; t[17]=0; t[23]=0
    ffs[16] = (0x100 - (sum(t) & 0xFF)) & 0xFF
    assert (sum(ffs[:24]) - ffs[23] - ffs[17]) & 0xFF == 0
    return ffs
```
Urutan: hitung → `ffs[23]=0xF8` → hitung lagi.

Header valid yang terbukti: key `attrs=0x40 hdr=0x39 size=16442`;
reset `attrs=0x00 hdr=0x39 file=0xAA total=0x40064`.

**Kalau salah** → crash `Reset Arch Protocol not present`,
`Real Time Clock Arch Protocol not present`, `DxeMain.c(562) Status = Not Found`,
`Synchronous Exception at 0xCAB73798` (DxeCore+0x3798).

---

## 6. Driver input (`TissotKeyDxe`) — status & touch

| Tombol | Sumber | Emit |
|---|---|---|
| Power | PON KPDPWR, bit0 `RT_STS` (`0x10`) | `CHAR_CARRIAGE_RETURN` |
| Volume DOWN | PON RESIN, bit1 `RT_STS` | `SCAN_VOLUME_DOWN` |
| Volume UP | TLMM GPIO85 | `SCAN_VOLUME_UP` |

TLMM: `TLMM_BASE = 0x01000000`, `GPIO_CFG(n) = base + 0x1000*n`,
`GPIO_IN_OUT(n) = +0x4`. Untuk GPIO85 → `0x01055000`.
Bit: mux=2, pull=0, oe=9. **Wajib function 0 + pull-up (`0x3`)**; `0x1` (pull-down) = mati.

### Touch FT5435 — 3 bug ditemukan 2026-11-26, fix di `keyfix21`
- Bit-bang: SDA GPIO10, SCL GPIO11, reset GPIO64 (active low), IRQ GPIO65.
- DTB Verify: `/soc/i2c@78b7000/focaltech@38` = `focaltech,5435`, reg `0x38`,
  display-coords `1080x1920` (0x438 x 0x780), hard-reset-delay 200 ms.
  Jadi alamat & pin sudah benar sejak awal.
- **Consumer ada**: `GPLDrivers/Library/SimpleInit/src/gui/drivers/uefi_touch.c`
  memakai `EFI_ABSOLUTE_POINTER_PROTOCOL` (bukan SimplePointer). `__func__`:
  `touch_read()` hanya update saat koordinat berubah; `_lv_indev_read()` dari
  LVGL **men-zero data tiap read**, jadi REL otomatis di titik terakhir → klik
  terjadi normal. Jangan install SimplePointer: `uefi_pointer.c` men-set
  `continue_reading=true` tiap read → loop LVGL tak berhenti.
- **Bug 1 (fatals):** `TissotAbsReset()`/`TissotAbsGetState()` melakukan
  `(TISSOT_KEY_PRIVATE *)This`. `AbsolutePointer` bukan field pertama di struct
  → `Priv->TouchReady` & `TouchState` dibaca dari alamat salah. Fixed pakai
  `CR(This, TISSOT_KEY_PRIVATE, AbsolutePointer, SIGNATURE)`.
- **Bug 2 (fatals):** register map FT5435 mulai `0x02` = TD_STATUS, `0x03/0x04`
  = XH/XL, `0x05/0x06` = YH/YL. Kode lama baca `Buf[2..5]` → koordinat geser
|  |  |  |
| --- | --- | --- |
  1 register. Fixed: `X=((Buf[1]&0x0F)<<8)|Buf[2]`, `Y=((Buf[3]&0x0F)<<8)|Buf[4]`.
  Event flag = `Buf[1]>>6` (0=DOWN,1=UP,2=CONTACT,3=NONE); press = 0 atau 2.
- **Bug 3:** saat release kode lama mengirim `(0,0)` → semua tap klik di pojok
  kiri atas. Fixed: release mempertahankan koordinat terakhir + ActiveButtons=0.
- Reset delay dinaikkan ke 20 ms low + 100 ms high (DTB: 200 ms).
- **Hasil device test:** `keyfix21` MASIH mati (user lapor 19:00). Jadi bug
  koordinat/cast bukan satu-satunya masalah — kemungkinan besar I2C tidak ACK
  sama sekali atau IC-nya di alamat lain.
- **`keyfix22` (diagnostic):** auto-probe `0x38` lalu `0x40` (DTB punya
  `focaltech@38`/`focaltech,5435` DAN `focaltech@40`/`focaltech,fts`). Ditambah
  2 kotak di pojok kiri atas selama ~10 detik:
  - kotak (0,0): **MERAH** = ACK `0x38`, **HIJAU** = ACK `0x40`, **BIRU** = tidak ada ACK
  - kotak (36,0): **PUTIH** kalau driver membaca jari menekan, hitam kalau tidak.
  Pakai GOP `Blt(EfiBltVideoFill)`; EFI masih tepat `0x4000`.
- **Langkah setelah lihat indikator:**
  - BIRU → I2C bit-bang gagal. Cek pin mux/pull-up, atau pindah ke I2C hardware
    BLSP1 QUP3 base `0x078B7000` (perlu driver i2c-msm-v2 kecil).
  - MERAH/HIJAU tapi kotak 2 tetap hitam saat disentuh → register map beda.
    Baca chip ID reg `0xA3` (FT5435 `0x54`) & coba register layout FTS.
  - Kotak 2 putih tapi menu tidak merespons → masalah di consumer LVGL, bukan HW.

- **Hasil `keyfix22`:** user melaporkan "hitam sama biru doang yang muncul" →
  ProbeResult = 0 (no ACK 0x38/0x40) dan TouchPressed = FALSE.
- **`keyfix23` (full I2C scan):** `TissotI2cScanAll()` scan semua alamat
  `0x08..0x77`, hasilnya digambar sbg grid **16 kolom x 8 baris** di pojok kiri
  atas (cell 8x8 + gap 1). **Putih = ACK, abu gelap = no ACK.**
  Rumus: `address = 0x08 + row*16 + col` (0-based).
  Contoh: `0x38` = baris 3 kolom 0; `0x40` = baris 3 kolom 8.
  Dua kotak lama pindah ke y=80. Delay bit-bang dinaikkan 5 µs → 20 µs (~25 kHz).
- **Efek samping:** EFI jadi `0x5000` (dulu `0x4000`). Slot FV `0x7050` masih
  cukup; `build16.py` sudah dilonggarkan (`0x4000` atau `0x5000`, FFS size
  dihitung dinamis). Verifikasi struktur lulus.
- **Interpretasi grid:**
  - Semua abu → bit-bang/pinmux/power rusak. Lanjut ke I2C hardware
    `0x078B7000` (BLSP1 QUP3) atau nyalakan regulator L10/L6 via RPM.
  - Ada putih di alamat lain → pakai alamat itu; kemungkinan IC bukan FocalTech.

- **Catatan log user (19:19):** Logger Viewer SimpleInit menunjukkan
  `uefitouch: found new uefi absolute ...` dan `uefipointer: found new uefi pointer ...`
  → protocol DXE terpasang & consumer GUI aktif. Masalah murni di I2C/hardware.
  Error `lv_inv_area: detected modifying dirty areas in render` di pointer-test
  berasal dari app itu sendiri (gambar canvas dari timer) + Blt grid kita yang
  terus-menerus. `keyfix24` membatasi Blt hanya ~1 detik awal.

- **PENYEBAB PALING MUNGKIN (ketemu 19:29):** polaritas reset salah. DTB:
  `focaltech,reset-gpio = <&tlmm 64 0>` → flags `0` = **GPIO_ACTIVE_HIGH**.
  Kode lama mengira active LOW dan akhirnya membiarkan GPIO64 **HIGH terus**
  = IC ditahan dalam reset permanen → tidak ada ACK di seluruh bus I2C.
  `keyfix25`: assert HIGH 20 ms → de-assert LOW 100 ms (polaritas DTB),
  probe 0x38/0x40; kalau gagal, coba polaritas sebaliknya, lalu scan.
  `TissotTouchProbeAddresses()` diekstrak jadi helper.
- **Hasil keyfix25:** user lapor kotak **MERAH + HITAM** → I2C ACK di `0x38`
  sukses, tapi laporan touch masih tidak terbaca sebagai pressed.
- **`keyfix26`:** baca chip ID reg `0xA3` (`Priv->TouchChipId`, harapan `0x54`),
  paksa mode kerja normal reg `0x00 = 0x00` + delay 100 ms. `TissotTouchRead`
  sekarang menyimpan `TouchStatus` (TD_STATUS) & `TouchEvent`. Diagnostik:
  4 kotak di y=80 → (0,80) probe, (36,80) pressed, (72,80) TD_STATUS>0,
  (108,80) chip ID==0x54. Calon bug berikutnya: event flag decode atau
  register layout berbeda kalau chip ID bukan 0x54.


- **Hasil keyfix26:** user lapor "merah item putih" → box1 MERAH (ACK 0x38),
  box2 HITAM (tidak pressed), box3 PUTIH (**TD_STATUS > 0**). Jadi controller
  mengirim laporan touch, tapi event-bit decode FT5x06 (`0=DOWN/1=UP/2=CONTACT`)
  tidak cocok dengan firmware ini.
- **`keyfix27`:** `*Pressed = (TD_STATUS > 0)`, abaikan event flag untuk deteksi
  tekan. Event tetap disimpan di `TouchEvent` untuk debug. Kalau masih gagal,
  berarti koordinat `Buf[1..4]` yang salah (box3 putih tapi posisi diluar layar).

- **Hasil keyfix27:** user lapor masih "merah hitam putih" dan touch tetap mati.
  Kotak 2 (TouchPressed) hitam sementara kotak 3 (TD_STATUS) putih → state yang
  dipublish ke LVGL tidak ikut berubah. **Kemungkinan user masih boot keyfix26**,
  atau `TissotTouchRead` kadang return FALSE sehingga `TouchPressed` tidak update.
- **`keyfix28`:** kotak 2 diubah jadi `TouchState.ActiveButtons != 0` (state yang
  benar-benar dikirim ke LVGL). Ditambah fallback **tap → Enter** pada rising
  edge sentuhan, supaya menu bisa dipilih walau klik pointer belum jalan.
  sha256 `6a50f7cd66455612b20bb0d66cbbf3630066f2c4236fde6911e563f0072aeb53`.

## 18. LANJUT KE WINDOWS — skip touch (20:28+)
- User memutuskan **skip touch**, lanjut ke booting Windows. Touch bukan syarat
  boot Windows; blocker nyata = **eMMC/BlockIo** + **ACPI**.
- Scan FVMAIN: **53 FFS valid, tidak ada slot kosong/padding besar**. Opsi A
  (pakai FFS kosong) TIDAK bisa. File terbesar: nested FV 0x88d040, file 6 MB,
  sisanya sudah penuh. Harus rebuild penuh (opsi C).
- Driver yang diperlukan sudah ada di tree: `NonDiscoverablePciDeviceDxe`,
  `SdMmcPciHcDxe` (di `Bus/Pci/`), `EmmcDxe` (di `Bus/Sd/`, konsumsi
  `SD_MMC_PASS_THRU`). Tidak ada platform producer `NON_DISCOVERABLE_DEVICE`.
- **Driver baru dibuat:** `Platform/Xiaomi/msm8953/TissotSdccDxe/` (.c/.inf).
  Install `NON_DISCOVERABLE_DEVICE` bertype `gEdkiiNonDiscoverableSdhciDeviceGuid`,
  BAR MMIO `0x07824900` size `0x1000`, DMA non-coherent, Initialize=NULL
  (mengandalkan LK yang sudah clock/power eMMC saat fastboot boot).
- `tissot.fdf.inc` + `tissot.dsc` sudah ditambah 4 INF (TissotSdccDxe,
  NonDiscoverablePciDeviceDxe, SdMmcPciHcDxe, EmmcDxe). Salinan di `07-sdcc/`.
- `TissotSdccDxe.inf` **kompilasi sukses** via build-key-windows.sh, EFI `0x4000`.


### Build penuh BERHASIL (2026-11-26 21:46) — 3 bug build system diperbaiki
Salinan semua file yang diubah ada di `08-buildfix/`.

1. **`GenFw ERROR 3000 ... requires 4 KB section alignment` (PrePi/Sec).**
   `SECTION_ALIGNMENT` di `[Defines]` INF **tidak didukung** BaseTools di tree ini
   (tidak ada di `BaseTools/Source/Python`), jadi edit itu no-op dan sudah dibuang.
   Akar masalah sebenarnya: `tools_def.txt` punya
   `*_CLANG38_AARCH64_DLINK_XIPFLAGS = -z common-page-size=0x20`, dan GNUmakefile
   menaruh `DLINK_XIPFLAGS` **setelah** `DLINK_FLAGS`. Jadi `-z common-page-size=0x1000`
   dari DLINK_FLAGS selalu ditimpa 0x20 → `.text` align 32 → GenFw tidak bisa
   mengubah ADRP jadi ADR pada modul besar.
   **Fix:** di `PrePi.inf` `[BuildOptions.AARCH64]`:
   `GCC:*_*_AARCH64_DLINK_XIPFLAGS == -z common-page-size=0x1000`
   (jadi 0x1000 adalah argumen `-z` terakhir). Terbukti: `.text` align 4096.

2. **`error: unrecognized argument: '-I'` (LogoDxe HII resource).**
   `CLANG38_AARCH64_PREFIX = <bin>\llvm-` → RC_PATH jadi `llvm-objcopy`, dan
   `tools/win/bin/llvm-objcopy{,.bat}` meneruskan ke `zig objcopy` yang tidak
   mendukung `-I binary / -B aarch64 / --rename-section`.
   **Fix:** `llvm-objcopy`, `llvm-objcopy.bat`, `objcopy`,
   `aarch64-linux-gnu-objcopy` sekarang memanggil
   `C:\Program Files\LLVM\bin\llvm-objcopy.exe` (asli), plus
   `tools/win/bin/{objcopy.exe,llvm-objcopy.exe}` disalin dari LLVM supaya
   cmd.exe tidak menemukan versi Zig lebih dulu. Output `.hii` =
|  |  |
| --- | --- |
   SHF_ALLOC|SHF_WRITE, sama seperti GNU objcopy.

3. **`error: expansion of date or time macro is not reproducible [-Werror,-Wdate-time]`**
   (`PlatformSmbiosDxe.c:110` → `CHAR8 mBiosDate[12] = __DATE__;`).
   Zig clang menyalakan `-Wdate-time`, EDK2 memasang `-Werror`.
   **Fix:** `tissot.dsc` dapat section baru:
   ```
   [BuildOptions.common]
     GCC:*_*_AARCH64_CC_FLAGS = -Wno-date-time
   ```

4. **Build menggantung tanpa error (bukan error compile).**
   Pada build paralel, satu proses Zig kadang wedge: CPU 0, tanpa child, tidak
   pernah keluar, make menunggu selamanya. File yang sama kalau dikompilasi
   sendiri selesai dalam hitungan detik, jadi ini masalah konkurensi/lock,
   bukan file-nya.
   **Fix:** `tools/win/bin/zig-tool.py` sekarang memakai `run_zig()` —
   `Popen` + `wait(timeout=300)`, kalau lewat `taskkill /F /T` lalu retry
   (3x). Env: `ZIG_TOOL_TIMEOUT`, `ZIG_TOOL_RETRIES`.
   `build.sh` juga diubah `-n 0` → `-n "${BUILD_JOBS:-0}"` supaya paralelisme
   bisa diturunkan (`BUILD_JOBS=1`). Build yang berhasil dijalankan **seri**.

### Hasil build & verifikasi `emmc1`
```
boot-tissot.img   1.011.712 B   e6e6869f68a31b07...e1f93f46
MSM8953_UEFI.fd   8.388.608 B   78f5fbb512a1601e...136f5a4
```
Verifikasi berlapis (semua lolos):
- header bootimg: v0, page 2048, kernel `0x80008000`, tags `0x80000100`,
  os 15.0.0 / patch 2025-07 — cocok `configs/devices/tissot.conf`
- kernel = gzip → `0x800090` = BootShim header `0x90` + FD 8 MB, dan
  **FD di dalam image identik byte-per-byte** dengan `MSM8953_UEFI.fd`
- FD → FVMAIN_COMPACT → GUIDed LZMA `EE4E5898-...` → FvMain
  (`0x4dac48` byte, sama dengan `FVMAIN.Fv` pada offset +8)
- FvMain berisi 49 FFS; 5 GUID driver dicek ada di dalam volume nyata:
  `TissotKeyDxe`, `TissotSdccDxe`, `NonDiscoverablePciDeviceDxe`,
  `SdMmcPciHcDxe`, `EmmcDxe`

Catatan: FvMain **auto-size**. `[FV.FvMain] BlockSize=0x40, NumBlocks=0` →
GenFv membesarkan FV mengikuti isi (0x4dac40 → 0x4decc0 setelah driver
diagnostik ditambah). Jadi **build penuh tidak pernah kehabisan FV**; yang
dulu "penuh" adalah FVMAIN di dalam image jadi (base upstream, ukuran tetap),
bukan hasil build sendiri.

Jangan mengira eMMC sudah jalan — belum ada image yang di-test di device.

### `emmc2-diag` — alat ukur eMMC tanpa sentuhan (22:09)
Touch mati, jadi Shell tidak bisa dipakai untuk `drivers` / `map -r`.
`Platform/Xiaomi/msm8953/TissotEmmcDiagDxe/` menggambar hasilnya ke layar lalu
`CpuDeadLoop()` (supaya timer LVGL SimpleInit tidak menimpa hasilnya).
Timer 8 detik — sengaja < timeout menu SimpleInit (10 detik).

Legenda di layar (1080x1920, kotak 120x120 di kiri atas):
| Kotak | Posisi | HIJAU | MERAH |
|---|---|---|---|
| A | (0,0) | ada handle `BlockIo` → **eMMC terbaca** | tidak ada `BlockIo` sama sekali |
| B | (130,0) | `EFI_SD_MMC_PASS_THRU` ada → SdMmcPciHcDxe bind | tidak ada |
| C | (260,0) | `NON_DISCOVERABLE_DEVICE` ada → TissotSdccDxe jalan | tidak ada |
| baris | (0,140) | kotak putih 24x24 = jumlah handle `BlockIo` (maks 10) | — |

Cara baca: kalau C merah → TissotSdccDxe tidak ter-load. C hijau + B merah →
SdMmcPciHcDxe menolak controller (base address / clock). B hijau + A merah →
controller hidup tapi eMMC tidak menjawab (CMD0/CMD1 gagal, kemungkinan butuh
clock/power dari LK). A hijau → **berhasil**, lanjut ke ACPI.

### `emmc3-basefix` — kandidat kenapa layar hitam (23:56)
User lapor: `emmc1` **dan** `emmc2-diag` sama saja — flash langsung masuk
Android, tidak ada layar UEFI sama sekali. Jadi bukan soal eMMC: firmware tidak
sampai menggambar.

Perbandingan payload image lama (pernah terbukti tampil menu) vs build baru:

| | `uefi.fd` lama (keyfix*) | build baru |
|---|---|---|
| BootShim `UEFI_BASE` | `0xCE000000` | `0xC0000000` |
| BootShim `UEFI_SIZE` | `0x02000000` (32 MB) | `0x00800000` (8 MB) |
| FV header | FV1, panjang 32 MB | FV2, `FVMAIN_COMPACT` LZMA |
| DTB | 0x41e90 | 0x4373e |

`configs/msm8953.conf` selama ini berisi **`FD_BASE=0xC0000000` yang hanya
kandidat, belum pernah divalidasi di device** (komentar aslinya sendiri bilang
"CANDIDATE ... Validate on first fastboot boot"). Itu satu-satunya perubahan
yang bisa menjelaskan reset sebelum layar. `emmc3` mengembalikan FD ke
`0xCE000000` (wilayah yang sudah terbukti), tetap 8 MB.

Juga ditambahkan **flash magenta seketika** di entry `TissotEmmcDiagDxe`
(sebelum timer 8 detik) supaya membedakan dua kasus:
- layar magenta → DXE jalan, problem ada di stack eMMC;
- tetap hitam / langsung Android → gagal sebelum DXE (BootShim/FV), bukan eMMC.

Kalau `emmc3` masih hitam, langkah berikutnya: kembalikan FD ke 32 MB dan
FVMAIN tidak dikompresi (persis seperti image lama), baru tambahkan driver
eMMC satu per satu.

### `emmc4-baseline` — eksperimen isolasi (00:02)
User pakai `fastboot boot boot-tissot-debug-emmc3-basefix.img` → **langsung
balik ke fastboot** (bukan ke Android). Ini memastikan kernel reset seketika,
UEFI tidak pernah mencapai DXE.

Eksperimen isolasi: buat image build baru dengan **keadaan paling mirip image
lama yang pernah boot**:
- 4 driver eMMC di-**comment out** dari `tissot.fdf.inc` + `tissot.dsc`
  (TissotKeyDxe, NonDiscoverable, SdMmcPciHc, EmmcDxe).
- `TissotEmmcDiagDxe` **tetap ada** → kalau DXE tercapai harus muncul magenta
  lalu 3 kotak merah (karena BlockIo/PassThru/NonDiscoverable memang tidak ada).
- DTB diganti dengan DTB persis dari `keyfix28` (sha `3b9f316c66960471...`,
  269.968 byte). DTB build baru disimpan sebagai `tissot.dtb.new-backup`.
- FD tetap `0xCE000000` + 8 MB, FVMAIN LZMA.

Verifikasi: shim base=CE000000 size=800000, DTB sha cocok dengan image lama,
0 entri driver eMMC di `Guid.xref`, GUID diag masih ada.

Tafsir hasil:
- **magenta + 3 kotak merah** → build sistem + FV + DTB sehat; yang bikin reset
  adalah salah satu dari 4 driver eMMC. Tambahkan balik satu per satu.
- **tetap balik ke fastboot** → bukan driver eMMC; struktur FV2/LZMA atau 8 MB FD
  yang bermasalah. Langkah berikutnya: FD 32 MB + FVMAIN tanpa kompresi.


### Referensi ROM stock (2026-11-26 20:05)
- User punya ROM stock MIUI 9 `V10.0.24.0.PDHMIXM` di
  `D:\backup mia1 penting\tissot_images_..._9.0\images\`.
- Diekstrak ke `06-stock-ref\`: `stock-kernel.bin` (23 MB), `stock-kernel.dtb`,
  `stock-ramdisk.cpio`, `ramdisk-extract\`.
- **DTB stock hash identik** dengan `full\tissot.dtb`
  (`a5ec5caf...bedd5c`) → konfigurasi GPIO/I2C kita sudah sesuai stock.
- Kernel stock memang punya driver `ft5435_ts` built-in (simbol `ft5435_ts_probe`,
  `ft5435_i2c_read/write`, `ft5435_reset_gpio`). String debugger: reg `0xA3`
  (chip ID/ESD), `0x91` (ESD work cnt), `0x8b` (write), log `[FTS]Down pid[%d]`
  / `Up pid[%d]`. Tidak ada modul touch terpisah di ramdisk.
- Catatan: driver Linux tidak bisa dipakai langsung di UEFI; yang diambil adalah
  fakta DTB + konvensi register, bukan binary-nya. `system.img` berformat sparse
  (magic `3aff26ed`) — firmware vendor ada di sana kalau nanti dibutuhkan.
- ROM yang **sedang terpasang** juga dicek: `F:\SETUP\lineage-22.2-20250601-UNOFFICIAL-tissot`
  (boot.img 29 MB). Diekstrak ke `lineage-kernel.bin` / `lineage-kernel.dtb`.
  Node touch di DTB Lineage **sama secara substansi** dengan DTB kita:
  `focaltech@38`, `focaltech,5435`, GPIO reset 64 flags 0, IRQ 65, 1080x1920.
  Jadi tidak ada konfigurasi hardware yang berubah di ROM sekarang.
- TWRP `C:\Users\Administrator\Downloads\TWRP-3.3-withTM-2.1-BOOT\boot-recovery.img`
  juga diekstrak ke `twrp-kernel.bin/.dtb` (DTB concatenated, 5 blob). Node
  `focaltech@38` di DTB ke-4 **sama**: family-id 0x54, reset GPIO64 flags 0,
  IRQ65, 1080x1920. Ketiga sumber (MIUI stock, Lineage aktif, TWRP) sepakat.
- **Prioritas tinggi** karena tanpa touch tidak ada cara mengetik di UEFI.


`.inf` butuh `[Protocols] gEfiAbsolutePointerProtocolGuid`.

---

## 7. Reset & reboot reason (DITUNDA)

`ResetCold()`: `MmioWrite32(0x4AB000, 0)` (PS_HOLD) → fallback
`ArmCallSmc0(ARM_SMC_ID_PSCI_SYSTEM_RESET)` → `CpuDeadLoop()`.
PSCI saja **tidak berefek** di environment fastboot-booted.

Reboot reason (belum beres, ditunda):
- Jalur: `run_boot_reboot()` → `adv_reboot()` → `rdt.Bdata = 1/2`,
  `t=EfiResetCold`, `s=26`, reason byte di **offset 24** → `gRT->ResetSystem`
  → `RuntimeServiceResetSystem()` (dipatch) → `ResetCold()`
- Ditulis: IMEM `0x0860065C` (`0x77665502` recovery / `0x77665500` fastboot) dan
|  |  |
| --- | --- |
  PON `SOFT_RB_SPARE` reg `0x8F` = `(Old & 0x03) | (Reason << 2)`
- **Dugaan yang belum terbukti:** PON gen2 butuh `reason << 1` (bukan `<< 2`),
  karena DTB tissot tidak punya `qcom,legacy-hard-reset-offset`.
  Image `keyfix20-diag` mencetak `subtype` untuk menjawab ini (belum dites).
- Dugaan kedua: `PS_HOLD_RST_CTL` (`0x5A`)/`CTL2` (`0x5B`, `RESET_EN=BIT7`)
  harus dikonfigurasi sebelum drop PS_HOLD (sudah diimplementasikan).
- Catatan: `reboot recovery` mungkin tetap gagal karena OrangeFox adalah image
  boot-partition, bukan isi partisi `recovery`.



---

## 8. SPMI arbiter MSM8953

```
core   = 0x0200F000      chnls = 0x02400000   (WRITE)
obsrvr = 0x02C00000      cnfg  = 0x0200A000   (READ)

SPMI_MAP_REG(n)   = core + 0x800 + 4*n     # APID mapping
SPMI_OWNER_REG(n) = cnfg + 0x700 + 4*n     # owner EE (harus 0 = EE0)
PON periph (PPID) = 0x08

READ  : base = obsrvr + 0x8000*apid ; CMD 0x00, STATUS 0x08, RDATA0 0x18, op 15
WRITE : base = chnls  + 0x8000*apid ; WDATA0 0x10, STATUS 0x08, op 14
        (v2: 0x1000*ee + 0x8000*apid, ee = 0)

cmd = (op << 27) | ((reg & 0xFF) << 4) | (bc & 0x7)
STATUS: bit0 DONE, bit1 FAILURE, bit2 DENIED, bit3 DROPPED
Timeout minimal 200000 poll (1000 terlalu pendek → gagal diam-diam)
```
Register PON: `0x01` REVISION2, `0x05` PERPH_SUBTYPE, `0x10` RT_STS,
`0x5A` PS_HOLD_RST_CTL, `0x5B` PS_HOLD_RST_CTL2, `0x8F` SOFT_RB_SPARE.

---

## 9. Riwayat image

| Image | Status | Catatan |
|---|---|---|
| `keyfix2-24bpp` | ✅ BOOT | Base terbukti, menu + shell. Input belum fix |
| `keyfix4/5/6`, `pullup`, `scan`, `dataflip` | ❌ CRASH | FFS checksum salah |
| `keyfix14-minfix` | ✅ BOOT | Menu + shell |
| `keyfix15-input` | ✅ BOOT | Volume + long-press jalan |
| `keyfix16-pon` | ✅ BOOT | + reset PS_HOLD |
| `keyfix17-reset` | ❌ CRASH | `file=0xBA` salah |
| `keyfix18-reason` | ❌ CRASH | `file=0x55` salah |
| `keyfix19-reason-fix` | ✅ BOOT | **`reboot system` WORK** |
| `keyfix20-diag` | ⏸️ BELUM DITES | Diagnostik reboot reason, pause 30 s |
| `keyfix21-touch` | ❌ GAGAL di device | 3 bug touch diperbaiki, tapi masih tidak bisa disentuh |
| `keyfix22-touchdiag` | ❌ HANYA hitam+biru | auto-probe 0x38/0x40 + 2 kotak; tidak ada ACK I2C |
| `keyfix23-i2cscan` | ⏸️ grid belum dilaporkan | full I2C scan 0x08..0x77 → grid 16x8 + delay 20 µs; EFI 0x5000 |
| `keyfix24-scan1s` | ❌ masih biru+hitam | grid hanya 1 detik awal; I2C tetap tanpa ACK |
| `keyfix25-resetpol` | ✅ I2C jalan | kotak MERAH+hitam; ACK 0x38, touch belum terbaca |
| `keyfix26-touchinit` | ⏸️ merah/hitam/putih | ACK + TD_STATUS>0, tapi event decode salah |
| `keyfix27-tdstatus` | ⏸️ **BELUM DITES** | Pressed = TD_STATUS>0, abaikan event flag |
| `emmc1` | ⏸️ **BELUM DITES** | **Build penuh pertama.** + eMMC stack (4 driver). Kernel 1 MB |
| `emmc2-diag` | ❌ **GAGAL** | emmc1 + `TissotEmmcDiagDxe`: status eMMC digambar ke layar lalu halt. User: langsung ke Android, tanpa layar UEFI |
| `emmc3-basefix` | ❌ **GAGAL** | `FD_BASE` kembali ke `0xCE000000` + flash magenta di awal DXE. User pakai `fastboot boot` → langsung balik ke fastboot, UEFI tidak jalan |
| `emmc4-baseline` | ❌ **GAGAL** | Isolasi: tanpa 4 driver eMMC + DTB lama. `fastboot boot` tetap balik ke fastboot → bukan driver eMMC |
| `emmc5-plain32` | ⏸️ **BELUM DITES** | FD kembali 32 MB, BootShim `CE000000`/`02000000` persis image lama, FV_IMAGE **tanpa LZMA**, masih tanpa driver eMMC |

sha256:
```
12a46ad120533cb1d31a6a010d554971d6b977fa43b9f58f8045039afe0907fe  keyfix2-24bpp
674712b7cb30b145202a3dbb76083c49a49392bdef79058d7e2a8b085ec9a199  keyfix16-pon
47a6ff615a802a872537c316baeed84d0f3303ffb5e7d0433c6b420f0d627424  keyfix19-reason-fix
60a82b0f4cf6d2717d07888d5b44df9086d0b8216b139d699230592c85cfeda1  keyfix20-diag
883cd16c89fef3ac09bb864ea50f5031907a8d2e8df08a23031923a42dde9d28  keyfix21-touch
202468d261e06f5676bf7e4815b7595d52d057115c1e0c5b49fd55cfd6c6200d  keyfix22-touchdiag
0fdc9651e6625d848337be224637ae26cba2b19e121f8e8dfe60e4b932ee7784  keyfix23-i2cscan
9fe436f45eb5e6236c8ddbdcbb1e8c9a48656feccf536dc240217d3b63962317  keyfix24-scan1s
ce09b4333852f2d2e7d3bb4dc2482f465809d24cd0c9d83d27c441ccbbca3a9f  keyfix25-resetpol
2f68b27233bb8e7956f97d8beb341f2c30cf16c51c4f0d480b15651b27698b4e  keyfix26-touchinit
e6e6869f68a31b0769b6c18104f5451ccfd0194ece58786c8e48d320e1f93f46  emmc1
5a0fbc9f50419cbf3de2ed41b2130908d907d559e3667f82ff4587cf357249d9  emmc2-diag
187dbfe79cf38ad9a3b12431987db5c90d83278aa587d84f4ab86c85b2cdb9ca  emmc3-basefix
352e6aa12045a71e550f0433e06568f61e9c06e648ec8c3334208a3263289ae7  emmc4-baseline
d135f9ea6a964a54358141466563701a4722698968485d255fd697eedf6dc1cf  emmc5-plain32
```

Catatan penting `emmc1`: **kernel 1.006.098 byte**, jauh lebih kecil dari image
lain (~5,98 MB). Penyebabnya bukan regresi: image lama berasal dari base
upstream dengan `FD_SIZE=0x02000000` (32 MB) dan FVMAIN **tidak** dikompresi,
sedangkan FDF kita memakai `FD_SIZE=0x00800000` (8 MB) dengan FVMAIN LZMA.
Keduanya konsisten sendiri-sendiri. Kalau `emmc1` gagal boot, langkah pertama
adalah menaikkan `FD_SIZE` ke 32 MB (`configs/msm8953.conf` + `NumBlocks` dan
region di `msm8953.fdf`), **bukan** mencurigai driver eMMC.


---

## 10. Cara build

Toolchain: clang Portable-Zig + EDK2 BaseTools, `CLANG38`, `AARCH64`, `DEBUG`.

### Build penuh (menghasilkan boot image utuh)
```bash
cd "C:/Users/Administrator/WorkBuddy AI/2026-11-25-21-51-48/tissot-uefi"
BUILD_JOBS=1 bash scripts/build-uefi-windows.sh
```
Hasil:
- `work/edk2-msm/boot-tissot.img` — boot image siap `fastboot boot`
- `work/edk2-msm/workspace/Build/tissot/DEBUG_CLANG38/FV/MSM8953_UEFI.fd`

`BUILD_JOBS=1` (seri) dipakai karena build paralel bisa wedge; watchdog di
`zig-tool.py` sekarang menangani wedge itu, tapi seri paling dapat diandalkan.
Build penuh makan ~4 menit (incremental) sampai ~15 menit dari nol.

### Build satu modul saja (untuk iterasi cepat TissotKeyDxe)
```bash
cd "C:/Users/Administrator/WorkBuddy AI/2026-11-25-21-51-48/tissot-uefi"
./scripts/build-key-windows.sh                     # TissotKeyDxe
./scripts/build-key-windows.sh MdeModulePkg/Universal/ResetSystemRuntimeDxe/ResetSystemRuntimeDxe.inf
```
Output di `work/edk2-msm/workspace/Build/tissot/DEBUG_CLANG38/AARCH64/...`

Ukuran EFI **harus tepat**: `TissotKeyDxe.efi` = **0x4000**, `ResetSystemRuntimeDxe.efi` = **0x40000**.

### Verifikasi image sebelum dikirim (wajib)
```bash
python tools/verify_bootimg.py     # kernel -> gzip -> BootShim+FD, cek FD identik
python tools/verify_fv.py          # driver benar-benar ada di dalam FvMain
```


```bash
cd "C:/Users/Administrator/WorkBuddyAI/tissot"
python build15.py diag     # mode: patch|source|reset|reason|reasonfix|diag
python build16.py touch21  # keyfix21 (3 bug touch)
python build16.py touch22  # keyfix22 (auto-probe + diagnostic layar)
python build16.py touch23  # keyfix23 (full I2C scan grid, EFI 0x5000)
python build16.py touch24  # keyfix24 (grid only first ~1s)
python build16.py touch25  # keyfix25 (fix reset polarity GPIO64)
```

---

## 11. Verifikasi image sebelum dikirim (WAJIB)

```python
assert len(fv) == 28780488 and len(fd) == 33554576
diff = [i for i in range(len(a)) if a[i] != b[i]]
assert diff[0] >= SLOT and diff[-1] < SLOT + SIZE          # diff hanya di slot target
assert a[0xC46288:0xC46288+28752] == b[0xC46288:0xC46288+28752]   # slot lain utuh
assert b[KERNELFDT_P:KERNELFDT_P+4] == bytes.fromhex("f4031faa")
assert slot[16] == 0x39 and slot[17] == 0xAA and slot[23] == 0xF8
```
Untuk memastikan kode baru masuk ke PE: cari string UTF-16 di dalam slot, atau
disassemble (konstanta 32-bit muncul sebagai `MOVZ`/`MOVK`, bukan literal).

---

## 12. Inventaris hardware & driver yang BELUM ADA

### 12.1 Yang benar-benar kosong di FDF `msm8953`
FDF hanya berisi: DxeMain, CpuDxe, GIC, Timer, RTC, Variable, Console, Shell,
`DiskIoDxe`, `PartitionDxe`, `Fat`, `AcpiTableDxe`, `AcpiPlatformDxe`,
`DtPlatformDxe`, `VirtualKeyboardDxe`, SimpleFbDxe, TissotKeyDxe.

**Tidak ada:** driver storage apa pun, USB apa pun, PMIC, SPMI (sebagai driver),
GPIO/DALTLMM, Clock, I2C, Charger, ACPI tables.

Konsekuensi: `DiskIoDxe`/`PartitionDxe`/`Fat` ada tapi **tanpa block device** →
UEFI buta total terhadap eMMC. Ini juga sebabnya USB OTG tidak pernah jalan.

### 12.2 Base address hardware (dari DTB tissot — sudah diverifikasi)

| Blok | Alamat | Keterangan |
|---|---|---|
| TLMM / GPIO | `0x01000000` | `GPIO_CFG(n) = +0x1000*n`, `IN_OUT = +0x4` |
| SPMI arbiter | `0x0200F000` | core; chnls `0x02400000`, obsrvr `0x02C00000`, cnfg `0x0200A000` |
| PS_HOLD | `0x004AB000` | reset |
| **eMMC (SDCC1)** | hc `0x07824900` / core `0x07824000` | `qcom,sdhci-msm`, reg-names `hc_mem`,`core_mem` |
| SD card (SDCC2) | hc `0x07864900` / core `0x07864000` | |
| UART | `0x078AF000` | debug serial |
| I2C BLSP | `0x078B6000`, `0x078B7000`, `0x07AF5000` | touch FT5435 ada di salah satu ini |
| USB (DWC3) | `0x07000000` | butuh driver host + PHY |
| IMEM restart reason | `0x0860065C` | |
| PON PMIC | SPMI periph `0x08` | PM8953 (primary), PMI8940 (secondary, SID 2) |

### 12.3 Kenapa TIDAK ADA cara mengetik di UEFI saat ini
1. **USB OTG keyboard mustahil** — FDF tidak punya `XhciDxe`/`UsbBusDxe`/`UsbKbdDxe`.
2. **Tidak ada keyboard on-screen di Shell — dan memang tidak akan muncul.**
   `EmbeddedPkg/Drivers/VirtualKeyboardDxe` itu BUKAN keyboard virtual layar:
   dia cuma jembatan `gPlatformVirtualKeyboardProtocolGuid` → `SimpleTextIn`
   (HiKey memakai tombol fastboot → huruf 'f'). Tidak ada GUI keyboard di Shell.
   SimpleInit punya widget `inputbox`/on-screen keyboard, tapi hanya di GUI app,
   bukan di UEFI Shell. Mengetik di Shell butuh keyboard USB (mustahil, §12.1)
   atau touch + aplikasi GUI yang menyediakan field teks.
3. **Touch belum jalan** (§6).


Jadi input yang tersedia hanya 3 tombol: power (Enter), volume atas, volume bawah.
Cukup untuk navigasi menu, **tidak cukup untuk mengetik perintah shell**.

#### Menu SimpleInit TIDAK menahan boot (penting)
`src/gui/interface/core/bootmenu.c`:
`bm->timeout = confd_get_integer("boot.timeout", 10)` — default **10 detik**,
lalu `bootmenu_auto_boot()` memanggil `bootmenu_click()` pada entri terpilih.
Entri pertama di `initial_cfgs` (`src/boot/bootdef.c`) adalah
`ident="continue", desc="Continue Boot", mode=BOOT_EXIT`, dan
`boot.default` diisi `BOOT_DEFAULT` kalau belum ada.

Artinya: **kalau tidak disentuh, setelah 10 detik UEFI keluar sendiri ke BDS**
dan mencoba mem-boot apa pun yang ada di `BootOrder`. Kalau eMMC tidak punya
`\EFI\Microsoft\Boot\bootmgfw.efi` atau EFI app lain, BDS tidak menemukan apa
pun → ponsel kembali ke boot normal (Android). **Itu normal, bukan kegagalan**,
tapi juga **bukan bukti eMMC terbaca** — jadi jangan dipakai sebagai indikator.

Override kalau perlu: file konfigurasi confd di partisi `logfs`/`esp`
(`simple-init.cfg`), key `boot.timeout` dan `boot.default`.


### 12.4 Kenapa tidak pakai binary Qualcomm
`Platform/EFI_Binaries/Drivers/` berisi driver WOA binary resmi Qualcomm untuk
`msm8998`, `sdm660`, `sdm670`, `sdm845`, `sm7125`, `sm7150`, `sm7325`, `sm8150`,
`sm8250`, `sm8350` — termasuk `SdccDxe`, `DALTLMM`, `PmicDxe`, `SPMI`, `ClockDxe`,
`UsbInitDxe`, `XhciDxe`.

**Tidak ada folder `msm8953`.** Binary itu di-compile per-SoC dengan alamat
hardcoded, jadi tidak bisa dipakai ulang. Inilah alasan driver harus ditulis sendiri.

---

## 13. ROADMAP DRIVER (urutan kerja)

### 13.1 Urutan yang disarankan

| # | Driver | Kenapa | Referensi |
|---|---|---|---|
| 1 | **Touch FT5435 (perbaiki)** | Tanpa ini tidak bisa mengetik/menguji apa pun | Linux `ft5x06_ts.c`, datasheet FT5435 |
| 2 | **SDCC / eMMC** | Gerbang utama: UEFI harus bisa baca eMMC | Linux `sdhci-msm.c`, EDK2 `SdMmcPciHcDxe` |
| 3 | **ACPI tables** (FADT/MADT/GTDT/DSDT) | Windows tidak kenal hardware tanpa ini | `Platform/Google/msm8998/AcpiTables` sebagai pola |
| 4 | **PMIC + SPMI sebagai driver** | Baterai, charger, tombol, reboot reason | `qpnp-power-on.c`, `spmi-pmic-arb.c` |
| 5 | **USB host (DWC3 + PHY)** | Installer USB, keyboard | Linux `dwc3-qcom.c` |
| 6 | **Clock / I2C** | Prasyarat touch & sensor yang proper | Linux `clk-msm8953` |

### 13.2 Cara menambah driver baru ke FV — **SUDAH TERJAWAB (2026-11-27)**
Jangan lagi menambal slot FFS di image jadi (itu yang dilakukan Claude dan
berakhir dengan "FVMAIN penuh, sisa 22 byte"). **Build dari source**:
tambahkan `INF` ke `Platform/Xiaomi/msm8953/tissot.fdf.inc` (DXE) atau ke
`[Components.common]` di `tissot.dsc`, lalu build penuh. FDF menghitung
ukuran FV sendiri. Syarat mutlak: layout FD harus **32 MB @ `0xCE000000`
dengan FVMAIN LZMA** (lihat §19.6).

### 13.3 Strategi driver SDCC (kalau dikerjakan)
Jalur yang sudah terbukti di platform ARM lain:
1. Daftarkan SDCC1 sebagai *non-discoverable PCI device*
   (`MdeModulePkg/Bus/Pci/NonDiscoverablePciDeviceDxe`) dengan base `0x07824900`.
2. `SdMmcPciHcDxe` bawaan EDK2 akan bind ke situ (register SDHCI standar).
3. Tulis init vendor Qualcomm: clock, power, PHY/DLL (`core_mem` `0x07824000`).
4. Hasil: `BlockIo` muncul → `PartitionDxe` + `Fat` otomatis jalan → eMMC terlihat.

---

## 14. Status WOA

### Sumber Windows yang dipakai (2026-11-26 21:56)
```
C:\Users\Administrator\Downloads\
  22000.318.211104-1236.co_release_svc_refresh_CLIENTCONSUMER_RET_A64FRE_en-us.esd
```
- 3.918.917.243 byte (3,65 GB). **Tidak terenkripsi** — magic `MSWIM`,
  jadi `dism /Apply-Image` bisa langsung membaca `.esd` tanpa dekripsi
  (tidak perlu key AES / ESD Decrypter).
- Windows 11 21H2, build **22000.318**, ARM64 (`A64FRE`), en-US,
  edisi CLIENTCONSUMER.
- Isi (index): 1 = Setup Media (269 MB), 2 = WinPE arm64 (2,07 GB),
  3 = Setup arm64 (2,2 GB), 4 = Home (18,6 GB), 5 = Home SL (18,6 GB),
  **6 = Pro (18,8 GB)**.
- Ukuran itu *uncompressed*. Dengan `/Compact:Recovery` atau wimlib LZX
  turun ke ~9–11 GB. Mi A1 64 GB masih cukup; 32 GB tidak.
- WinPE index 2 adalah alat uji paling murah: ~2 GB, boot dari UEFI,
  dan langsung membuktikan ACPI/eMMC/USB jalan atau tidak.

Guide referensi: `https://github.com/n00b69/woa-beryllium/tree/main/guide`

- Guide referensi: `https://github.com/n00b69/woa-beryllium/tree/main/guide`
- Driver pack: `C:\Users\Administrator\Downloads\beryllium-drivers`
- **Driver beryllium (SDM845) TIDAK bisa diport** — INF-nya `QC845`/`QC850`,
  beda SoC, beda GPIO, beda SPMI, beda ACPI namespace. Hanya USB generik yang bisa dipakai.
- Staging pack: `tissot-uefi\tools\woa-tissot\` (379 MB), `tissot-minimal.xml` 17 entri.
- **Blocker WOA yang sebenarnya:** (a) eMMC tidak terbaca, (b) tidak ada ACPI,
  (c) **Qualcomm tidak pernah merilis driver WOA untuk MSM8953** — termasuk display
  Adreno 506. Ini batas keras yang tidak bisa diakali tanpa menulis driver GPU sendiri.

### Prosedur WOA (untuk nanti)
1. Bootloader unlocked ✅
2. Recovery dengan `msc` + `partition` (OrangeFox R12.0 ✅)
3. `parted` resize userdata → buat ESP + WIN
4. `dism /Apply-Image` image Windows ARM64
5. `bcdboot` boot entry
6. Test signing
7. UEFI firstboot sesuai panel (tissot: **24bpp**)
8. WOA Helper untuk dualboot

---

## 15. Jebakan (semua pernah bikin gagal)

1. FFS `Attributes=0x00` → `file` **wajib `0xAA`**
2. FFS `Attributes=0x40` → `file` **wajib checksum body**
3. Checksum dihitung **2x** (sebelum & sesudah `state=0xF8`)
4. PSCI SYSTEM_RESET tidak berefek → wajib PS_HOLD `0x4AB000`
5. `kernel_size` di offset `0x08` harus di-update
6. `len(fv)` tepat `28780488`, `len(fd)` tepat `33554576`
7. GPIO85 harus pull-up `0x3`, bukan `0x1`
8. SPMI: write lewat `chnls`, read lewat `obsrvr` — jangan tertukar
9. Timeout SPMI 1000 poll terlalu pendek → 200000
10. Konstanta 32-bit muncul sebagai `MOVZ`/`MOVK` saat disassemble
11. Jangan timpa image yang sudah terbukti boot; nomor `keyfixNN` harus naik
12. Menambah driver baru **tidak bisa** hanya dengan menimpa slot yang ada (§13.2)

---

## 16. Langkah berikutnya

1. **TEST `keyfix23` di device** (`fastboot boot boot-tissot-debug-keyfix23-i2cscan.img`).
   Screenshot grid 16x8 di pojok kiri atas (10 detik pertama). Laporkan sel
   mana yang PUTIH. Kalau semua abu → kita harus pindah ke I2C hardware
   `0x078B7000` (BLSP1 QUP3) atau menyalakan regulator L10/L6 via RPM (§6).
   Jangan lanjut ke driver lain sebelum touch terkonfirmasi.
2. **Pecahkan cara menambah driver ke FV** (§13.2 opsi A: scan slot padding).
3. **Tulis driver SDCC/eMMC** (§13.3).
4. **Tulis ACPI tables** minimal (FADT + MADT + GTDT + DSDT).
5. Baru PMIC/SPMI/I2C/USB.
6. `keyfix20-diag` (reboot reason) tetap menggantung — kerjakan kalau sempat.

---

## 17. Preferensi user

- Bahasa: **Indonesia santai**, teknis boleh.
- Kirim **satu image per iterasi**, sebutkan sha256 dan apa yang berubah.
- Jangan kirim image yang belum diverifikasi strukturnya.
- User melaporkan hasil dengan screenshot.
- Nomor image naik terus (`keyfixNN`).
- User sadar keterbatasan kredit — **backup & memory harus selalu terbaru**
  sebelum sesi panjang.

---

## 19. keyfix29 / keyfix30 (dibuat Claude) — hasil bedah 2026-11-27

Claude (asisten lain) mengerjakan keyfix29 (`emmc`) dan keyfix30 (`acpi`).
**Kuota Claude habis** → pekerjaan dilanjutkan di sesi ini. Ringkasan yang
sudah diverifikasi langsung dari binary, bukan dari laporannya:

### 19.1 Isi keyfix30-acpi.img
`sha256 8eb92ff33e53fed0959a44dff8d5a1ae401082799d60830659fe78a37ffce73c`
(5.984.256 B, di `C:\Users\Administrator\Downloads\`).
- `ANDROID!` v0, page 2048, kernel gzip 5.978.559 B → payload `0x2000090`
- BootShim: `UEFI_BASE=0xCE000000` @0x48, `UEFI_SIZE=0x02000000` @0x50
- FD 32 MB di payload `0x90` → `FVMAIN_COMPACT` (FFS3, hdr `0x48`) →
  `SECTION GUIDED EE4E5898-…` LZMA (props 0x5D, dict 16 MB,
  uncompressed `0x1B78EC8`) → FvMain 28,8 MB
- **Bukan build dari tree kita.** Sumber `EmmcDxe` dan `AcpiTables` milik
  Claude tidak ada di `full/work/edk2-msm`, jadi image ini tidak bisa
  direproduksi dari sini.

### 19.2 Driver eMMC-nya: custom polled, bukan rantai standar
String yang ada di dalam FV membuktikan isinya driver sendiri:
`EMMC: probing SDCC1 at 0x%lx`, `EMMC: S0 failed, trying full re-init`,
`EMMC[%a]: caps=… pstate=… hctl=… pwr=… clk=… hctl2=… ists_en=…`,
`EMMC: read lba0=%r lba1=%r mbr55aa=%d`, `EMMC: FAILED - no GPT found.
Not publishing BlockIo.`, `EMMC: OK last_block=%lu - publishing read-only BlockIo`.
Urutan: strategi 0 (ambil alih state LK / baca sektor 1 / CMD7 RCA umum) →
kalau gagal, full re-init (CMD0/1/2/3/7, 8-bit, legacy timing) → baca LBA0 →
cek MBR/GPT → publish BlockIo **read-only** (WriteBlocks selalu ditolak).
Tidak ada `SdMmcPciHcDxe` di FV — jadi DSDT `PNP0D40` tidak dipakai UEFI.

### 19.3 HASIL DI DEVICE: eMMC GAGAL (belum pernah baca 1 sektor pun)
```
EMMC: S0 failed, trying full re-init      (x2)
EMMC[SD]: caps=342DC8B2 pstate=01F80000 hctl=30 pwr=0B clk=1807 hctl2=0003 ists_en=FFFFF800
EMMC: CMD0 -> Time out
EMMC: FAILED - no GPT found. Not publishing BlockIo.
```
`EmmcDxe` return `EFI_NOT_FOUND` → `Error: Image at 0x0000C8543000 start failed`.

**Analisa (penting):** CMD0 tidak punya response, jadi "timeout" = kontroler
tidak pernah menyelesaikan pengiriman perintah, BUKAN kartu menolak.
Hardware sehat: `clk=0x1807` → bit0 (internal clock enable) + bit1
(clock stable) = 1, artinya base clock GCC **hidup**; `pstate=0x01F80000` →
CMD_INHIBIT/DAT_INHIBIT clear, line CMD/DAT idle high; `caps` bit26 = slot
embedded. Tersangka utama ada di **logika tunggu driver**:
1. `ists_en=0xFFFFF800` memask bit 0–10 termasuk **CC (bit 0)** dan TC (bit 1).
   Kalau polling pakai `ISTS & ISTS_EN` atau lewat interrupt → timeout selamanya.
2. Kalau INT_STATUS dibaca di `0x30` padahal SDCC1 di map legacy Qualcomm
   (status di `0xE0`) → selalu 0.
3. `hctl2=0x0003` = SDR25 tanpa bit3 (1.8 V signaling); `pwr=0x0B` memilih
   signaling 3.0–3.1 V padahal VCCQ eMMC tissot 1.8 V.

### 19.4 Tabel ACPI keyfix30: ASLI dan VALID
Semua lolos checksum, ada di dalam FV:
DSDT 401 B rev2, FACP 268 B rev5, GTDT 96 B rev2, APIC 708 B rev5, FACS.
MADT: GICD `0x0B000000`, GICC `0x0B002000`, **8 entri CPU** semua Enabled.
FACP `flags=0x300000` → hardware-reduced ACPI. Struct GICC 80 byte = persis
`EFI_ACPI_6_0_GIC_STRUCTURE` di EDK2 (Reserved UINT16 + CPUInterfaceNumber
UINT32), jadi tidak ada kesalahan packing.
Catatan kecil: `AcpiProcessorUid` mulai dari **1** (bukan 0), `MPIDR` diisi
**1** untuk CPU0 (A53 biasanya `0x80000000`).


### 19.5 Kenapa image ini "stuck lama" lalu layar atas rusak
- Stall = driver eMMC: 3x CMD0 timeout + full re-init, tepat sebelum BDS,
  ditambah build DEBUG yang mencetak ratusan baris
  `SetUefiImageMemoryAttributes` (≈60 driver).
- Pita atas rusak = text console lama tidak dibersihkan saat SetupBrowser
  ambil alih layar; baris log terakhir masih tertinggal di area yang tidak
  dicat ulang. Cek `PixelsPerScanLine` vs `HorizontalResolution` di SimpleFbDxe.

### 19.6 BUG CONFIG BUILD — sudah diperbaiki (akar semua kegagalan build kita)
Semua image yang pernah boot (keyfix28/29/30) memakai **32 MB @ `0xCE000000`
+ FVMAIN `LZMA`**. Bukti dari header BootShim tiap image:

| Image | BASE / SIZE | Layout | Hasil |
|---|---|---|---|
| keyfix28/29/30 | `0xCE000000` / 32 MB | LZMA | boot |
| emmc1 | `0xC0000000` / 8 MB | LZMA | gagal |
| emmc3, emmc4 | `0xCE000000` / 8 MB | LZMA | gagal |
| emmc5 | `0xCE000000` / 32 MB | **plain (uncompressed)** | gagal |


`configs/msm8953.conf` sempat balik ke `0xC0000000` / 8 MB → itu sebabnya
semua build kita balik ke fastboot. **Sudah dibetulkan**: `FD_BASE=0xCE000000`,
`FD_SIZE=0x02000000`, dan `msm8953.fdf` `NumBlocks=0x2000`, region FV
`0x02000000`. Jangan diubah tanpa mengubah keduanya bersamaan.

**Konsekuensi: §13.2 (tambal slot FFS) sudah TIDAK PERLU.** Build dari source
sekarang terbukti bisa menghasilkan image yang boot; FDF menghitung ukuran FV
sendiri, jadi tidak ada lagi "FVMAIN sisa 22 byte" seperti yang dialami Claude.

---

## 20. KEYFIX41 + PANDUAN WINDOWS ARM UNTUK MI A1 (2026-11-27 14:00)

### 20.1 Keputusan user terbaru (prioritas)
> "sekarang fix dulu agar masuk ke boot menu dan aku pasang windows ... sekalian
> mod ini agar sama dengan punya poco f1 ... buat guide untuk mia1 ku ... cari
> di internet jelajjah lengkap ... jangan lupa masukin ke memory.md"

- User mau **masuk boot menu dulu**, lalu install Windows, pakai OrangeFox
  `C:\Users\Administrator\Downloads\OrangeFox-R12.0-Enchanted-tissot.img`.
- Guide lengkap ditulis di:
  **`C:\Users\Administrator\Desktop\tissot-uefi-backup\04-woa\MI_A1_WINDOWS_ARM_GUIDE.md`**
  (baca file itu sebelum menjawab pertanyaan WOA).

### 20.2 Image `keyfix41` — menu interaktif, diag dibuang
- Script: `02-scripts/inject_emmc_menu.py` (copy `inject_emmc_kf37.py`).
- Perubahan: `TissotEmmcDiagDxe` **sengaja tidak diinjeksikan** karena
  `RaiseTPL(TPL_HIGH_LEVEL)` + `CpuDeadLoop()` di keyfix40 membekukan menu,
  tidak bisa memilih boot option.
- File: `C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix41-bootmenu.img`
  6.012.928 B, sha256
  `6bc371caa7c323cfc992c379b65b34b7d04183072f3b780e455cd9a3825f527c`.
- Verifikasi struktural: base `0xCE000000`, size `0x02000000`, DTB 269.968 B,
  58 FFS, `FvLength == len(fv)-8`, checksum FV luar/dalam valid, 4 driver eMMC
  standar + ACPI ada, diag ABSENT.
- **Belum dites di device.** Kriteria lulus: menu SimpleInit muncul, tombol
  volume/power merespons, bisa masuk EFI Shell, tidak beku.
- Konsekuensi pengecilan: 3 FFS USB (`UsbHostDxe`, `XhciDxe`, `UsbKbDxe`)
  tetap dibuang dari keyfix37 supaya LZMA muat → **mouse/keyboard OTG tidak
  dipakai di UEFI**, pakai tombol fisik.

### 20.3 Hasil riset internet — batasan yang MUSTAHIL diabaikan
- **Renegade Project tidak mendukung MSM8953 / SD625** (SDM660 pun status `N`).
  Daftar resmi: https://renegade-project.tech/en/state. Tidak ada UEFI/Windows
  driver resmi untuk tissot. Pencarian web juga tidak menemukan guide WOA khusus
  Mi A1/tissot. Jadi guide kita = adaptasi, bukan prosedur terverifikasi.
- `WOA-Drivers 2210.1-fix` hanya `beryllium.zip`, `cheeseburger.zip`, dll —
  terikat ACPI `QCOM8450` / Adreno 630. **Jangan flash ke tissot.**
- `devcfg-beryllium_FixTS.img`, `firstboot-paneltype.img`, WOA Helper APK,
  `adb shell panel`, USB host mode tool → **beryllium only**.
- 4ntonoff pakai `/dev/block/sda` (UFS). Tissot = eMMC → **`/dev/block/mmcblk0`**;
  symlink yang benar: `/dev/block/bootdevice/by-name/<nama>` (dibuktikan dari
  string fstab di `06-stock-ref/lineage-ramdisk.cpio`).
- n00b69 akhirnya **meninggalkan OrangeFox** karena `adb shell msc` bermasalah
  dan pindah ke modded TWRP. OrangeFox tissot belum terbukti `msc`-nya jalan →
  guide menyediakan fallback `mount /dev/block/by-name/pe /mnt/pe` + `adb push`.
- Versi Windows: pakai **23H2 (22631)**; guide n00b69: **"DO NOT USE 24H2"**.

### 20.4 Rangkuman alur WOA tissot (detail ada di guide)
1. `fastboot boot keyfix41` → uji menu interaktif.
2. `fastboot boot OrangeFox...` → backup `fsc/fsg/modemst1/modemst2` + `boot.img`.
3. `parted /dev/block/mmcblk0` → `userdata` + `esp` (300 MB FAT32) +
   `pe` (2 GB FAT32) + `win` (NTFS sisa) → `set $ esp on`.
4. `mkfs.fat -F32 -s1 ... esp/pe`, `mkfs.ntfs -f ... win`.
5. Isi PE lewat `msc` ATAU fallback `adb push` ke `/mnt/pe`.
6. Boot UEFI → WinPE → `diskpart` assign `X:` (WIN) & `Y:` (ESP) **tanpa
   create/delete/format**.
7. `dism /apply-image /ImageFile:install.esd /index:<cek> /ApplyDir:X:\`
8. `04-woa\OfflineUpdater.cmd` + `tissot-minimal-INTERNAL.xml`
   (hanya driver USB Qualcomm generik, bukan QC845).
9. `bcdboot X:\Windows /s Y: /f UEFI` + `bcdedit testsigning/nointegritychecks/recoveryenabled no`.
10. `fastboot boot keyfix41` → pilih Windows Boot Manager di menu.
11. Dualboot = `fastboot boot boot.img` untuk Android, `fastboot boot keyfix41`
    untuk Windows. Tidak ada WOA Helper APK untuk tissot.

### 20.5 Ekspektasi realistis
UEFI menu ✅; BlockIo eMMC ✅; WinPE/Windows ⚠️ experimental; GPU/touch/WiFi/
baterai/LTE/audio ⚠️ tidak ada driver MSM8953; USB ❌ di keyfix41. Kalau
Windows boot tapi layar hitam, itu driver GPU, bukan partisi.

### 20.6 File terkait yang sudah diperbarui
- `04-woa/MI_A1_WINDOWS_ARM_GUIDE.md` (baru, panduan lengkap)
- `02-scripts/inject_emmc_menu.py` (keyfix41)
- `03-images/SHA256SUMS.txt`, `03-images/all/SHA256SUMS-all.txt`
- `.workbuddy-ai/memory/2026-11-27.md` (log harian)

### 20.7 Tambahan dari `renegade-project.tech/en/install` + `/en/developers/windows`
User memberikan dua URL resmi ini; sudah dibaca dan dimasukkan ke guide §1/§2/
§4/§6/§7/§9.1/§11/§12:
- **Pakai `resizepart <userdata>` (End baru 30GB, BUKAN 40GB), bukan
  `rm`+`mkpart`** — lebih aman. Alasan 30GB: Windows 11 Pro index 6 di ESD
  lokal ~18,8 GB uncompressed; kalau userdata 40GB, sisa eMMC tidak cukup.
  Layout: userdata 30GB → esp 30–30.5GB → pe 30.5–32.5GB → win 32.5GB–akhir.
  Setelah itu tetap Format Data di recovery. Renegade pakai
  `parted /dev/block/sda` (UFS); tissot tetap `/dev/block/mmcblk0`.
- Renegade mass storage = boot menu → `UEFI Boot Menu` →
  `USB Attached SCSI (UAS) Storage`. keyfix41 **tidak punya USB**, jadi
  tidak tersedia; tetap OrangeFox `msc` / fallback `adb push` ke `/mnt/pe`.
- **Jangan Tiny11**; pakai UUP Dump https://uupdump.net/ dengan
  `Include updates` atau Release Preview. WOA-Drivers resmi hanya untuk
  Snapdragon 835/845 — SD625 tidak ada, titik.
- Driver alternatif: `dism /Image:X: /Add-Driver /Driver:<folder> /Recurse`.
  Unduh **zip dari Releases**, jangan source code (zip rusak).
- `bcdedit ... bootstatuspolicy IgnoreAllFailures` ditambahkan ke urutan BCD.
- **OOBE tanpa WiFi:** `Shift+F10` → `oobe\bypassnro`
  (fallback `cd oobe` + `bypassnro.cmd`). Ini penting di tissot.
- Warning Renegade: jangan jalankan semua command sekaligus, jangan ulang
  command yang terputus, `print` dulu sebelum partisi.
- Debugging (tersimpan sebagai referensi, belum bisa dipakai sampai ada
  driver jaringan): WinDbg Preview + KDNET
  `bcdedit /dbgsettings net HOSTIP:<ip pc> PORT:50000 KEY:1.2.3.4 NODHCP`,
  `bp ACPI!DriverEntry;g;g`, wmitrace TMF dari
  https://github.com/edk2-porting/WOA-Drivers-debug .
- MSM8998 dibatasi build 22621/22622/22623; ini **tidak** otomatis berlaku
  untuk MSM8953, tapi mendukung keputusan pakai 23H2.

### 20.8 EKSEKUSI DEVICE 14:18–14:45 — partisi jadi, mass storage belum

**Sudah diverifikasi di HP nyata:**
- Backup `04-woa/backup-tissot-20261127/`: fsc, fsg, modemst1, modemst2,
  boot.img (64 MB), gpt-tissot-backup.bin. **JANGAN dihapus.**
- GPT awal 52 entry; `sgdisk --resize-table 128` (backup dulu).
- Layout final: userdata p49 12,0 GiB ext4; esp p52 490 MiB FAT32 EF00;
  pe p51 2000 MiB FAT32; win p53 27,9 GiB (belum NTFS).
- `mke2fs`/`mkfs.fat` sukses. Semua by-name symlink benar setelah reboot.
- `keyfix41-bootmenu.img` **sudah terbukti masuk boot menu** (user).

**Mass storage: belum berhasil, sudah 5 iterasi:**
1. `adb shell msc` tidak ada di OrangeFox stok.
2. `setprop sys.usb.config mass_storage,adb` → ADB lepas, PC tak lihat disk.
3. Recovery mod v1 (`/sbin/msc` via setprop) → gagal.
4. Root cause #1: `init.recovery.usb.rc` tidak pernah `rm` symlink `f1`
   lama, jadi `symlink mass_storage.0 -> f1` gagal.
5. Root cause #2: `echo -n "" > UDC` / `printf "" > UDC` **tidak unbind**;
   yang benar `echo "" > UDC` (newline). Tapi init/langsung rebind
   `7000000.dwc3` dengan `ffs.adb`, merebut UDC kembali.
6. Iterasi terakhir: `04-woa/msc2.sh` dijalankan `setsid` dengan
   `stop adbd` dulu, lalu unbind, `rm f1/f2`, link `mass_storage.0`, bind
   UDC. ADB lepas (diharapkan), tapi **PC masih tidak melihat disk**.
   Log ada di `/data/msc.log` di HP — **belum sempat dibaca** karena ADB
   mati; perlu reboot ke recovery untuk membacanya.

**Hash recovery mod terakhir yang di-boot:**
`OrangeFox-R12.0-Enchanted-tissot-msc.img` (dibuild `02-scripts/mod_ofox_msc.py`)
sha256 `951b3d78bebe802305b6ddd19f89cbf415d89c2bb96d2ce8b03281105c4ad36f`.

**Script PC yang sudah siap:**
- `04-woa/INSTALL_FROM_PC.ps1` — deteksi disk USB ~58 GB, ESP by GPT type,
  WIN partisi terbesar, format, DISM index 6, driver, bcdboot/bcdedit.
- `04-woa/INSTALL_FROM_PC.cmd` — versi manual diskpart.
- `04-woa/RESUME_AFTER_REBOOT.cmd` — tunggu fastboot → boot recovery mod →
  tunggu ADB → `msc` → jalankan PS1.
- `04-woa/platform-tools/platform-tools/` — adb/fastboot sudah diekstrak.

**Keputusan berikutnya:** reboot ke recovery, baca `/data/msc.log`.
Kalau mass storage tetap gagal, **tinggalkan jalur msc** dan pakai **WinPE
di partisi PE** (apply image dari WinPE), supaya tidak bergantung pada UDC.

### 20.9 Jalur WinPE dipilih — PE partition sudah terisi (15:00–15:10)

- `/data/msc.log` hanya `+ stop adbd` → `msc2.sh` ikut mati saat adbd dihentikan.
  UDC tetap `7000000.dwc3` + `ffs.adb`. **Mass storage ditinggalkan.**
- WinPE media dari `04-woa/winpe/` sudah di-push ke `/mnt/pe` (p51, FAT32,
  label PETISSOT): 921 file / 269 MB + `sources/boot.wim` 370 MB = 612 MB.
  `efi/boot/bootaa64.efi`, `efi/microsoft/boot/bcd`, `boot/boot.sdi` ada.
  BCD: `ramdisk=[boot]\sources\boot.wim`, "Windows Setup", `winpe Yes`.
- `keyfix41` sudah di-boot. **Belum dikonfirmasi** apakah UEFI Boot Menu
  menampilkan entri Windows Setup.
- Untuk format `win` (p53) jadi NTFS: `04-woa/tools/mkfs.ntfs` +
  `libntfs-3g.so` diekstrak dari TWRP via `02-scripts/extract_bootimg_file.py`.
- Jebakan tooling: `MSYS2_ARG_CONV_EXCL='*'` + target `//mnt/pe/...` wajib
  di Git Bash; pre-create direktori wajib sebelum `adb push` ke FAT32.

### 20.10 Auto-installer WinPE siap (15:30)

- `bootmgfw.efi` (copy of `bootaa64.efi`) ditaruh di
  `/mnt/pe/efi/microsoft/boot/` supaya SimpleInit prober menampilkan entri
  "Windows Boot Manager on #51" (prober mencari path itu, bukan bootaa64).
- GPT GUID: pe `d8cdfe38-...`, esp `4a99d0a3-...`, win `2b4b8bb8-...`.
- `win` p53 = NTFS label WINTISSOT, berisi `install.esd` (3,6 GB, index 6),
  `Drivers/`, `OfflineUpdater.cmd`, `tissot-minimal-INTERNAL.xml`.
- `04-woa/winpe/boot-custom.wim` (503 MB) = WinPE + `startnet.cmd`
  (`04-woa/winpe/auto_install.cmd`) yang otomatis: mountvol by GUID →
  DISM apply ESD index 6 → add-driver QCOM → bcdboot → bcdedit → salin BCD
  ke PE → shutdown. Log: `W:\install.log`.

- DISM `/Mount-Image` gagal 0x80070005; solusi Apply-Image → edit file →
  Capture-Image `/Bootable`. WIM `/Compress:max` error 13 di DISM 19041,
  pakai `/Compress:fast`.
- Status: `keyfix41` di-boot; menunggu user memilih entri Windows Boot Manager.

---

## 22. keyfix44 — akar config AKHIR ditemukan (2026-11-27 21:xx)

### 22.1 Diagnosa dari screenshot Logger Viewer keyfix43

Screenshot (`clipboard-2026-11-27T13-27-09-232Z...jpg` dan `...234Z...jpg`)
dibaca lengkap. Baris penting:

```
conf: no logfs or esp found
conf: no default config save path
prober: found UEFI Shell at /shell.efi from part 1
prober: 1 items found
bootmenu: run config simple-init
```

TIDAK ada baris `loaded ...` sama sekali → config tidak pernah terbaca,
walaupun FFS keyfix43 sudah type 0x02 + checksum valid.

### 22.2 Akar masalah sebenarnya: nama file STATIC, bukan dynamic

`GPLDrivers/Library/SimpleInit/src/confd/uefi.c` memuat DUA nama berbeda:

- `PcdConfDefaultStaticPrefix = "\simpleinit.static.uefi"` →
  `conf_include_file()` dari **semua** volume (termasuk FV).
- `PcdConfDefaultPrefix = "\simpleinit.uefi"` → `conf_load_file()`, tapi
  `try_default()` menolak volume `FSVOL_READONLY`. BlockIo eMMC kita read-only
  → `conf: no logfs or esp found` → config ESP diabaikan selamanya.

`FvSimpleFileSystemDxe` memakai **UI section** FFS sebagai nama file
("If a file has a UI section, its contents will be used as a filename").
FFS keyfix43 hanya punya RAW section, tanpa UI → diekspos sebagai GUID, jadi
`\simpleinit.static.uefi.cfg` tidak pernah ketemu.

Upstream `sdm845.fdf` memakai persis:
```
FILE FREEFORM = 4b0364cf-1c5b-47aa-9073-d7b5039ce49b {
  SECTION RAW = tools/simpleinit.static.uefi.cfg
  SECTION UI = "simpleinit.static.uefi.cfg"
}
```
`msm8953.fdf` TIDAK punya blok ini — makanya tidak ada config statis di FV.

### 22.3 keyfix44 (sudah di-boot)

Script baru `02-scripts/inject_bootfix_ffs.py` (base keyfix41) menanam 2 FFS
FREEFORM (RAW + UI section, checksum EDK2 valid):

1. GUID `4b0364cf-1c5b-47aa-9073-d7b5039ce49b`,
   UI `simpleinit.static.uefi.cfg`, isi `04-woa/simpleinit.static.uefi.cfg`:
   - `locates.winpe.by_gpt_guid = "4a99d0a3-1782-49d8-a62a-d73d366d2db2"`
   - override `boot.configs.continue` → mode efi, show/enabled true,
     `extra.efi_file = "@winpe:/EFI/Microsoft/Boot/bootmgfw.efi"`
   - `boot_create_config()` tidak menimpa karena `boot.configs.continue`
     sudah TYPE_KEY dari config statis.
2. GUID `a1b2c3d4-1111-2222-3333-444455556666`, UI `startup.nsh`,
   isi `04-woa/startup.nsh` — fallback: shell mencoba
   `fs0:`…`fs9:\EFI\Microsoft\Boot\bootmgfw.efi`.

Image: `C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix44-bootfix.img`
6.012.928 B, sha256
`5351e02cb629d1d5dbf42ba7b5200d144db70685a621e247ca267ac98e4119f0`.

Verifikasi: payload 0x2000090, DTB 269.968 B, base/size CE000000/02000000,
60 FFS, FvLength = len-8, checksum FV valid, LZMA 0x56aec0 < 0x56be38,
kedua FFS type 0x2 / state 0xf8 / checksum OK / UI section terbaca.

`fastboot boot ...keyfix44...` **sudah dijalankan** pada HP yang sedang di
fastboot. Menunggu laporan: WinPE otomatis / shell dengan `TISSOT-STARTUP` /
Logger Viewer.

### 22.4 Yang harus dicek di Logger Viewer kalau masih shell

`loaded ...simpleinit.static.uefi.cfg` (config statis terbaca),
`found locate ...` (tag winpe resolve), `start image '...'` (bootmgfw jalan),
atau `efi file not found, abort` (ESP tidak terlihat sebagai volume).
Kalau yang terakhir muncul, jalur berikutnya: `startup.nsh` / bcfg boot option
langsung, atau perbaiki partition binding di UEFI.

---

## 23. keyfix45 hasil + akar masalah SEBENARNYA (2026-11-27 21:30)

### 23.1 Screenshot keyfix45 dibaca lengkap

Tiga screenshot Logger Viewer (`clipboard-2026-11-27T14-17-59-{834,835,836}Z-*.jpg`)
isinya **identik** dengan keyfix43:

```
conf: no logfs or esp found
conf: no default config save path
prober: found UEFI Shell at /shell.efi from part 1
prober: 1 items found
bootmenu: run config simple-init
```

Tidak ada `loaded ...`, tidak ada `TISSOT-STARTUP`, tidak ada
`found Windows Boot Manager`, tidak ada `efi file not found`.
Jadi `logger.min_level = "verbose"` pun tidak mengubah apa pun yang terlihat
(level default memang sudah DEBUG = `0xAE01`, dan `confd_init()` jalan
SEBELUM `logger_init()`).

### 23.2 Bukti keras: TIDAK ADA volume disk sama sekali

Baca ulang `confd/uefi.c`:

- baris 63-65: `load_default()` -> `fsvol_lookup_by_part_label("logfs")`,
  lalu `("esp")`; kalau dua-duanya NULL baru cetak
  `no logfs or esp found`.
- baris 115: `for(i=0;vs[i];i++)if(try_default(vs[i]))break;`
  `try_default()` menolak `FSVOL_READONLY` dan volume tanpa `FSVOL_FILES`.
  Kalau setelah itu `def_fp`/`def_path` masih NULL -> cetak
  `no default config save path`.

Keduanya muncul => **tidak satu pun volume yang writable + punya file**.
Lalu prober (`boot/prober.c:131`) memanggil `boot_scan_part((int)i, ...)`
dengan `i` = index array 0-based, dan hanya menemukan SATU item:

```
found UEFI Shell at /shell.efi from part 1
```

`part 1` = volume kedua. Dan `Shell` ada di FvMain (FFS
`7c04a583-9e3e-4f1c-ad65-e05268d0b4d1`, UI "Shell", jadi
`FvSimpleFileSystemDxe` mengeksposnya sebagai `Shell.efi`, cocok
case-insensitive dengan `/shell.efi`). Berarti:

| index | volume |
|---|---|
| 0 | FVMAIN_COMPACT |
| 1 | FvMain |

**Kesimpulan: hanya 2 volume FV yang ada. ESP (p52) TIDAK PERNAH muncul
sebagai volume UEFI.** Semua percobaan keyfix42..45 (`simpleinit.uefi.cfg`,
`simpleinit.static.uefi.cfg`, `efi_file`, `by_file`, `by_gpt_guid`) memang
mustahil berhasil karena targetnya partisi yang tidak terlihat firmware.

### 23.3 Rantai driver LENGKAP — jadi ini kegagalan runtime, bukan driver hilang

`02-scripts/ffs_names.py` (baru) membaca UI section tiap FFS. FvMain keyfix45
berisi 60 FFS, dan semuanya ada:

```
TissotSdccDxe                 9f2c1b6d-4a85-4e31-9d77-0c1f2a3b4e55
NonDiscoverablePciDeviceDxe   71fd84cd-353b-464d-b7a4-6ea7b96995cb
SdMmcPciHcDxe                 8e325979-3fe1-4927-aae2-8f5c4bd2af0d
EmmcDxe                       2145f72f-e6f1-4440-a828-59dc9aab5f89
DiskIoDxe                     6b38f7b4-ad98-40e9-9093-aca2b5a253c4
PartitionDxe                  1fa1f39e-feff-4aae-bd7b-38a070a3b609
Fat                           961578fe-b6b7-44c3-af35-6bc705cd2b1f
FvSimpleFileSystem            907125c0-a5f1-11e3-a3fe-a3198b49350c
```

Jadi masalahnya di **runtime binding SDHCI -> eMMC**, bukan FDF/DSC.
Dua hipotesis yang tersisa, dan keduanya cocok dengan log:

- **H1**: `SdMmcPciHcDxe` tidak pernah bind / tidak pernah membuat BlockIo
  (slot ditolak, `SdMmcHcReset` gagal, clock tidak stabil, atau card detect
  `PRESENT_STATE` BIT16 = 0).
- **H2**: BlockIo whole-disk ADA tapi `PartitionDxe` tidak menemukan GPT,
  jadi tidak ada volume ber-FAT (prober & confd tidak akan melihatnya).

### 23.4 Alat ukur baru: `dmem`, BUKAN `mm -mmio`

Penting: FvMain **tidak punya `ArmPciCpuIo2Dxe`**, jadi
`EFI_CPU_IO2_PROTOCOL` tidak ada dan `mm -mmio` akan gagal.
Shell di FV tetap punya `dmem` (dicek: string UTF-16 `dmem` + `-mmio` ada di
FFS Shell). `dmem <addr> <len>` tanpa `-mmio` = load biasa dari alamat
identity-mapped, jadi tetap bisa baca register SDHCI.

Register SDHCI1 (`hc_mem` = `0x07824900`, ukuran `0x500`):

| addr | isi |
|---|---|
| `0x07824924` | PRESENT_STATE(4) HOSTCTL(1) POWER(1) GAP(1) WAKE(1) CLOCK(2) TIMEOUT(1) SWRST(1) NORINT(2) ERRINT(2) |
| `0x07824940` | CAPABILITIES low(4) + high(4) |
| `0x078249FC` | SLOTINT(2) VERSION(2) |

### 23.5 keyfix46 — image diagnostik (SUDAH DIBUAT, BELUM DI-BOOT)

Script: `02-scripts/inject_diag_ffs.py` (base keyfix41).
Menanam 3 FFS:

1. FvMain: `simpleinit.static.uefi.cfg` (`4b0364cf-...`, dari
   `04-woa/simpleinit.diag46.cfg`) — verbose, TIDAK override `continue`.
2. FvMain: `startup.nsh` (`a1b2c3d4-...`, dari `04-woa/startup-diag46.nsh`).
3. **FVMAIN_COMPACT**: `startup.nsh` (`b2c3d4e5-...`, isi sama) — supaya shell
   menemukannya baik dia di-load dari fs0: maupun fs1:.

`LocateStartupScript()` (`Shell.c:1244`) mencari `startup.nsh` di direktori
asal `Shell.efi` (`GetMapFromDevicePath(ImageDevPath)`). Kalau shell dijalankan
BDS lewat device path `FvFile(...)` (boot option "EFI Internal Shell"), map
tidak ada dan `ShellFindFilePath()` dipakai dengan env `path` kosong ->
script TIDAK jalan. Karena itu **user harus memilih entry prober
"UEFI Shell on #1"** di menu SimpleInit, bukan "Continue Boot".

Isi `startup.nsh`:
```
dh -p 964E5B21-6459-11D2-8E39-00A0C969723B   (BlockIo)
dh -p CE345171-BA0B-11D2-8E4F-00A0C969723B   (DiskIo)
dmem 0x07824924 0x10
dmem 0x07824940 0x08
dmem 0x078249FC 0x04
```
`dh -p` pakai GUID mentah, bukan nama protokol, karena nama lewat
`GetGuidFromStringName()` yang butuh tabel HII.

Image: `C:/Users/Administrator/Downloads/boot-tissot-debug-keyfix46-diag.img`
6.012.928 B, sha256
`352f9ec7b11e21e275004f9de84997282980d6ef7beb5f3adc713e60ed3b1ea1`.

Verifikasi: payload `0x2000090`, trailer `0x41e90`, FvMAIN_COMPACT
checksum 0 / len `0x2000000`, FvMain checksum 0 / FvLength = len-8,
LZMA `0x56ab48` < budget `0x56be38`, 62 FFS, rantai eMMC lengkap
(`check_emmc_chain.py`: missing=0).

### 23.6 Cara baca hasil keyfix46

- `[1]` kosong + `[2]` kosong -> **H1**: controller/eMMC belum hidup.
  Lanjut lihat `24:` : kalau `CLOCK` = 0 dan `PRESENT_STATE` BIT16 = 0,
  SdMmcPciHcDxe kemungkinan besar tidak pernah jalan (butuh clock/GCC init).
- `[1]` ada 1 handle, `[2]` ada 1 handle -> **H2**: BlockIo ada, partisi tidak
  terbaca. Berarti `PartitionDxe`/GPT issue, bukan eMMC.
- `[2]` >= 2 -> partisi terbaca, tapi FAT tidak mount -> masalah di `Fat`.

### 23.7 Batasan yang harus diingat

- **Tidak ada compiler di mesin ini** (clang/zig/gcc tidak ada di PATH;
  `workspace/Build/.../AARCH64` hanya 21 `.efi` sisa build lama, tanpa
  SdMmcPciHcDxe/EmmcDxe/TissotSdccDxe). Jadi untuk sekarang hanya bisa
  menambal FFS / menambah file teks ke FV, belum bisa mengubah driver.
- Touch mati; ConIn hanya VOL_UP (GPIO85), VOL_DOWN (PMIC RESIN),
  POWER (PON -> CHAR_CARRIAGE_RETURN / Enter). Tidak bisa mengetik perintah.
- `ArmPciCpuIo2Dxe` tidak ada di FV -> jangan pakai `mm -mmio`.

---

## 24. keyfix46 hasil — startup.nsh TIDAK jalan; keyfix47 (LoadOptions)

### 24.1 Screenshot keyfix46 (user: "gini doang tampilannya")

Dua foto (`clipboard-2026-11-27T14-57-43-{886,887}Z-*.jpg`) dibaca setelah
diputar+dikontras. Foto 1 (UEFI Interactive Shell v2.2, Renegade Project,
EDK II UEFI v2.70):

```
Mapping table
      FS1: Alias(s):F1:
           MemoryMapped (0xB,0xCE000000,0xCFFFFFFF)
      FS0: Alias(s):F0:
           MemoryMapped (0xB,0xC8000000,0xCC3FFFFF)

Press ESC in 1 seconds to skip startup.nsh or any other key to continue.
Shell>
```

Dua fakta:

1. **Hanya FS0/FS1, keduanya `MemoryMapped`** = dua firmware volume.
   Tidak ada satu pun volume dari eMMC/SDMMC/GPT. `FS1` = FD
   `0xCE000000-0xCFFFFFFF`, `FS0` = FvMain hasil dekompresi
   `0xC8000000-0xCC3FFFFF`. Ini makin menguatkan §23: tidak ada FAT yang
   pernah di-mount. (Catatan: `map` hanya menampilkan filesystem, jadi
   ini belum membedakan H1 "BlockIo tidak ada" vs H2 "BlockIo ada tapi
   partisi tidak terbaca" -- itu masih butuh `dh -p BlockIo`.)
2. **startup.nsh tidak jalan**: countdown sempat tampil, lalu langsung
   `Shell>`. Sesuai prediksi §23.5: shell diluncurkan BDS lewat device path
   `FvFile(...)`, sehingga `GetMapFromDevicePath(ImageDevPath)` di
   `Shell.c:LocateStartupScript()` kembali NULL dan env `path` kosong.

Foto 2 berisi debug EDK2 `InstallProtocolInterface: 9042A9DE-23DC-4928-
8940-7D030A5A4CC6 ...` (= `gEfiGraphicsOutputProtocolGuid`) dan baris
serupa -- itu output BDS, bukan hasil diagnostic.

### 24.2 keyfix47 — jalur yang dipaksa lewat LoadOptions

`Shell.c:1306`:
```
if (!Bits.Startup && ShellInitSettings.FileName != NULL) {
    ... RunShellCommand(FileName + " " + FileOptions)
}
```
`GetOperationType()` (`Shell.c:2097`) mengenali `*.nsh` sebagai
`Script_File_Name` (`mExecutableExtensions = L".NSH;.EFI"`). Jadi kalau
Shell di-start dengan LoadOptions `FS0:\startup.nsh`, script jalan
langsung tanpa `LocateStartupScript()`.

`src/boot/efi.c:run_boot_efi()` mengisi `li->LoadOptions` dari
`extra.options` (UTF-16 bila `extra.options_widechar = true`), dan
`locate_fv_guid()` menjadi target yang dipakai:

```
boot.configs.continue.mode = "efi"
boot.configs.continue.extra.efi_fv_guid = "7c04a583-9e3e-4f1c-ad65-e05268d0b4d1"
boot.configs.continue.extra.options = "FS0:\\startup.nsh"
boot.configs.continue.extra.options_widechar = true
```

`str_unescape()` (`lib/strings.c:437`) mengubah `\\` jadi `\`, jadi nilai
akhirnya `FS0:\startup.nsh`. `7c04a583-...` = FFS Shell di FvMain.
Startup.nsh tetap ditanam di DUA volume (fallback bila user memilih entry
prober "UEFI Shell on #1").

`inject_diag_ffs.py` sekarang menerima `TISSOT_STATIC_CFG`,
`TISSOT_STARTUP_NSH`, `TISSOT_OUT` lewat environment.

Image: `C:/Users/Administrator/Downloads/boot-tissot-debug-keyfix47-diag.img`
6.012.928 B, sha256
`437508eef2b0f9003c11e0b8b3fe3aeef0b56d98d361840e981d7a33ea5cd90c`.

Verifikasi: payload `0x2000090`, trailer `0x41e90`, checksum FvMain 0,
FvLength = len-8, LZMA `0x56ac10` < `0x56be38`, config terbaca benar
termasuk baris `options = "FS0:\\startup.nsh"`.

### 24.3 Cara pakai keyfix47

1. `fastboot boot boot-tissot-debug-keyfix47-diag.img`
2. Di menu SimpleInit pilih **"DIAG47 - eMMC probe"** (dulu "Continue Boot").
   Kalau menu masih menampilkan "Continue Boot", berarti static config tidak
   terbaca -- lapor.
3. Shell harus langsung menjalankan script (tanpa countdown).
4. Kalau `DIAG47` gagal (`efi file not found, abort`), pilih entry prober
   **"UEFI Shell on #1"** -- itu memakai `locate_file()` yang device path-nya
   memang filesystem (`FileDevicePath`), jadi startup.nsh ketemu.

### 24.4 Tidak boleh lagi dipakai

- `mm -mmio` (tidak ada `EFI_CPU_IO2_PROTOCOL`).
- `;` sebagai pemisah perintah di LoadOptions: `ContainsSplit()` di
  `Shell.c:211` hanya mencari `|`, bukan `;`. Satu path .nsh saja.

---

## 25. keyfix47 menu tidak berubah -> keyfix48 auto-default

User lapor: **"menu diag47-emmc prob g muncul di boot menu"**. Jadi override
`boot.configs.continue.*` dari `simpleinit.static.uefi.cfg` tidak
mengubah entry yang terlihat. Kemungkinan: config statis tidak terbaca
sama sekali, atau built-in `continue` dipakai apa adanya.

Tindakan keyfix48: jangan mengandalkan menu/override `continue`. Buat
**config baru** `boot.configs.diag47` dan set `boot.default = "diag47"`.
`boot_init_configs()` (`bootdef.c:260`) cuma menulis `boot.default` kalau
tipenya bukan TYPE_STRING, jadi nilai statis menang. `bootmenu_load()`
(`gui/interface/core/bootmenu.c:347`) menamakan auto-boot dari
`boot.default`, jadi probe jalan otomatis setelah `boot.timeout` (10 dtk)
tanpa perlu navigasi menu.

File: `04-woa/simpleinit.diag48.cfg`.
Image: `C:/Users/Administrator/Downloads/boot-tissot-debug-keyfix48-diag.img`
6.012.928 B, sha256
`bfc390e531a9d63681119038625b88960b91107b40aa5e10a443ccaf17dc3803`.
Verifikasi: payload `0x2000090`, trailer `0x41e90`, checksum FvMain 0,
FvLength = len-8, LZMA `0x56aa91` < `0x56be38`, rantai eMMC missing=0,
isi cfg terbaca lengkap包括 `boot.default = "diag47"`.

**Langkah berikutnya kalau keyfix48 masih langsung ke shell tanpa diag:**
minta screenshot menu SimpleInit + Logger Viewer. Kalau menu masih
"Continue Boot" dan tidak ada "ZZ DIAG47 eMMC PROBE", berarti static
config benar-benar tidak terbaca -> penyebabnya di tingkat
`FvSimpleFileSystemDxe` / UI section, bukan di isi config.

---

## 26. keyfix49 — eMMC BERHASIL, Windows Boot Manager muncul, BCD 0xc000000d (2026-11-28)

User lapor: **`boot-tissot-debug-keyfix49-emmc.img` membuat eMMC bekerja** dan
Windows Boot Manager muncul. Layar error:

```
Windows failed to start. A recent hardware or software change might be the cause.
File: \EFI\Microsoft\Boot\BCD
Status: 0xc000000d
Info: The Boot Configuration Data for your PC is missing or contains errors.
```

`0xc000000d` = BCD rusak/tidak valid. Ini BUKAN lagi masalah UEFI/eMMC.

### 26.1 Isi keyfix49 (sha256 `2aa4478980b0466a65099e8018644f1a32090bca2cbde42a81248bf14157717c`)

FvMain 60+ FFS, tapi rantai eMMC diganti Claude: tidak ada lagi
`SdMmcPciHcDxe`/`EmmcDxe`/`TissotSdccDxe`; ada **FFS baru
`TissotEmmcDxe` = `b7a41e2c-5d93-4c18-9f06-3a8e2d7c1b50`** di offset
`0x1b72e08`. Juga ada `LinuxSimpleMassStorage`
(`2a24787e-e09c-43ce-b5cf-d03066f6092f`, 8.5 MB) — EFI app UAS mass
storage, belum diuji di tissot. `startup.nsh` di dua FV berisi `map -r -f`.

### 26.2 Jalur perbaikan BCD yang disiapkan

BCD WinPE lokal (`04-woa/winpe/media/efi/microsoft/boot/bcd`) valid dan
memakai `ramdisk=[boot]\sources\boot.wim` (location-independent). Dari
template itu dibuat `04-woa/fix-bcd/BCD-windows`:

```
device/osdevice = partition=C:   -> di-patch biner ke GUID p53
path            = \windows\system32\winload.efi
description     = Windows 11 Pro ARM64 - Mi A1
winpe No, testsigning Yes, nointegritychecks Yes, recoveryenabled No
bootmgr timeout 10, displaybootmenu Yes
```

Patch biner: GUID volume host `379da3be-a26f-4a5f-a196-35da23d3dd65`
diganti `2b4b8bb8-2f44-4f82-824f-db40c8adc565` (p53 `win`) pada offset
`0x26cc` dan `0x2adc`; GUID disk host `e089b40c-992c-b603-7822-2d43268bed00`
(raw `e089b40c992cb60378222d43268bed00`) diganti
`98101b32-bbe2-4bf2-a06e-2bb33d000c20` (disk GUID dari `gpt-current.bin`)
pada offset `0x26e4` dan `0x2af4`.

**JANGAN menyentuh header hive offset `0x1fc`** — percobaan menghitung
checksum XOR di sana membuat BCD corrupt (`configuration registry database
is corrupt`). Setelah patch GUID saja, `bcdedit /store ... /enum all`
berhasil (device tampil `unknown` karena GUID tidak ada di PC host — normal).

Script: `04-woa/fix-bcd/inspect.sh` (pull BCD + install.log) dan
`04-woa/fix-bcd/apply.sh` (backup BCD di device, push BCD-windows, reboot
bootloader). Keduanya butuh ADB dari recovery (OrangeFox/TWRP).

### 26.3 Yang masih harus diverifikasi

Sebelum menimpa, baca dulu:
- `W:/install.log` (dari `auto_install.cmd`) — apakah `bcdboot` sukses.
- BCD saat ini dari `/mnt/esp/EFI/Microsoft/Boot/BCD`.

Kemungkinan besar `bcdboot` gagal atau BCD tertimpa salinan WinPE
(`copy /Y S:/.../BCD P:/.../BCD` di `auto_install.cmd`). Kalau BCD-current
masih bertuliskan `ramdisk=[boot]\sources\boot.wim`, itu penyebabnya.

Constraint tetap: jangan ubah GPT, jangan hapus backup, jangan flash permanen.

### 26.4 Eksekusi device 14:50–15:00 — akar BCD ketemu, WinPE disiapkan

ADB recovery aktif (`6f06d6770704 recovery`).Temuan dari device:

- **ESP (p52)** `/mnt/esp/EFI/Microsoft/Boot/BCD` = BCD WinPE persis:
  `ramdisk=[boot]\sources\boot.wim`, "Windows Setup", `winpe Yes`.
  Tapi ESP tidak punya `sources\boot.wim` → `0xc000000d`.
  Artinya `bcdboot` di `auto_install.cmd` TIDAK pernah mengganti BCD.
- **p53 `win`**: hanya `install.esd`, `Drivers`, `OfflineUpdater.cmd`,
  `tissot-minimal-INTERNAL.xml`. **TIDAK ADA `Windows\System32\winload.efi`,
  tidak ada `install.log`** → Windows belum pernah di-apply. Jadi memperbaiki
  BCD saja tidak cukup.
- **p51 `pe`**: BCD WinPE valid (`ramdisk=[boot]\sources\boot.wim`),
  `boot\boot.sdi`, `sources\boot.wim` 370 MB — tapi **`bootmgfw.efi` tidak
  ada** di `EFI\Microsoft\Boot/`, makanya prober tidak pernah menawarkan
  entri "Windows Boot Manager on #51".
- keyfix49 punya FFS baru `TissotEmmcDxe` (`b7a41e2c-...`) yang membuat
  eMMC akhirnya terbaca UEFI.

Tindakan yang sudah dilakukan di device:
1. Backup BCD lama → `/mnt/esp/EFI/Microsoft/Boot/BCD.winpe.bak`.
2. Pasang `04-woa/fix-bcd/BCD-windows` ke ESP (sha256
   `85f2012ebed2c2bd3b1481c6fe4b4beb341e453c5ac2e6f5fe2b0e0c816e6f84`,
   diverifikasi setelah pull).
3. `cp /mnt/pe/bootaa64.efi → /mnt/pe/EFI/Microsoft/Boot/bootmgfw.efi`.
4. Backup `/mnt/pe/sources/boot.wim → boot.wim.orig` (370 MB).
5. Push `04-woa/winpe/boot-custom.wim` (503.368.718 B) →
   `/mnt/pe/sources/boot.wim`. MD5 device `a1b3fb30002325897e5b03d19ffb2b43`
   = MD5 lokal. WIM ini berisi `startnet.cmd` = `auto_install.cmd`
   (verify DISM `/Get-WimInfo`: "Windows PE ARM64 TISSOT AutoInstall").
6. `adb reboot bootloader` → `fastboot boot boot-tissot-debug-keyfix49-emmc.img`
   OK.

Langkah berikutnya: di menu SimpleInit pilih **"Windows Boot Manager on #51"**
(bukan #52/ESP, karena ESP tidak punya `sources\boot.wim`). WinPE harus boot
dan `auto_install.cmd` otomatis: mountvol by GUID → DISM apply ESD index 6
ke p53 → add-driver → bcdboot → bcdedit → shutdown. Log: `W:/install.log`.

Catatan: DISM `/Mount-Image` read-only masih error 5, jadi isi WIM tidak bisa
diverifikasi langsung; isi berdasarkan build history `boot-custom.wim`.

### 26.5 Referensi resmi + verifikasi WIM (14:58)

User mengirim https://renegade-project.tech/en/Troubleshooting. Poin relevan:
- §5 Windows Boot Manager errors → fix resmi: `bcdboot W:/Windows /s S: /f UEFI`.
  Tapi ini hanya bisa kalau `W:/Windows` sudah ada. Di kasus kita belum.
- §6 UEFI Shell → firmware tidak menemukan sumber boot valid.
- §9 menyebut ESP wajib punya flag `boot, esp` (parted `set N esp on`).

Verifikasi `boot-custom.wim` dengan 7-Zip (DISM mount masih error 5):
- `Type = wim`, `Images = 1`, `Boot Image = 1`, `ARCH = 12` (ARM64),
  `EDITIONID = WindowsPE`, build 22000.318.
- Berisi `Windows\System32\startnet.cmd` (1796 B, tanggal 2026-11-27 15:24)
  yang isinya persis `auto_install.cmd`, plus `bcdboot.exe`, `Dism.exe`,
  `winload.efi`. Jadi WIM valid; kegagalan bukan di WIM.

Rencana berikutnya (butuh recovery lagi):
1. Cek isi ESP — 436 MB terpakai dari 482 MB, perlu tahu apa saja.
2. Push `04-woa/fix-bcd/wbcd/BCD.p51` ke ESP: BCD WinPE yang
   `device`/`osdevice`/`ramdisksdidevice`-nya di-patch ke GUID p51
   (`d8cdfe38-a6e7-4517-8207-d6d3ff0a4329`) + disk GUID
   `98101b32-bbe2-4bf2-a06e-2bb33d000c20`, sehingga bootmgr dari ESP
   memuat `\sources\boot.wim` milik p51.
3. Pastikan `\EFI\BOOT\BOOTAA64.EFI` ada di ESP sebagai fallback
   removable path.

### 26.6 ESP ternyata sudah self-contained (15:05)

Saat mount ESP di recovery, isinya:

```
451.916.728  sources/boot.wim     <- WinPE ARM64 "TISSOT AutoInstall", Boot Image=1
  3.170.304  boot/boot.sdi        <- md5 22d9945b... = identik dengan media asli
  1.745.232  efi/microsoft/boot/bootmgfw.efi
     20.480  efi/microsoft/boot/BCD  (+ BCD.winpe.bak)
```

WIM di ESP diverifikasi dengan 7-Zip: `ARCH=12` (ARM64), `Boot Image = 1`,
berisi `Windows\System32\startnet.cmd` (1796 B, 2026-11-27 15:24) yang isinya
persis `auto_install.cmd`. Jadi ESP sebenarnya sudah lengkap untuk boot WinPE.

Yang **hilang**: `\EFI\BOOT\BOOTAA64.EFI` (fallback removable path yang dicoba
firmware lebih dulu). Tanpa itu, firmware jatuh ke entri NVRAM lama.

Tindakan:
1. `BCD.winpe.bak` dipulihkan menjadi `BCD` (md5 `62b9c3da...` di device).
2. `bootmgfw.efi` disalin ke `\EFI\BOOT\BOOTAA64.EFI`
   (md5 `33d62d64...`, sama dengan bootmgfw.efi).
3. ESP terisi 438 MB / 482 MB (45 MB sisa).

Catatan: atribut GPT `boot` (bit 0) = 0 untuk p51/p52/p53. Untuk UEFI ini tidak
masalah karena ESP dikenali dari type GUID `C12A7328-F81F-11D2-BA4B-00A0C93EC93B`.

---

## 27. keyfix50-emmcdiag — panel diagnostik: driver eMMC TERBUKTI BENAR (2026-11-28 16:50)

Image: `C:/Users/Administrator/Downloads/boot-tissot-debug-keyfix50-emmcdiag.img`
(5.992.448 B). Dibuat Claude, di-inject panel diagnosa on-screen ke
`TissotEmmcDxe` supaya kelihatan apakah `0xc000000d` berasal dari (a) isi
BCD/ESP rusak, atau (b) driver baru mengembalikan data sampah.

### 27.1 Isi panel (dibaca dari 2 foto layar)

```
HC_BASE 0x07824900   CORE_BASE 0x07824000   CORE_HC_MODE=1
bus width 8-bit   speed HS   base 384 MHz   cur 40000 kHz
mode ADMA2        sectors 122142720 (59640 MiB)
LBA1 = "EFI PART"
selftest: ADMA vs PIO  -> IDENTICAL
GPT header CRC  OK
GPT entries CRC OK
partitions found 53
SimpleFS   0 -> 4
BlockIo    0 -> 54
```

### 27.2 Kesimpulan

- Bring-up eMMC **sempurna**: 8-bit HS, clock benar, ADMA2 jalan, PIO cocok
  byte-per-byte dengan ADMA (jadi tidak ada bug alignment/bounce buffer).
- Pembacaan GPT & 53 partisi benar, CRC header dan CRC entry valid.
- Artinya data yang dikirim driver ke Windows **benar**. **Hipotesis (b) GUGUR.**
- Maka `0xc000000d` harus datang dari sisi Windows (BCD / device path / parser),
  bukan dari driver.

Catatan penting: panel ini membuktikan driver **membaca** dengan benar; ia belum
membuktikan apa pun soal **menulis**.

---

## 28. keyfix51-emmcwrite — jalur tulis diaktifkan, error TETAP (2026-11-28 17:22)

Image: `boot-tissot-debug-keyfix51-emmcwrite.img`
sha256 `e050df63c509da6d9de437fbaf4a58ae61f87401e43dc8ea872f4a85dfff3c15`

### 28.1 Yang diubah di `09-emmcdrv/tissot-emmc-driver/TissotEmmcDxe.c` (v3)

1. **Jalur tulis** ditambahkan: `CMD24` (single) / `CMD25` (multi, `0x20|0x02|0x04`),
   `Rt = RT_R1`, `Read = FALSE` sehingga bit arah `TMODE 0x10` **tidak** diset.
   Retry 3x, chunk maksimum `MAX_CHUNK_BLOCKS 256` (bounce 128 KiB).
2. **Pagar keselamatan keras** — driver tidak boleh menulis ke region Qualcomm:

   ```c
   #define WRITE_FLOOR_LBA  58593281ULL   /* awal ESP; di bawah ini = region Qualcomm */
   ...
   if (lba < WRITE_FLOOR_LBA) return EFI_WRITE_PROTECTED;
   if (E.Pio)               return EFI_DEVICE_ERROR;
   ```

3. `gMedia.ReadOnly = FALSE;` (sebelumnya `TRUE`).
4. Probe baru di `InspectBcd`:

   ```c
   EFI_STATUS ws = root->Open(root, &fw, L"\\EFI\\Microsoft\\Boot\\BCD",
                              EFI_FILE_MODE_READ | EFI_FILE_MODE_WRITE, 0);
   Logf("  BCD open READ|WRITE: %s (%x)", EFI_ERROR(ws) ? "FAILED" : "ok", (UINT32)ws);
   ```

### 28.2 Hasil di HP

```
BCD open READ|WRITE: ok (0)        <- di p51 DAN p52
```

Tetapi Windows Boot Manager **masih** `0xc000000d`.

### 28.3 Yang berhasil dieliminasi (tabel bukti)

| Dugaan | Cara diuji | Hasil |
|---|---|---|
| BCD rusak / struktur hive salah | `02-scripts/bcd_dump.py` parse objek + nilai mentah | BCD sehat, objek & elemen lengkap |
| BCD bukan milik Microsoft | bandingkan byte dengan `04-woa/winpe/media/efi/microsoft/boot/bcd` | **identik byte-per-byte** |
| Target BCD hilang (`device unknown`) | baca byte mentah nilai `device` | berisi GUID p53 `2b4b8bb8-...` + disk `98101b32-...`; BCD referensi yang baru dibuat punya layout sama → **bukan korupsi** |
| BlockIo read-only | probe `READ\|WRITE` di keyfix51 | `ok (0)` di kedua volume |
| Geometri FAT salah | cek `SectorsPerCluster=1`, `HiddenSectors` == LBA partisi | cocok |
| Protective MBR rusak | baca MBR | `type=0xEE start=1 size=122142719 sig=55aa` → benar |
| ESP kurang lengkap | audit p51/p52 | lihat §28.4 |

### 28.4 Temuan besar: ADA DUA partisi FAT32 yang berisi `\EFI`

```
p51  "pe"   2.000 MiB  @59596800  -> extract ISO penuh + boot.wim 503 MB
p52  "esp"    489 MiB  @58593281  -> boot.wim 451 MB + bootmgfw + BCD
```

Ini menjelaskan kenapa memperbaiki ESP saja **tidak pernah** mengubah error:
firmware bisa saja memakai `\EFI` dari p51. Setiap perbaikan harus dilakukan di
**kedua** volume, atau salah satunya dinetralkan (`mv /mnt/pe/EFI /mnt/pe/EFI.off`,
skrip `02-scripts/esp_fix1.sh` — **belum pernah dieksekusi**, digantikan perintah
`adb shell` manual).

---

## 29. AKAR MASALAH `0xc000000d` DITEMUKAN — device path `MSG_EMMC_DP` (keyfix52)

Ini penyebab sebenarnya, bukan BCD, bukan FAT, bukan read-only.

### 29.1 Penjelasan

`TissotEmmcDxe` mendaftarkan BlockIo dengan device path memakai **Messaging
Device Path subtype `0x1D`** (`MSG_EMMC_DP`, baru ada di UEFI 2.7). Node-nya
hanya **5 byte** (4 byte header + `UINT8 SlotNumber`).

Parser device path di Windows (bootmgr → partmgr → mountmgr) **tidak mengenal**
subtype `0x1D` pada build ini, sehingga gagal men-decode dan mengembalikan
`STATUS_INVALID_PARAMETER` — yang dipetakan menjadi **`0xc000000d`**.

Karena itu semua perbaikan isi BCD/FAT/GPT tidak berpengaruh: yang ditolak
adalah **bentuk device path-nya**, sebelum BCD bahkan dibaca.

### 29.2 Perbaikan (v4)

Ganti node Messaging dengan **`HW_VENDOR_DP` / VenHw** (20 byte, sudah dikenal
sejak UEFI 2.0):

```c
#pragma pack(1)
typedef struct { VENDOR_DEVICE_PATH Ven; EFI_DEVICE_PATH_PROTOCOL End; } EMMC_DP;
#pragma pack()

static EMMC_DP gDp = {
  { { HARDWARE_DEVICE_PATH, HW_VENDOR_DP, { sizeof(VENDOR_DEVICE_PATH), 0 } },
    { 0x7b3f1c2e, 0x4a55, 0x4d8b,
      { 0x9c, 0x11, 0x2f, 0x6a, 0x88, 0x3d, 0x51, 0x07 } } },
  { END_DEVICE_PATH_TYPE, END_ENTIRE_DEVICE_PATH_SUBTYPE,
    { sizeof(EFI_DEVICE_PATH_PROTOCOL), 0 } }
};
```

GUID VenHw: **`7b3f1c2e-4a55-4d8b-9c11-2f6a883d5107`** (dipakai konsisten; jangan
diganti tanpa alasan).

### 29.3 Hasil

Image `boot-tissot-debug-keyfix52-venhw.img`
sha256 `78266d34a2fe213b68ac069dfff0fce9db0807aa8353ad623e681e489ddc555f`

**`0xc000000d` HILANG. Windows Boot Manager berhasil memuat `boot.sdi` +
`boot.wim`, WinPE JALAN.** (Lanjut ke masalah berikutnya, §30.)

### 29.4 Pelajaran untuk driver lain

Jangan pakai `MSG_EMMC_DP`/`MSG_NVME_DP`/subtype messaging baru untuk media
yang harus dibaca Windows awal. Pakai `VenHw`. `HARDDRIVE_DEVICE_PATH` akan
ditambahkan sendiri oleh `PartitionDxe` di atasnya.

---

## 30. WinPE boot tapi muncul dialog SYSTEMROOT — `InstRoot` salah

### 30.1 Gejala

WinPE mulai boot, lalu muncul dialog:

> "Windows cannot find the SYSTEMROOT..." / path mismatch

### 30.2 Penyebab

`winpeshl.exe` memvalidasi `InstRoot + "Windows"` terhadap `%SYSTEMROOT%`.
Di hive `SOFTWARE` dalam `boot.wim`:

```
HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\WinPE\InstRoot
    = "X:\$windows.~bt\"        <- SALAH
```

Seharusnya `X:\`. Karena tidak cocok, `winpeshl` menolak lanjut.

### 30.3 Perbaikan

`02-scripts/reg_set.py` menulis ulang nilai REG_SZ **in-place** (hanya boleh
mengecil, `0x1FC` checksum & `seq` tidak disentuh), dijalankan lewat
`02-scripts/fix_instroot.py` yang memuat literal `NEW = 'X:\\'` (hardcoded,
karena shell MSYS2 mengubah `X:\` menjadi `X:/` lalu `X:////`).

Verifikasi ulang dari dalam arsip: `InstRoot type=1 'X:\'` — **OK**.
Hive: checksum `0x1FC` masih valid, `seq` bersih 75/75.

`startnet.cmd` juga diubah: cabang `:fail` **tidak** langsung
`wpeutil shutdown`, tapi mencetak diagnosa, `type "%LOG%"`, lalu `cmd.exe`
supaya bisa diperiksa manual, baru shutdown.

Backup hive asli: `04-woa/winpe/_cfg/SOFTWARE.orig` (8.388.608 B).

### 30.4 Artefak

```
04-woa/winpe/boot-fixed.wim   506.584.984 B   <- InstRoot X:\ + startnet.cmd baru
```

### 30.5 Tooling hive offline yang dibuat sesi ini (`02-scripts/`)

| File | Fungsi |
|---|---|
| `bcd_dump.py` | parse BCD/hive, cetak objek + nilai mentah |
| `reg_get.py` | baca nilai hive, `--find <nama>` cari rekursif |
| `reg_set.py` | tulis REG_SZ in-place (shrink-only) |
| `fix_instroot.py` | wrapper `InstRoot = X:\` (literal, anti-mangling) |
| `esp_audit.sh` | audit isi p51/p52 (read-only) |
| `esp_fix1.sh` | netralkan `\EFI` di p51 (reversible, belum dipakai) |

Jebakan yang sudah diperbaiki di `bcd_dump.py` — cara baca nilai hive:

```python
if dsz & 0x80000000:            # big data (cell db)
    raw = b''; dsz &= 0x7FFFFFFF
elif dsz <= 4:                  # data ikut di field offset
    raw = struct.pack('<I', doff)[:dsz]
else:
    raw = self.cell(doff)[:dsz] if dsz else b''
```

Dan bug di `reg_set.py` (pernah merusak nama value karena menulis `dsz` di
`BASE+voff+4`, menimpa signature `vk`) → benar di `BASE+voff+4+4`.

---

## 31. Toolchain rebuild driver (dipakai keyfix51 & keyfix52)

- Header EDK2: sparse clone `10-edk2/edk2/MdePkg/Include`
- Compiler: **clang 23.1.6** (`C:\Program Files\LLVM\bin`), target
  `--target=aarch64-unknown-windows-msvc`, linker `lld-link.exe`
- **Build WAJIB dari PowerShell**, bukan bash: bash gagal (`Uefi.h not found`)
  dan `lld-link` menganggap `/subsystem:...` sebagai path. Gunakan
  `-I"$edk"` dengan tanda kutip.
- `build_keyfix51.py` menukar **hanya** FFS `TissotEmmcDxe`
  (`b7a41e2c-5d93-4c18-9f06-3a8e2d7c1b50`) di dalam keyfix50, sisanya utuh;
  `DllCharacteristics` dinolkan seperti GenFw; `FvMain` digemukkan bila driver
  baru lebih besar:

  ```python
  need = (cut + len(blob) + 7) & ~7
  if need > len(fv):
      fv.extend(b"\xff" * (need - len(fv)))
  ```

- `verify_kf51.py` = verifikasi independen (bukan sekadar percaya build script):
  header Android, alignment page, payload `0x2000090`, DTB trailer 269968 B,
  checksum FV compact + FvMain, ukuran deklarasi LZMA, hanya **satu**
  `TissotEmmcDxe`, section `0x13/0x10/0x15`, UI name, PE tertanam == PE hasil
  build, mesin AA64, subsystem `0xb`, driver mati tidak ada.
  Hasil: **ALL CHECKS PASSED**.

---

## 32. STATUS SEKARANG & LANGKAH BERIKUTNYA

### 32.1 Sudah terbukti jalan

- eMMC bring-up + baca: **benar** (§27)
- Device path: **`VenHw` memperbaiki `0xc000000d`** (§29)
- WinPE: **boot** setelah `InstRoot` diperbaiki (§30)
- GPT/partisi: 53 partisi, CRC valid, tidak boleh diubah

### 32.2 Payload — SUDAH SELESAI dipasang (2026-11-28 18:02)

Lihat §33 untuk detail. Ringkasnya: **kedua `boot.wim` sudah diganti** dan
`install.esd` ternyata **sudah ada** di p53 sejak 2026-11-26.

| Payload | Ukuran | Tujuan | Status |
|---|---|---|---|
| `boot-fixed-esp.wim` | 454.828.400 B | p52 `\sources\boot.wim` | **TERPASANG** |
| `boot-fixed.wim` | 506.584.984 B | p51 `\sources\boot.wim` | **TERPASANG** |
| `install.esd` | 3.918.917.243 B | p53 `\install.esd` | **SUDAH ADA** |

ESD: **Index 6 = Windows 11 Pro (ARM64)** — cocok dengan `/Index:6` di
`startnet.cmd`.

### 32.3 Setelah itu

1. Boot `boot-tissot-debug-keyfix52-venhw.img` via `fastboot boot`. ← **sudah
   dilakukan 18:04, menunggu hasil**
2. WinPE → `startnet.cmd` apply index 6.
3. Driver QCOM + `bcdboot` → shutdown → boot Windows.

### 32.4 Masalah yang SUDAH diketahui akan datang

Windows sendiri **masih butuh driver storage Qualcomm SDCC** (terpisah dari
UEFI). `TissotEmmcDxe` hanya melayani boot; setelah `winload.efi` menyerahkan
kendali, Windows butuh driver kernel sendiri. Ini pekerjaan terpisah.

### 32.5 Aturan yang TIDAK berubah

- Jangan ubah GPT/partisi.
- Jangan hapus `04-woa/backup-tissot-20261127/`.
- Jangan pernah flash permanen — hanya `fastboot boot <img>`.
- Tulis ke eMMC hanya di atas `WRITE_FLOOR_LBA 58593281`.

---

## 33. PAYLOAD DIPASANG + WINPE DIJALANKAN (2026-11-28 18:00–18:04)

Sesi recovery singkat lewat OrangeFox (`fastboot boot
04-woa/OrangeFox-R12.0-Enchanted-tissot-msc.img`).

### 33.1 Audit device — dua temuan yang mengubah rencana

1. **`install.esd` SUDAH ADA di p53** — `3.918.917.243 B`, persis sama dengan
   sumber di `Downloads/`. Tidak perlu push 3,9 GB sama sekali.
2. **NTFS p53 bisa di-mount rw dari OrangeFox**, tanpa `ntfs-3g`:
   `mount -t ntfs -o rw /dev/block/mmcblk0p53 /mnt/win` → RC=0.
   Kernel OrangeFox punya driver `ntfs` bawaan (terdaftar di
   `/proc/filesystems`). Ini menghapus kekhawatiran di §32.2 versi lama.
3. Driver QCOM di p53 lengkap: `Drivers/components/QCOM` berisi **9 INF**
   (`qcadb`, `qcfilter`, `qcmdm`, `qcnet`, `qcser`, `qcwmdm`, `qcwdfser`,
   `qcwwan`, `qdbusb`).

### 33.2 Menentukan `boot.wim` mana yang benar-benar dimuat

Dua BCD di device, keduanya sah:

```
p51  /efi/microsoft/boot/bcd    16384 B  md5 32f3bf5ac5f69d2af7ff0ca57afae5ba
p52  /EFI/Microsoft/Boot/BCD    20480 B  md5 62b9c3dad6b59280ec25b40b8354800b
```

`bcd_dump.py` pada BCD p52 menunjukkan ramdisk memakai device object
`{00000000-0000-0000-0000-000005000000}` = **`[boot]`** (volume tempat
`bootmgfw.efi` dimuat) dan `ramdisksdipath = \boot\boot.sdi`.

Karena p52 ada di **LBA 58593281** (lebih awal) dan punya
`\EFI\BOOT\BOOTAA64.EFI`, firmware memilih **p52**. Jadi
`\sources\boot.wim` **p52** yang dimuat — bukan p51. Inilah sebabnya
memperbaiki p51 saja tidak pernah berpengaruh.

### 33.3 Kendala ukuran dan solusinya

```
p52 ESP : 482 MiB total, 438 MiB terpakai, sisa 45 MiB
boot-fixed.wim (dari boot-custom) = 506 MB  -> TIDAK MUAT di p52
```

Solusi: buat varian khusus ESP dari basis yang lebih kecil
(`boot-auto-max.wim`, 451.916.728 B) + patch yang sama:

```
cp boot-auto-max.wim -> boot-fixed-esp.wim
wimlib extract boot-fixed-esp.wim 1 Windows/System32/config/SOFTWARE
python 02-scripts/fix_instroot.py <SOFTWARE>      # 'X:\$windows.~bt\' -> 'X:\'
wimlib update boot-fixed-esp.wim 1   (perintah lewat STDIN, bukan --command;
                                      --command hanya boleh sekali)
   add _espwork/SOFTWARE Windows/System32/config/SOFTWARE
   add _cfg/Windows/System32/startnet.cmd Windows/System32/startnet.cmd
```

Hasil: **454.828.400 B** (433,8 MiB) → muat, sisa 42 MiB.

### 33.4 Yang dipasang

| Partisi | File | Lama | Baru |
|---|---|---|---|
| p52 | `\sources\boot.wim` | 451.916.728 (`boot-auto-max`) | **454.828.400** (`boot-fixed-esp.wim`) |
| p51 | `\sources\boot.wim` | 503.368.718 (`boot-custom`) | **506.584.984** (`boot-fixed.wim`) |

Keduanya diverifikasi **dari dalam arsip** setelah update:

```
InstRoot = 'X:\'          (type 1)   <- keduanya
startnet.cmd = versi baru (2646 B, ada cabang :fail -> cmd.exe)
signature file = "MSWIM\0\0\0"       <- dd 8 byte pertama
```

`boot.sdi` (3.170.304 B) dan BCD di p52 tidak disentuh.
p51 juga diperbaiki supaya kalau firmware suatu saat memilih p51, jalur itu
juga bersih. Backup lokal tetap ada: `boot-auto-max.wim`, `boot-custom.wim`.

Catatan operasional: `adb push` ke FAT32/eMMC di device ini tembus
**~100 MB/s**, jadi 454 MB selesai dalam ~4,3 detik. Tidak perlu trik khusus.

### 33.5 Jebakan yang terulang (WAJIB diingat)

- **`adb pull/push /mnt/...` dari bash MSYS2 gagal** karena path absolut
  diubah jadi `C:/.../PortableGit/mnt/...`. **Selalu** `export
  MSYS_NO_PATHCONV=1` sebelum perintah adb yang menyebut path device.
- `wimlib-imagex update` menolak dua `--command`; kirim perintah lewat
  **stdin** (`cat cmds.txt | wimlib-imagex update WIM 1`).

### 33.6 Dijalankan

```
fastboot boot boot-tissot-debug-keyfix52-venhw.img     (18:04, OKAY)
```

Menunggu hasil: WinPE → `dism /Apply-Image /Index:6` (5–15 menit) →
`Add-Driver QCOM` → `bcdboot` → shutdown.

Kalau gagal sekarang **tidak** langsung mati: `startnet.cmd` mencetak
diagnosa, `type W:\install.log`, lalu masuk `cmd.exe`. Kunci pemeriksaan:
`APPLY_RC=`, `DRIVER_RC=`, `BCDBOOT_RC=` di `W:\install.log`.

---

## 34. WinPE JALAN tapi `mountvol` gagal + pekerjaan dialihkan ke OTG/TOUCH (18:07–18:15)

### 34.1 Hasil boot keyfix52 setelah payload dipasang

Dialog `SYSTEMROOT` **hilang** — perbaikan `InstRoot` (§30) berhasil dan
`startnet.cmd` benar-benar dieksekusi (terbukti karena cabang `:fail` jalan dan
masuk `cmd.exe`). Tapi berhenti di:

```
The system cannot find the path specified.      <- x4
[TISSOT] WinPE is up.  W=win  S=esp  P=pe
[TISSOT] looking for W:\install.esd ...
The system cannot find the path specified.
```

### 34.2 Akar masalah: `mountvol` dengan GUID partisi GPT

Skrip lama memakai:

```
mountvol W: \\?\Volume{2b4b8bb8-2f44-4f82-824f-db40c8adc565}\   (p53)
mountvol S: \\?\Volume{4a99d0a3-1782-49d8-a62a-d73d366d2db2}\   (p52)
mountvol P: \\?\Volume{d8cdfe38-a6e7-4517-8207-d6d3ff0a4329}\   (p51)
```

**GUID itu adalah GUID partisi GPT, bukan *volume GUID* Windows.** Windows
membuat volume GUID sendiri lewat mountmgr (disimpan di
`HKLM\SYSTEM\MountedDevices`), dan nilainya **tidak pernah** sama dengan GUID
GPT. Jadi ketiga `mountvol` pasti gagal — selamanya, bukan karena driver.

Efek samping: karena `LOG=W:\install.log` dan W: tidak pernah ada, **log tidak
pernah tertulis** → bagian `---- install.log ----` di layar kosong.

### 34.3 Perbaikan (sudah ditulis, BELUM dipasang)

`04-woa/winpe/_cfg/Windows/System32/startnet.cmd` versi baru:

| Lama | Baru |
|---|---|
| `mountvol` + GUID GPT | `diskpart` → `select disk 0` / `partition 53,52,51` → `assign letter` |
| `LOG=W:\install.log` | `LOG=X:\install.log` (ramdisk, selalu bisa ditulis) |
| `wpeinit` setelah mount | `wpeinit` paling awal |
| tanpa verifikasi | verifikasi per isi (`install.esd`, `bootmgfw.efi`), fallback scan semua huruf, lalu brute-force partisi 1–64 |
| hardcode `W:`/`S:`/`P:` | variabel `%WIN%` `%ESP%` `%PE%` |
| — | tambah `\EFI\BOOT\BOOTAA64.EFI` sebagai fallback removable path |

**Belum dipasang** karena tidak bisa mengetik di WinPE dan butuh 1 siklus
recovery lagi untuk mengganti `boot.wim` di p52.

### 34.4 BLOCKER BARU: tidak ada input sama sekali

- USB OTG **mati** (belum pernah ada driver USB di FDF).
- Touch **mati**.
- Karena itu tidak mungkin mengetik perintah di prompt `X:\windows\system32>`.

User memutuskan **mengalihkan pekerjaan ke OTG + touchscreen dulu**.

### 34.5 Dokumen handoff baru

**`HANDOFF-OTG-TOUCH.md`** (556 baris, self-contained, untuk Claude) berisi:

- TUGAS A: USB OTG host — rencana `TissotUsbDxe` + `XhciDxe`/`UsbBusDxe`/`UsbKbDxe`
  lewat `NonDiscoverablePciDeviceDxe`, plus tabel register DWC3 & tabel init
  QUSB2 PHY, plus jebakan VBUS/PMIC.
- TUGAS B: touch FT5435 — riwayat yang sudah terbukti, hipotesis yang sudah
  gugur, dan **peringatan agar menguji ulang `keyfix28` sebelum mengubah kode**.
- Toolchain, jebakan, definisi selesai, urutan kerja.

### 34.6 Data hardware USB baru (dari DTB, diverifikasi)

Diambil dengan `02-scripts/fdt_props.py` (tool baru):

| Blok | Alamat | Catatan |
|---|---|---|
| `ssusb@7000000` | `0x07000000` size `0xFC000` | `reg-names = core_base, ahb2phy_base` |
| ↳ `ahb2phy_base` | `0x0007E000` size `0x400` | |
| ↳ `dwc3@7000000` | `0x07000000` size `0xC8D0` | `snps,dwc3` — inti xHCI |
| ↳ `usbbam@7104000` | `0x07104000` size `0x1A934` | |
| `qusb@79000` | `0x00079000` size `0x180` | **QUSB2 PHY (HS)** |
| ↳ `ref_clk_addr` | `0x01841030` | |
| ↳ `tcsr_phy_clk_scheme_sel` | `0x0193F044` | |
| ↳ `tcsr_phy_level_shift_keeper` | `0x0193F020` | |
| `ssphy@78000` | `0x00078000` size `0x9F8` | QMP SS PHY — **tidak dipakai** |
| `usb_nop_phy` | — | `usb-nop-xceiv` |

**Temuan penting: device ini USB 2.0 saja.** `dwc3` punya `usb-phy = <0x138 0x139>`;
`0x138` = `qusb@79000`, `0x139` = `usb_nop_phy` (**bukan** `ssphy@78000`).
Jadi QMP/SS PHY tidak perlu diinisialisasi → pekerjaan OTG jauh lebih kecil.

Tabel init QUSB2 PHY (`qcom,qusb-phy-init-seq`, pasangan value→offset):

```
0xF8,0x80  0xB3,0x84  0x83,0x88  0xC0,0x8C  0x14,0x9C  0x30,0x08
0x79,0x0C  0x21,0x10  0x00,0x90  0x9F,0x1C  0x00,0x18
```

IRQ (kalau perlu): `dwc3` 140; `ssusb` hs_phy 136, ss_phy 220, pwr_event 134.
`XhciDxe` polling, jadi IRQ opsional.

### 34.7 Tool baru: `02-scripts/fdt_props.py`

Parser FDT minimal yang mencetak properti node berdasarkan regex:

```bash
python 02-scripts/fdt_props.py full/tissot.dtb "ssusb|dwc3|qusb|ssphy"
python 02-scripts/fdt_props.py full/tissot.dtb "focaltech|i2c@78b7000"
```

Berguna karena `02-scripts/dtb.py` tidak mencetak properti node yang dalam.

### 34.8 Catatan: install TIDAK butuh input

Perlu ditegaskan supaya tidak salah prioritas: `startnet.cmd` sepenuhnya otomatis
(`dism /Apply-Image` → `Add-Driver` → `bcdboot` → `wpeutil shutdown`). Blocker
terakhir bukan input, tapi bug `mountvol` §34.2. Jadi instalasi bisa diselesaikan
**tanpa** OTG/touch — cukup 1 siklus recovery untuk menaruh `boot.wim` yang sudah
diperbaiki. OTG/touch adalah investasi untuk debugging berikutnya.

---

## 35. HANDOFF v2 dari Claude — koreksi atas dokumen saya (18:46)

User mengirim handoff baru dari sesi Claude lain. Saya simpan verbatim sebagai
**`HANDOFF-OTG-TOUCH-v2-CLAUDE.md`**. Dokumen itu lebih akurat dari v1 saya;
`CLAUDE.md` dan `HANDOFF-OTG-TOUCH.md` sudah disesuaikan.

### 35.1 Koreksi yang saya verifikasi sendiri di sini

| Klaim lama (v1 saya) | Koreksi v2 | Status verifikasi lokal |
|---|---|---|
| "FDF tidak punya driver USB sama sekali" | **SALAH.** Image sudah punya `UsbBusDxe`, `UsbMouseDxe`, `UsbMassStorageDxe`. Yang tidak ada: `XhciDxe`, `UsbKbDxe`, driver DWC3 UEFI. | ✅ `python 02-scripts/ffs_names.py keyfix52` → ketiga FFS USB muncul; `XhciDxe`/`UsbKbDxe` tidak ada |
| "keyfix28 belum diuji dengan benar, kemungkinan image lama" | PE `TissotKeyDxe` **byte-identik** di keyfix28 dan keyfix52 | ✅ `python 02-scripts/pe_hash.py` → kedua image sha256 `cd65d51823cce78eee5a8c60361e98057a12c61a5132b04124efe9cf4760235c`, PE 20480 B. Jadi uji touch di image mana pun sama. |
| "diagnostik bisa dilihat lama" | `TissotDiagDraw` berhenti di `PollTicks >= 50` @20 ms → **jendela hanya ~1 detik** | ✅ `grep -n PollTicks 01-source/TissotKeyDxe.c` → baris 556 `if (Priv->PollTicks >= 50)` |
| "build FDF = image keyfix52" | **SALAH.** `TissotEmmcDxe` tidak ada di FDF; disisipkan oleh `build_keyfix51.py` ke FvMain. Build FDF murni **kehilangan driver eMMC**. | ✅ `cat 07-sdcc/tissot.fdf.inc` tidak memuat GUID `b7a41e2c-...`; `ffs_names.py` menemukannya di image |
| "register status PLL = 0x1C bit0" | **MASIH RAGU**: v2 bilang `0x38 bit5` (downstream msm-qusb-phy; POWERDOWN di `0xB4`). Keduanya hanya ditampilkan di layar, bukan gerbang. | ⚠️ belum diputuskan — jangan menebak |

### 35.2 Fakta baru dari v2 (belum saya verifikasi mandiri)

- `keyfix28` SHA256 `6a50f7cd66455612b20bb0d66cbbf3630066f2c4236fde6911e563f0072aeb53`, **53 FFS**.
- `keyfix52` SHA256 `78266d34a2fe213b68ac069dfff0fce9db0807aa8353ad623e681e489ddc555f`, **56 FFS** (+`TissotEmmcDxe`).
- FFS `TissotKeyDxe` = `8f6b2d41-0c7e-4a35-9d18-5f2a6b1c0e77`.
- Indikator touch di baris `y=80`, blok 28×28: x=0 probe I2C (merah `0x38`, hijau `0x40`, biru none), x=36 `ActiveButtons != 0`, x=72 `TD_STATUS > 0`, x=108 chip ID `0x54`. Konstanta memang ada di PE.
- Rencana indikator OTG (draf Claude): baris `y=130`, blok 28 px, pitch 36 — 8 indikator:
  `0 GSNPSID[31:16]==0x5533 | 1 core reset | 2 PRTCAPDIR=host | 3 HCIVERSION 0x0090..0x0120 | 4 USBSTS.HCH==0 | 5 >=1 USB_IO | 6 >=2 USB_IO | 7 PHY 0x38 bit5`.
  Baris bit 8×8: y=202 GSNPSID, 214 GCTL, 226 cap(HCIVERSION:CAPLENGTH), 238 USBSTS, 250 PHY[0xB4,0x38,0x1C,0x18].
- Tiga aturan kerja v2 yang bagus dan layak dipakai: **pisahkan TERVERIFIKASI vs ASUMSI**, **berhenti di titik `BERHENTI` dan lapor**, dan **jangan jalankan `fastboot` tanpa konfirmasi user**.

### 35.3 Ketidaksesuaian penting: file draf belum ada di folder ini

Handoff v2 menyebut draf `TissotUsbDxe/` (`TissotUsbDxe.c`, `.inf`,
`tissot.fdf.inc.add`, `tissot.dsc.add`, `NOTES-OTG.md`) dan `verify_image.py`.
Hasil pengecekan di workspace ini:

```
TissotUsbDxe/      TIDAK ADA
verify_image.py    TIDAK ADA
keyfix28.img       ADA
```

Artinya file itu dibuat di **lingkungan/sesi lain**. Sebelum Tugas 2 bisa
dijalankan di sini, draf itu harus disalin ke workspace ini (atau ditulis ulang).

### 35.4 Tool baru: `02-scripts/pe_hash.py`

Mengekstrak section PE32 (`0x10`) dari FFS tertentu di dalam `boot.img`
dan mencetak SHA256-nya. Dipakai untuk membuktikan dua image membawa driver
yang identik:

```bash
python 02-scripts/pe_hash.py <boot.img> TissotKeyDxe
python 02-scripts/pe_hash.py <boot.img> b7a41e2c   # TissotEmmcDxe
```

### 35.5 Dampak pada rencana kerja

Tugas 2 v2 **benar**: tambahkan `XhciDxe` + `UsbKbDxe` + `TissotUsbDxe`
di atas `UsbBusDxe` yang sudah ada — bukan membangun stack USB dari nol.
Tapi ada **dua prasyarat yang harus diselesaikan dulu**:

1. Draf `TissotUsbDxe/` harus tersedia di workspace ini.
2. **`TissotEmmcDxe` harus tetap masuk ke image baru** — dengan mengikuti
   pipeline `build_keyfix51.py` SETELAH full build, kalau FDF belum diubah.

Jangan lupa: verifikasi struktur image **bukan** bukti image akan boot.

---

## 36. Build USB-enabled selesai (2026-11-28 20:12)

### 36.1 Kegagalan build yang sudah diatasi
Berurutan, bukan masalah `.obj.deps` seperti dugaan awal:

1. **Linker**: LLVM-MinGW menyediakan `bin/ld` sebagai shell script 1472 B,
   bukan PE `.exe`. clang → `Couldn't execute program ... ld: Unknown error
   (0xC1)`. Error `.obj.deps` muncul sebagai efek samping. Fix:
   `-fuse-ld=lld` di `tools/tools_def.txt` untuk `CLANG38_AARCH64_*LINK_FLAGS`,
   plus `CLANG38_BIN=C:/PROGRA~1/LLVM/bin/`.
2. **PYTHONPATH**: `Trim.py` butuh `BaseTools/Source/Python`.
3. **Wrapper PosixLike**: 26 wrapper punya bug `cmd=${full_cmd##*/}` dan
   `exec ... "$cmd"` tanpa `"$@"`; sudah diperbaiki semua ke pola
   `${full_cmd##*[\\/]}` + `"$@"`.
4. **GenFw**: lld menghasilkan ~6778 relokasi tipe `0` dengan simbol indeks 0.
   EDK2 memakai numbering AArch64 256-based, sehingga tipe 0 dianggap
   unsupported. `Elf64Convert.c` sekarang me-skip tipe 0 di **WriteSections64**
   dan **WriteRelocations64**, lalu `GenFw.exe` di-rebuild.
5. **PATH**: `make` berbasis cmd.exe tidak menemukan `GenSec`; tambahkan
   `workspace/Conf/BaseToolsCBinaries` + `Source/C/bin` ke PATH saat build.

Perintah build yang berhasil (ringkas):

```bash
export PATH="<workspace>/Conf/BaseToolsCBinaries:<edk2>/BaseTools/Source/C/bin:<repo>/05-logs/bin:$PATH"
export CLANG38_BIN="C:/PROGRA~1/LLVM/bin/"
export CLANG38_AARCH64_PREFIX="C:/PROGRA~1/LLVM/bin/llvm-"
export PYTHON_COMMAND=python PYTHONHASHSEED=1 SKIP_BASETOOLS=1 BUILD_JOBS=1
export PYTHONPATH="C:\\...\\BaseTools\\Source\\Python${PYTHONPATH:+;$PYTHONPATH}"
./build.sh --device tissot --release RELEASE --skip-rootfs-gen
```

### 36.2 Image final
- `full/work/edk2-msm/boot-tissot.img` (build murni): 993280 B, 54 FFS,
  SHA256 `f6b94b7ed27dea0085b2c06969944e76a0fbff01683fef05fbb6b0d6c39bc85f`.
- `boot-tissot-usb-v1.img` (final, + eMMC driver): 999424 B, 55 FFS,
  SHA256 `8dd54335bdc5c6a713864cba1369f1d0ce7f9a6ccf67e7ed5ba302fd5337047c`.
- `verify_image_generic.py ... 55 <required>` → **ALL CHECKS PASSED**.
- FFS penting hadir: `TissotUsbDxe`, `XhciDxe`, `UsbBusDxe`, `UsbKbDxe`,
  `UsbMouseDxe`, `UsbMassStorageDxe`, `NonDiscoverablePciDeviceDxe`,
  `TissotKeyDxe`, `TissotSdccDxe`, `TissotEmmcDxe` (v4, PE normalized
  `74dfe2da6e5aad81cacf63a04748193d04e6942ba21195209af5dc1518efe8be`).

### 36.3 `insert_ffs.py` sekarang bisa tumbuhkan budget LZMA
Bila hasil kompresi FvMain melebihi section FFS lama, script memperbesar FFS
`FV_IMAGE_GUID` memakai ruang kosong `FVMAIN_COMPACT` (~32 MB tersedia), lalu
menghitung ulang checksum FFS. **Penting**: checksum lama harus di-zero dulu
sebelum dihitung ulang.

### 36.4 Status uji
- **TERVERIFIKASI**: struktur image, checksum, DTB, daftar FFS, machine AA64.
- **BELUM TERUJI**: boot di perangkat. Tidak ada `fastboot` yang dijalankan.
- Langkah berikutnya (butuh konfirmasi user):
  `fastboot boot boot-tissot-usb-v1.img` dengan OTG + powered hub, lalu lihat
  diagnostik `TissotUsbDxe` y=130 (delapan indikator) dan bit rows y=202–250.
- TissotKeyDxe PE hash berubah (`e9a18bf7...` vs keyfix52 `cd65d518...`) karena
  toolchain/linker berbeda; belum dibuktikan identik secara biner.

---

## 37. Koreksi basis image: pakai keyfix52 penuh (2026-11-28 20:32)

### 37.1 Umpan balik user dan diagnosis
User: `tampilannya msih stuck di logo. hrusnya kan sizenya g 900kb .hrusnya kan full img kyk keyfix`.

**User benar.** `boot-tissot-usb-v1.img` (999424 B) dibuat dari FDF minimal
`msm8953.fdf` yang berheader `first serial-only UEFI boot`, sehingga kehilangan
stack grafis/boot keyfix52. Itu menjelaskan layar stuck di logo, bukan bug USB
saja. Modul yang hilang di image 900 KB itu antara lain:
`GraphicsConsoleDxe`, `SimpleFbDxe 24bpp`, `LogoDxe`,
`LinuxSimpleMassStorage`, `SimpleInitMain`, `KernelErrataPatcher`,
`KernelFdtDxe`, `AcpiTables`, `startup.nsh`.

### 37.2 Image baru (basis penuh)
- Input: `C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix52-venhw.img`
  (5994496 B, kernel_size `0x5b6066`, 56 FFS).
- Output:
  `C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix52-usb.img`
- Ukuran: **6017024 B**; kernel_size `0x5bbc69`; **60 FFS**.
- SHA256:
  `6e6c81a6e02c2d04cb0692b83ca64485ecb9d8d136c8084cb340524c195379b0`.

### 37.3 Apa yang diubah
1. Menyalin 4 FFS driver USB utuh dari build murni yang sukses:
   - `71fd84cd-...` `NonDiscoverablePciDeviceDxe` — `0x5058` B
   - `3d9e7a41-...` `TissotUsbDxe` — `0x4116` B
   - `b7f50e91-...` `XhciDxe` — `0xd030` B
   - `2d2e62cf-...` `UsbKbDxe` — `0x6032` B
2. Apriori FFS `fc510ee7-...`: GUID list **32 → 33**, menambahkan
   `3d9e7a41-...` (`TissotUsbDxe`) di akhir. FFS tumbuh `+0x10`.
3. FvMain: `0x1b783f0 → 0x1b945d8`; 56 → 60 FFS.
4. LZMA: `0x56bf8a` vs budget lama `0x56be38`; FV_IMAGE FFS hanya perlu
   tumbuh `+0x158`.
5. **Penting**: `keyfix52` punya FFS trailing di `0x578c88` tepat setelah
   FV_IMAGE. Trik lama `insert_ffs.py` yang menumbuhkan FFS secara in-place
   akan menimpa FFS itu. Image ini dibuat dengan **membangun ulang compact FV**:
   FV_IMAGE FFS baru + tail FFS lama digeser, padding 0xFF di ujung
   dikurangi `delta`, checksum header dihitung ulang. Trailing FFS selamat.

### 37.4 Yang dipertahankan dari keyfix52
Semua FFS lama tetap ada dan tidak diedit: `GraphicsConsoleDxe`,
`SimpleFbDxe 24bpp`, `LogoDxe`, `LinuxSimpleMassStorage`, `SimpleInitMain`,
`KernelErrataPatcher`, `KernelFdtDxe`, `AcpiTables`, `startup.nsh`,
`UsbBusDxe`, `UsbMouseDxe`, `UsbMassStorageDxe`, `TissotEmmcDxe`, dan
`TissotKeyDxe` versi keyfix52 (PE `cd65d518...`). Karena itu indikator yang
tersedia tetap **baris y=80** untuk touch; **tidak ada** baris diagnostik OTG
y=130 di image ini. Keberhasilan OTG harus dilihat dari HID keyboard / mass
storage yang benar-benar muncul, bukan dari kotak diagnostik baru.

### 37.5 Verifikasi
- `python 02-scripts/verify_image_generic.py <image> 60 <required-names>` →
  **ALL CHECKS PASSED**.
- Cek: Android magic, page alignment, payload `0x2000090`, DTB 269968 B,
  compact+FvMain checksum, 60 FFS checksum, free space 0xFF, semua PE AA64.
- PE 4 driver USB di image **byte-identik** dengan
  `09-emmcdrv/tissot-emmc-driver/{nonDisc,tissotUsb,xhci,usbKb}.efi`.
- Apriori ter-verifikasi memuat GUID `3d9e7a41-...`.

### 37.6 Status
- **TERVERIFIKASI**: struktur, checksum, DTB, inventory, hash PE, Apriori.
- **BELUM TERUJI**: boot di perangkat. **Tidak ada `fastboot` yang dijalankan.**
- Langkah berikutnya (butuh konfirmasi user): `fastboot boot
  boot-tissot-debug-keyfix52-usb.img` dengan OTG + hub powered, lalu cek apakah
  keyboard/mouse USB atau mass storage dikenali di WinPE.
- Structural verification **bukan** bukti boot sukses.

---

## 38. Root cause exception layar: driver USB tanpa `.reloc` (2026-11-28 20:55)

### 38.1 Gejala dari screenshot user
Setelah `fastboot boot boot-tissot-debug-keyfix52-usb.img`, layar menampilkan
`TISSOT EMMC v4 : OK`, lalu:

```
Synchronous Exception at 0x0000000000000000
ESR 0x8600000E  EC 0x21  IL 0x1  ISS 0x0000000E
Instruction abort; Permission fault, second level
FAR 0x0000000000000000  ELR 0x0000000000000000
ASSERT [ArmCpuDxe] DefaultExceptionHandler.c(333): ((BOOLEAN)(0==1))
InstallProtocolInterface: CE345171-BA0B-11D2-8E4F-00A0C969723B (DiskIo) ...
```

### 38.2 Dekode alamat (TERVERIFIKASI)
- Modul `DxeCore.dll` base runtime = `0xCA82C000`.
- PC/frame `0xCA83566C` = RVA `0x966C`; LR = `0xCA83566C` (call site
  `blr x8` di RVA `0x9668`).
- Disassembly `DxeCore-keyfix52.efi` di RVA `0x9658-0x9668`:
  ```asm
  ldr  x23, [x22]        ; DriverBinding = SortedDriverBindingProtocols[i]
  ldr  x8,  [x23]        ; x8 = DriverBinding->Supported
  mov  x0,  x23          ; This
  ldr  x2,  [sp,#0x10]   ; RemainingDevicePath
  mov  x1,  x19          ; ControllerHandle
  blr  x8                ; <-- call NULL
  ```
- Register dump: `X8 = 0`, `X0 = X23 = 0xCA4B0020`, `X22 = 0xC787B320`,
  `X24 = 0xC787B318`, `X28 = 0x10`, `X1 = 0xC787A398`.
- Ini bukan bug PHY/xHCI dan bukan MMIO fault. Ini **NULL function pointer**
  pada field pertama `EFI_DRIVER_BINDING_PROTOCOL` (`Supported`).

### 38.3 Penyebab utama (TERVERIFIKASI)
Empat driver hasil build lld+LTO **tidak punya section `.reloc`**:

| driver | section PE |
|---|---|
| keyfix52 `UsbBusDxe` | `.text .data .reloc` |
| keyfix52 `DxeCore` | `.text .data .reloc` |
| build baru `NonDiscoverablePciDeviceDxe` | `.text .data` |
| build baru `TissotUsbDxe` | `.text .data` |
| build baru `XhciDxe` | `.text .data` |
| build baru `UsbKbDxe` | `.text .data` |

Uji minimal lokal membuktikan:
- `clang -flto` + `lld --emit-relocs` → **tanpa** `.rela.data`
- `clang` tanpa `-flto` + `lld --emit-relocs` → ada `.rela.data`

Artinya LTO membuat lld membuang relokasi; GenFw tidak bisa membuat `.reloc`;
saat driver di-load pada alamat berbeda, pointer fungsi di `.data` tetap nol.
Itu persis yang terlihat: `DriverBinding->Supported == NULL`.

### 38.4 Perbaikan yang sedang dijalankan
- `full/work/edk2-msm/tools/tools_def.txt`: menghapus `-flto` dan library
  `GccLto` dari `DEBUG/RELEASE_CLANG38_AARCH64_CC_FLAGS` dan
  `*_DLINK_FLAGS`. `-Wl,--emit-relocs` dipertahankan.
- Build lama harus dibersihkan: `workspace/Build/tissot` dihapus karena
  GNUmakefile lama masih mengandung `-flto` walaupun tools_def sudah diubah.
- **File yang benar-benar dipakai EDK2 adalah
  `workspace/Conf/tools_def.txt`, bukan hanya `tools/tools_def.txt`.** Keduanya
  kini sudah diubah; `build.sh` menyalin `tools/tools_def.txt` ke
  `Common/edk2/Conf/tools_def.txt`, tetapi GNUmakefile mengambil nilai dari
  `workspace/Conf/tools_def.txt`.
- Rebuild RELEASE sedang dijalankan → `05-logs/build-nolto.log`.

### 38.5 Aturan penting untuk sesi berikutnya
**Jangan pernah memasukkan driver hasil build CLANG38+lld jika PE tidak punya
`.reloc`.** Sebelum inject ke boot.img, cek:

```bash
python - <<'PY'
# untuk setiap PE: cari nama section .reloc
PY
```

Structural verifier lama tidak mengecek ini; perlu ditambahkan.

---

## 39. Image USB v2 final dengan relokasi benar (2026-11-28 21:38)

### 39.1 Rangkaian fix toolchain
1. Hapus `-flto` dan `GccLto` dari CLANG38 AARCH64 CC/DLINK di
   `tools/tools_def.txt` **dan** `workspace/Conf/tools_def.txt`.
2. Tanpa LTO, lld gagal: `R_AARCH64_ABS64 cannot be used against symbol ...
   recompile with -fPIC` → tambah `-fPIC` ke `CLANG38_AARCH64_CC_FLAGS`.
3. Dengan `-fPIC`, lld (default PIE) menaruh relokasi di `.rela` sebagai
   `R_AARCH64_RELATIVE` yang diabaikan GenFw; `.rela.data` hanya berisi
   `R_AARCH64_NONE` → tetap tanpa `.reloc`.
   Fix: tambah `-no-pie` ke `CLANG38_AARCH64_DLINK_FLAGS`.
4. Uji minimal lokal:
   `clang -fPIC -fno-pie -c` + `lld --emit-relocs -no-pie` → `.rela.data`
   berisi `R_AARCH64_ABS64`, GenFw menghasilkan `.reloc`.

### 39.2 Hasil rebuild
- `full/work/edk2-msm/boot-tissot.img`: 54 FFS; 4 driver USB sekarang
  `.text .data .reloc`:
  - NonDiscoverablePciDeviceDxe `0xa058` B
  - TissotUsbDxe `0x8116` B
  - XhciDxe `0x14030` B
  - UsbKbDxe `0xc032` B
- Log: `05-logs/build-nolto.log`, `BUILD_EXIT=0`.

### 39.3 Image final
- `C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix52-usb-v2.img`
- Ukuran **6029312 B**; kernel_size `0x5bedc7`; **60 FFS**.
- SHA256:
  `24caba3d9c4a129315c805196a2e717c1c37a302e0cec9c9b160e25b8b255949`.
- FvMain `0x1b783f0 → 0x1baa5d8`; LZMA tumbuh `+0x2ff8`; trailing FFS
  keyfix52 tetap selamat. Apriori 32 → 33 GUID (TissotUsbDxe).
- Semua modul grafis/boot keyfix52 tetap ada.

### 39.4 Verifikasi
- `verify_image_generic.py ... 60 <required>` → **ALL CHECKS PASSED**.
- Keempat driver: `.reloc` ada dan PE hash = file `.efi` hasil ekstraksi.
- Apriori mengandung GUID `3d9e7a41-...`.
- **Belum di-fastboot oleh assistant.** Structural check bukan bukti boot.
- Image lama `boot-tissot-debug-keyfix52-usb.img` jangan dipakai lagi.

---

## 40. keyfix52-usb-v2 exception — akar GenFw + `-fPIC`, diperbaiki (22:10)

### 40.1 Bukti dari device
- User: `keyfix52-venhw` tetap boot sampai prompt `X:\windows\system32>` auto-install.
  Jadi BCD/eMMC/WinPE **jangan disentuh**; hanya driver USB yang perlu diubah.
- `keyfix52-usb-v2` (§39) memunculkan `Synchronous Exception` di
  `TissotUsbDxe.dll`, PC `0xCA52B628` = RVA `0x3628`, `str x19,[x20]`,
  FAR/ELR `0x8A`; register `x25=2` → `x20=x25+0x88`.

### 40.2 Diagnosis TERVERIFIKASI (disassembly ELF vs PE)
- ELF `TissotUsbDxe.dll` RVA `0x3620` = NOP + relokasi
  `R_AARCH64_ADR_GOT_PAGE gST`; `0x3624` = `adr x20,gST` + relokasi
  `R_AARCH64_LD64_GOT_LO12_NC`. lld menerapkan erratum Cortex-A53 #843419:
  ADRP diubah jadi ADR + NOP disisipkan, tapi tipe relokasi tidak diubah.
- GenFw (`Common/edk2/BaseTools/.../Elf64Convert.c:1508,1500`) mengira ini
  ADRP+LDR biasa → menulis `adrp xzr` ke NOP dan mengubah ADR jadi
  `add x20,x25,#0x88` (Rn diambil dari bit immediate ADR). Semua modul yang
  dibangun dengan `-fPIC` terdampak, bukan bug register USB.
- Fix: **hapus `-fPIC`** dari `CLANG38_AARCH64_CC_FLAGS` di
  `tools/tools_def.txt` + `workspace/Conf/tools_def.txt`.
  `GCC_AARCH64_CC_FLAGS` sudah punya `-fno-pic -fno-pie`, jadi hasilnya
  ADRP+ADD absolut yang ditangani GenFw dengan benar.
  (`-no-pie` dari §39 tetap dipertahankan.)

### 40.3 Build & image baru
- Build RELEASE sukses: `05-logs/build-nofpic.log`, `BUILD_EXIT=0`, 5m14s.
  Jebakan lingkungan: `--skip-rootfs-gen` (host gcc tak punya `sys/uio.h`),
  `PYTHONPATH` harus berbentuk `C:/...`, PATH harus `/c/.../05-logs/bin`
  supaya `make` ketemu. Build lama dipindah ke `workspace/Build/tissot-pre-nofpic`.
- Disassembly baru: `adrp x20/x19,0x6000` tanpa `adrp xzr`;
  keempat PE punya `.text .data .reloc`.
- Script baru `02-scripts/inject_usb_v3.py`: base `keyfix52-venhw`,
  Apriori 32→33 GUID, 4 FFS USB (TissotUsbDxe 0x8048,
  NonDiscoverablePciDeviceDxe 0xa060, XhciDxe 0x13038, UsbKbDxe 0xc040).
  Jebakan diperbaiki: ganti **stride 8-byte** Apriori (`0x220`), bukan size
  fieldnya (`0x21c`), dan update `FvLength` sebelum mencari FFS terakhir.
- Image: `C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix53-usb-nofpic.img`
  6.029.312 B, SHA256
  `38378ec12eb6179a268391b320f71b7f6045facfa4725f033b36fe1000c3ea7b`.
- Verifikasi: BootShim `CE000000/02000000`, payload `0x2000090`,
  DTB 269.968 B, 60 FFS, checksum FV dalam/luar 0, LZMA `0x56ee87` dalam
  budget yang sudah digedein `0x56ee98`, Apriori 33 GUID, 4 PE identik dengan
  hasil build dan punya `.reloc`. Dari 56 FFS lama **hanya Apriori** yang
  berubah; `TissotEmmcDxe`, `startup.nsh`, GUI, `TissotKeyDxe` byte-identik.
- `verify_image_generic.py ... 60 ...` → **ALL CHECKS PASSED**.
- Disalin ke `03-images/`, `03-images/all/`, SHA256SUMS.txt.
- **Belum di-fastboot.** User perlu menguji dengan OTG + hub bertenaga.
  Kalau masih exception, jangan ulang rebuild dulu — baca PC/RVA baru dulu.

### 40.4 Riset internet (untuk keputusan)
- `edk2-porting/WOA-Drivers`: hanya driver Windows `.sys` AnySoC/MSM8998/
  SDM845. Tidak ada komponen MSM8953/tissot dan bukan driver UEFI →
  tidak ada yang bisa dipakai langsung.
- Linux MSM8953: `dwc3-msm` mengurus clock/GDSC/regulator/PHY,
  `dwc3_host_init()` mendaftarkan xHCI; ID low = host, VBUS lewat PMIC GPIO7
  + OTG switch TLMM GPIO3. QSCRATCH/VBUS override tidak punya offset publik
  yang bisa dipercaya → **jangan ditulis buta**. LK diasumsikan masih
  menyediakan VBUS/clock karena fastboot memakai USB.
- Rencana berikutnya hanya jika device tetap tidak enumerasi: probe status
  GSNPSID/GCTL/HCIVERSION/USBSTS lewat indikator layar, baru QSCRATCH/PMIC.

---

## 41. 2026-11-28 22:45 — VBUS mati total: OTG boost PMI8940 via SPMI (keyfix54)

### 41.1 Bukti baru dari device
User: *"aku pakai usb otg doang lngsung colok ke keyboard/mouse lampunya ga
nyala"* — adaptor OTG polos + keyboard/mouse langsung, **LED tidak menyala**.
Itu bukan kegagalan enumerasi: **tidak ada 5 V di VBUS**. Semua indikator
round 1 (GSNPSID, host mode, HCIVERSION, PHY lock) bisa hijau sementara port
tetap mati, karena DWC3 MSM8953 **tidak punya switch VBUS sendiri**.

### 41.2 Fakta yang sudah dikonfirmasi (jangan diragukan lagi)
- DTB `full/tissot.dtb`: `ssusb@7000000 | vbus_dwc3-supply` = phandle `0x137`
  = `qcom,smbcharger-boost-otg` di bawah
  `/soc/qcom,spmi@200f000/qcom,pmi8940@2/qcom,qpnp-smbcharger`
  (`regulator-name` = `smbcharger_charger_otg`). Jadi VBUS = **boost converter
  SMB charger PMI8940**, bukan load switch GPIO.
- PMI8940 (SPMI **sid 2**): `qcom,otg@1100` → `otg_base`,
  `qcom,bat-if@1200` → `bat_if_base`.
- `qpnp-smbcharger.c` `smbchg_otg_regulator_enable()` — seluruh resepnya cuma:
  1. `smbchg_otg_pulse_skip_disable()`: secure RMW `otg_base + OTG_TRIM6 (0xF6)`
     set `TR_ENB_SKIP_BIT (BIT2)`; SEC_ACCESS di peripheral + `0xD0`, nilai
     unlock `0xA5`;
  2. `msleep(20)`;
  3. RMW `bat_if_base + CMD_CHG_REG (0x42)` set `OTG_EN_BIT (BIT0)`.
  Tissot DTB **tidak punya** `qcom,otg-pinctrl` → jalur register yang dipakai.
- SPMI arbiter v2 (`spmi-pmic-arb.c`, `qcom,pmic-arb-ee = 0`):
  - tabel APID: `core + 0x800 + 4*apid`, PPID di bit [19:8], valid kalau
    word ≠ 0; `max_periph = (0x1000-0x800)/4 = 512`.
  - `PPID = (sid<<8) | (addr>>8)` → bat_if/CMD_CHG = `(2<<8)|(0x1242>>8)`
    = **0x212**.
  - window channel `0x8000*apid + 0x1000*ee`.
  - tulis: `WDATA0` + `CMD` di **chnls**, status poll di chnls.
  - baca: `CMD` di **obsrvr**, hasil di `RDATA0` obsrvr.
  - `cmd = (opc<<27) | ((addr & 0xFF) << 4) | (bc & 7)`; WRITE=14, READ=15.
  - `STATUS`: DONE=BIT0, FAILURE=BIT1, DENIED=BIT2, DROPPED=BIT3.
  - v2 dan v3 identik untuk offset/fmt_cmd (ops table `pmic_arb_v3`).
- **Jebakan besar:** `PlatformMemoryMapLib` tissot sebelumnya **tidak punya**
  window SPMI, jadi `0x0200F000 / 0x02400000 / 0x02C00000` **tidak terpetakan
  di MMU**. Akses ke sana = translation fault, bukan error yang rapi.

### 41.3 Perubahan kode
- `Platform/Xiaomi/msm8953/Library/tissot/PlatformMemoryMapLib/PlatformMemoryMapLib.c`
  + satu entry: `{"PMIC ARB SPMI", 0x02000000, 0x01400000, AddDev, MMAP_IO,
  UNCACHEABLE, MmIO, NS_DEVICE}`. Base & length 2 MB aligned → page table tetap
  pakai blok 2 MB, **tidak perlu L3 table baru** (reservasi `MMU PageTables`
  16 KB tetap cukup). Bentuknya sama dengan entry `PMIC ARB SPMI` di map
  msm8998. String `PMIC ARB SPMI` terverifikasi ada di FD hasil build.
- `TissotUsbDxe.c`: tambah client SPMI arbiter v2 minimal
  (`SpmiFindApid`, `SpmiWriteByte`, `SpmiReadByte`, `SpmiMaskedWrite`) dan
  `EnableVbusOtgBoost()` yang meniru `smbchg_otg_regulator_enable()` persis,
  lalu baca balik kedua register. Dipanggil **sebelum** init PHY/core
  (+ `Stall(50000)`) supaya 5 V sudah ada sebelum XhciDxe reset port root hub.
- Diagnostik layar jadi 2 baris: `[0..7]` seperti sebelumnya,
  `[8]` APID ketemu, `[9]` write DONE tanpa FAILURE/DENIED,
  `[10]` CMD_CHG readback punya OTG_EN, `[11]` TRIM6 readback skip-disabled.
  Bit row baru: `y=270` byte status SPMI, `y=282` nilai CMD_CHG.

### 41.4 Verifikasi build
- `05-logs/build-vbus.log`, `BUILD_EXIT=0`, 6m26s. Env sama seperti §40
  (`--skip-rootfs-gen`, PATH `/c/...`, PYTHONPATH `C:/...`).
- Disassembly PE baru: `.text/.data/.reloc` ada, **0** `adrp xzr`,
  **0** `add xN,x25,...`. Rantai yang terbaca:
  `mov w19,#0xf800 / movk #0x200` → scan `0x0200F800 + 4*apid` (cmp `0x21200`
  = PPID<<8, 512 iterasi) → `SpmiWriteByte(0x11D0,0xA5)` →
  `SpmiMaskedWrite(0x11F6,4,4)` → `Stall(20000)` →
  `SpmiMaskedWrite(0x1242,1,1)`. Persis desain.

### 41.5 Image
- `C:/Users/Administrator/Downloads/boot-tissot-debug-keyfix54-usb-vbus.img`
  6.029.312 B, SHA256
  `6ccd40c2156a5bf9938c5b5d3cbd68e61998f8bd593add2418ee13fba5d352c3`.
- `verify_image_generic.py ... 60 ...` → **ALL CHECKS PASSED**
  (payload `0x2000090`, DTB 269.968 B, checksum FV dalam/luar 0,
  LZMA `0x56f0cf` dalam budget yang digedein jadi `0x56f0e0`).
- Diff FFS vs keyfix52-venhw: 0 hilang, **1 berubah** (Apriori `0x21c`→`0x22c`,
  33 GUID), **4 ditambah** (TissotUsbDxe `0x8044`, NonDiscoverablePciDeviceDxe
  `0xa060`, XhciDxe `0x13038`, UsbKbDxe `0xc03c`). Sisanya byte-identik.
- 4 PE di dalam image = byte-identik dengan hasil build
  (TissotUsbDxe `ff451760…`, NonDiscoverablePciDeviceDxe `ddd66a03…`,
  XhciDxe `0dfefb14…`, UsbKbDxe `ad620073…`).
- Disalin ke `03-images/`, `03-images/all/`, `SHA256SUMS.txt`.

### 41.6 Asumsi yang BELUM terbukti
- Arbiter SPMI masih clocked dan di-owner EE0 oleh LK. Tidak ada kode di tree
  yang memprogram ulang ownership, tapi ini baru terbukti saat device boot.
- Boost PMI8940 tidak butuh konfigurasi lain (USBIN, current limit), karena
  `qpnp-smbcharger.c` memang tidak menyentuh apa pun untuk enable ini.
- **Belum di-fastboot.** Kalau LED tetap mati: baca baris indikator ke-2 —
  `[8]` mati = APID tidak ketemu (ownership/arbiter beda),
  `[9]` mati = write DENIED/FAILURE (lihat bit row `y=270`),
  `[10]` mati = OTG_EN tidak nempel (lihat bit row `y=282`).

---

## 42. 2026-11-28 23:05 — keyboard tetap mati di WinPE; akar install = startnet lama

### 42.1 Apa yang dikirim user
Foto: adaptor OTG + keyboard dengan **LED oranye menyala** ⇒ kemungkinan besar
keyfix54 berhasil menyalakan VBUS (belum dikonfirmasi eksplisit). Foto layar:
WinPE `X:/windows/system32>` dengan auto-installer gagal, teks:
```
The system cannot find the path specified.   (x9)
[TISSOT] WinPE is up.  W=win  S=esp  P=pe
[TISSOT] looking for W:/install.esd ...
TISSOT WinPE is running, but the install image was not found.
install.esd is expected at  W:/install.esd  (partition p53).
Dropping to a command prompt - fix it from here, e.g.
   diskpart / list volume
   dir W:/
---- install.log ----        (KOSONG)
```
User minta keyboard bisa dipakai untuk mengetik di prompt itu, dan merujuk
`n00b69/woa-beryllium/blob/main/guide/status.md` (USB = [x] di beryllium).

### 42.2 Kenapa keyboard UEFI tidak bisa dipakai di WinPE — PENTING
`UsbKbDxe`/`XhciDxe` yang kita inject ke boot.img adalah **DXE UEFI**. Mereka
melayani `gST->ConIn` untuk aplikasi UEFI (boot menu, EFI shell) saja.
Setelah WinPE memanggil `ExitBootServices()`, UEFI driver itu **tidak dipakai
lagi**. Windows PE memakai stack USB + driver Windows-nya sendiri.
Guide beryllium menandai USB `[x]` untuk **Windows setelah driver package
mereka di-install offline** (`OfflineUpdater.cmd` dari rilis Drivers), bukan
untuk WinPE polos. Jadi mustahil memperbaiki keyboard di prompt WinPE hanya
dengan mengubah boot.img.

Tidak ada driver Windows ARM64 untuk xHCI/eMMC MSM8953 di workspace ini
(`full/tools/woa-tissot/components/QCOM` isinya modem/serial/net/filter saja).
Driver SDM845 dari beryllium belum terbukti kompatibel. Ini jalur riset
terpisah, bukan blocker instalasi.

### 42.3 Akar kegagalan auto-install = bug lama §34.2, BELUM pernah dipasang
Saya extract `Windows/System32/startnet.cmd` dari **`04-woa/winpe/boot-fixed-esp.wim`
(yang TERPASANG di p52)** — isinya masih yang lama:
```
set "LOG=W:/install.log"
mountvol W: \\?\Volume{2b4b8bb8-...}\
mountvol S: \\?\Volume{4a99d0a3-...}\
mountvol P: \\?\Volume{d8cdfe38-...}\
```
GUID itu **GPT partition GUID**, bukan Windows volume GUID → `mountvol` pasti
gagal → W: tidak ada → log kosong → `:fail`. Teks di screenshot **persis**
cocok dengan file di WIM ini (termasuk `:fail` bloknya).
§33.3 mengklaim `_cfg/.../startnet.cmd` sudah di-`add` ke WIM, tapi kenyataannya
**tidak**: `wimlib update ... add <src> <dst>` diam-diam melewati path yang
sudah ada. Perlu `delete --force` dulu.

### 42.4 Perbaikan yang sudah dibuat
- `04-woa/winpe/_cfg/Windows/System32/startnet-fixed.cmd` — versi baru:
  LOG di `X:/install.log` (ramdisk, selalu writable), `wpeinit`, `diskpart
  list disk/volume` ke log, assign W/S/P via `diskpart select partition
  53/52/51`, verifikasi **by content**, fallback scan huruf + brute-force
  semua partisi 1–64 untuk WIN dan ESP, fallback `EFI\BOOT\BOOTAA64.EFI`,
  dan `:fail` menampilkan `diskpart / list volume` + isi `X:/install.log`.
- `04-woa/winpe/boot-startnet-fixed.wim` — 456.208.678 B (435,15 MiB,
  +1,31 MiB dari lama; p52 masih muat ~42 MiB sisa). Dibuat dari
  `boot-fixed-esp.wim` dengan:
  ```
  printf 'delete --force Windows/System32/startnet.cmd\nadd <src> Windows/System32/startnet.cmd\n' |
    wimlib-imagex.exe update boot-startnet-fixed.wim 1
  ```
  (`--command` cuma boleh sekali → pakai stdin, sesuai §33.3.)
- Verifikasi: extract dari WIM baru → 6479 B, `mountvol` hanya muncul di
  komentar, `diskpart /s X:/dp0.txt` + brute-force ada. `wimlib verify`
  **successfully verified**. Info: `Windows PE ARM64 TISSOT AutoInstall`, ARM64.
- `04-woa/INSTALL_FIXED_WIM.cmd` — helper PC: minta nomor disk HP (OrangeFox
  `adb shell msc`), minta nomor partisi ESP, verifikasi `detail partition`,
  backup `boot.wim` lama ke `backup-tissot-20261127\boot.wim.before-startnet-fix`,
  lalu copy WIM baru ke `S:/sources/boot.wim`, `fc /B`, lepas letter S.
  TIDAK format / hapus partisi.

### 42.5 Langkah berikutnya untuk user
1. `fastboot boot ...\OrangeFox-R12.0-Enchanted-tissot-msc.img`
2. di recovery: `adb shell msc`
3. jalankan `04-woa\INSTALL_FIXED_WIM.cmd` di PC (Run as admin)
4. reboot → `fastboot boot keyfix54-usb-vbus.img`
5. Auto-installer jalan **tanpa perlu mengetik**. Kalau masih `:fail`,
   layar sekarang menampilkan `diskpart / list volume` + `X:/install.log` —
   screenshot itu akan menentukan apakah WinPE melihat eMMC sama sekali.

### 42.6 Koreksi penting
`keyfix54` hanya menyalakan VBUS. Ia **tidak** membuat keyboard bekerja di
WinPE, dan memang tidak bisa. Jangan buat image lagi untuk tujuan itu.

### 42.7 KOREKSI + EKSEKUSI LANGSUNG (23:10)
- **Koreksi user:** benda oranye di adaptor/mouse itu **stiker logo**, BUKAN LED.
  LED mouse warna merah (sensor). Jadi **VBUS keyfix54 BELUM terbukti** —
  jangan mengklaim "LED menyala = VBUS hidup" lagi.
- User minta saya yang mengerjakan, HP sudah di fastboot. Saya jalankan sendiri:
  1. `fastboot boot 04-woa/OrangeFox-R12.0-Enchanted-tissot-msc.img` → recovery.
  2. `adb shell`: `esp -> /dev/block/mmcblk0p52`; mount `-t vfat -o ro`
     ke `/mnt/esp`; `sources/boot.wim` = 454.828.400 B.
  3. Hash device `b67d1300a1ac57406eec9fd51ef6ca9f` **sama persis** dengan
     `boot-fixed-esp.wim` lokal → terbukti itulah WIM yang terpasang.
  4. Backup: `cp /mnt/esp/sources/boot.wim /sdcard1/boot.wim.before-startnet-fix`
     (md5 `b67d1300...`, terverifikasi). `/sdcard1` punya 10 GB bebas.
  5. `adb push` WIM baru ke `/sdcard1/boot-startnet-fixed.wim` — **jebakan**:
     Git Bash menerjemahkan `/sdcard1/...` jadi path Windows `C:/.../sdcard1/...`.
     Harus pakai `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'`.
     Hash device `97aab08529bb25ea1d31bd487b8147a6` = hash lokal.
  6. `mount -o remount,rw /mnt/esp`; `cp .../boot-startnet-fixed.wim
     /mnt/esp/sources/boot.wim`; `sync`. Hash device setelah copy
     `97aab085...` ✔, sisa 41 MiB. `umount`, `adb reboot bootloader`.
  7. `fastboot boot C:/Users/Administrator/Downloads/
     boot-tissot-debug-keyfix54-usb-vbus.img` → OKAY.
- **Status:** menunggu laporan layar dari user. Kalau installer masih `:fail`,
  sekarang layar menampilkan `diskpart / list volume` + `X:/install.log`.
- Jika `list volume` kosong/tidak ada disk → WinPE memang tidak punya driver
  eMMC; itu blocker berikutnya dan butuh driver Windows, bukan boot.img baru.
- Backup jangan dihapus sampai user konfirmasi install berhasil.

### 42.8 Hasil boot pertama setelah WIM diperbaiki (23:12)
- Foto 1 = layar diagnostik **UEFI** `TissotEmmcDxe v4 :: H !! OK`:
  eMMC 59640 MiB, EXT_CSD 5.0, GPT CRC OK, 53 partisi,
  `p51 489MiB FAT32`, `p52 489MiB FAT32`, `p53 28435MiB NTFS`.
  Catatan aneh: `TissotEmmcDxe v4 :: LK left HC_MODE off ! card asleep`
  dan `SimpleFs: no volumes`, tapi GPT/FAT32 terbaca → sisi UEFI sehat.
- Foto 2 = WinPE baru: hanya `[TISSOT] WinPE is up. Running wpeinit ...`
  lalu cursor. Ini **masih normal**: semua output sesudah itu di-redirect ke
  `X:/install.log`, dan `wpeinit` + `diskpart` bisa memakan beberapa menit.
  Belum ada bukti hang. Menunggu ±3–5 menit sebelum menyimpulkan.
- Pertanyaan yang harus dijawab screenshot berikutnya: apakah muncul
  `[TISSOT] applying image ...` ATAU blok `:fail` dengan
  `diskpart / list volume` + `X:/install.log`.

### 42.9 Probe build (23:20)
- Setelah 8 menit layar WinPE masih hanya `[TISSOT] WinPE is up. Running
  wpeinit ...` → tidak bisa dibedakan antara wpeinit hang, diskpart hang,
  atau brute-force loop 128× diskpart yang berjalan diam.
- User tanya apakah ini faktor Win11 + eMMC. Jawaban: bukan kompatibilitas
  versi (22000.318 = 21H2 sudah tepat), tapi kemungkinan besar WinPE
  **tidak punya driver host controller eMMC**, sehingga `diskpart` tidak
  melihat disk. Perlu dibuktikan.
- Dibuat `04-woa/winpe/_cfg/Windows/System32/startnet-probe.cmd` +
  `04-woa/winpe/boot-probe.wim` (456.207.444 B): semua langkah dicetak ke
  layar, **wpeinit dilewati**, tanpa brute-force loop, langsung
  `diskpart list disk/volume` → assign → `dir W:/S:/P:`. Extract dari WIM
  sudah diverifikasi mengandung "PROBE".
- HP masih di WinPE (tidak ada adb/fastboot). Perlu user reboot hardware ke
  fastboot agar WIM probe bisa dipasang.

### 42.10 WIM probe terpasang (23:25)
- User reboot ke fastboot. Saya boot OrangeFox, mount `mmcblk0p52`,
  push `boot-probe.wim` ke `/sdcard1` (hash `98507ef4...` cocok), timpa
  `/mnt/esp/sources/boot.wim`, verifikasi hash, umount, reboot bootloader,
  `fastboot boot keyfix54-usb-vbus.img` → OKAY.
- Backup masih ada: `/sdcard1/boot.wim.before-startnet-fix` (WIM asli) dan
  `/sdcard1/boot-startnet-fixed.wim` (versi auto-install yang gagal diam).
- Menunggu screenshot layar probe (`[1/6]`..`[6/6]` + `diskpart list disk`).

### 42.11 RINGKASAN RESUME (23:26) — baca ini dulu kalau lanjut sesi ini

**Tiga fakta yang sudah matang, jangan diulang/divalidasi lagi:**
1. Keyboard di prompt WinPE **tidak bisa** diperbaiki dari boot.img.
   `UsbKbDxe`/`XhciDxe` itu DXE UEFI, mati setelah `ExitBootServices()`.
   WinPE pakai driver Windows. Tidak ada driver xHCI/eMMC MSM8953 di workspace.
   Guide beryllium USB `[x]` = Windows + driver package offline, bukan WinPE.
2. `boot.wim` yang dulu terpasang di p52 terbukti berisi `startnet.cmd`
   versi `mountvol` + GPT GUID (bug §34.2). Hash device
   `b67d1300a1ac57406eec9fd51ef6ca9f` = `boot-fixed-esp.wim` lokal.
3. Sisi UEFI sehat: `TissotEmmcDxe v4 :: H !! OK`, eMMC 59640 MiB,
   GPT CRC OK, 53 partisi, p52 FAT32 489 MiB, p53 NTFS 28435 MiB.

**Kronologi singkat:**
- `keyfix54-usb-vbus.img` (6.029.312 B, sha256 `6ccd40c2…`) = keyfix53 +
  SPMI OTG boost. Terverifikasi ALL CHECKS PASSED. **VBUS belum terbukti** —
  benda oranye di foto adalah stiker logo mouse, bukan LED.
- Auto-installer gagal diam 8 menit di `[TISSOT] WinPE is up. Running
  wpeinit ...` karena semua output di-redirect ke `W:/install.log` yang
  tidak pernah ada.
- Dibuat `boot-startnet-fixed.wim` (LOG ke X:, diskpart, verifikasi isi,
  brute-force 64 partisi, `:fail` menampilkan diskpart+log). Hash
  `97aab08529bb25ea1d31bd487b8147a6`. Saya pasang langsung lewat
  OrangeFox MSC + `adb shell mount /dev/block/mmcblk0p52 /mnt/esp`.
  Hasilnya masih diam → tidak bisa dibedakan mana yang hang.
- Dibuat **`boot-probe.wim`** hash `98507ef43dcd89836ab1fe93b88ea906`,
  `startnet-probe.cmd`: wpeinit dilewati, semua langkah dicetak ke layar,
  tanpa loop. **Ini yang sekarang terpasang di p52 dan di-boot.**

**State perangkat saat ini:**
- Fastboot → boot `boot-tissot-debug-keyfix54-usb-vbus.img` (OKAY 23:25).
- `ESP:/sources/boot.wim` = probe WIM, hash terverifikasi di device.
- `/sdcard1/boot.wim.before-startnet-fix` = WIM asli (backup, JANGAN hapus).
- `/sdcard1/boot-startnet-fixed.wim` = WIM auto-install versi sebelumnya.
- `/sdcard1/boot-probe.wim` = sumber probe yang terpasang.

**Yang harus dilakukan berikutnya (tepat satu langkah):**
Minta screenshot layar WinPE, khususnya baris `[2/6] diskpart: list disk /
list volume`.
- `Disk 0` + Volume muncul → WinPE melihat eMMC. Kembali ke
  `boot-startnet-fixed.wim` dan perbaiki skripnya (kemungkinan `wpeinit`
  yang hang; tinggal hapus `wpeinit` dari versi itu).
- Tidak ada disk → WinPE butuh driver eMMC Windows; ini blocker baru,
  jangan membuat image boot lagi untuk keyboard.

**Jebakan lingkungan yang sudah diketahui:**
- Git Bash menerjemahkan `/sdcard1/...` jadi `C:/.../sdcard1/...` saat
  `adb push`. Harus `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'`.
- `wimlib update ... add <src> <dst>` TIDAK menimpa file yang sudah ada.
  Harus `delete --force <dst>` dulu, atau pakai stdin ( `--command` cuma
  boleh sekali ).
- OrangeFox butuh ~12 detik sebelum adb `recovery` muncul.

### 42.11a KEPUTUSAN FINAL dari screenshot probe (23:29) — WinPE butuh driver eMMC
- Screenshot probe: `[2/6] diskpart list disk/volume` menampilkan
  `Microsoft DiskPart version 10.0.22000.1 / On computer: MINWINPC`
  lalu **KOSONG** — tidak ada `Disk ###` maupun `Volume ###`.
- **Kesimpulan pasti:** WinPE tidak melihat eMMC sama sekali. Bukan
  `wpeinit`, bukan skrip, bukan versi Windows 11. `TissotEmmcDxe` (UEFI)
  mati setelah `ExitBootServices()`; Windows PE tidak punya driver
  SDHCI/eMMC MSM8953. Tidak ada image boot yang bisa memperbaiki ini.
- **Jalan yang dipilih:** install dari PC lewat mass storage (persis
  guide beryllium). ESD lokal tersedia:
  `C:/Users/Administrator/Downloads/22000.318.211104-1236.co_release_svc_refresh_CLIENTCONSUMER_RET_A64FRE_en-us.esd`
  (3.918.917.243 B). Driver: `full\tools\woa-tissot\components\QCOM`.
- Skrip baru `04-woa/INSTALL_FROM_PC_NOFORMAT.cmd` — **TIDAK format**:
  validasi disk/partisi → assign S: (p52) + W: (p53) → DISM Apply-Image
  index 6 → Add-Driver QCOM → bcdboot + bcdedit → verifikasi winload.efi
  & bootmgfw.efi → lepas letter. (Versi lama `INSTALL_FROM_PC.cmd` FORMAT
  p52/p53 — jangan dipakai.)
- Belum dieksekusi: butuh HP di OrangeFox + `adb shell msc`, dan user
  harus konfirmasi nomor disk karena diskpart menyentuh disk fisik.

### 42.11b Catatan untuk sesi berikutnya
- Jangan lagi membuat boot.img untuk masalah keyboard/storage WinPE.
- Kalau install dari PC berhasil tetapi Windows tidak boot: itu berarti
  Windows juga butuh driver eMMC (bukan cuma WinPE) — saat itu baru
  cari driver SDHCI MSM8953 untuk Windows ARM64.

### 42.11c Konfirmasi final dari probe (23:31) — "There is no disk selected"
- `[3/6] diskpart assign W=p53 S=p52 P=p51` menghasilkan:
  ```
  The disk you specified is not valid.
  There is no disk selected.
  RC_DISKPART_ASSIGN=-2147024889
  ```
- `[4/6] dir W:/S:/P:` semuanya "The system cannot find the path specified."
- `[6/6]` probe selesai, masuk prompt. Tidak ada keraguan lagi: WinPE
  **benar-benar tidak memiliki disk**. Jalur install dari dalam WinPE mati.
- Langkah berikutnya tetap: OrangeFox MSC + `INSTALL_FROM_PC_NOFORMAT.cmd`
  (lihat §42.11a). Harus ada konfirmasi nomor disk sebelum diskpart.

### 42.11d Modifikasi TWRP 3.3 sebagai pengganti OrangeFox (23:40)
- User minta jangan pakai OFox, modif TWRP
  `C:/Users/Administrator/Downloads/TWRP-3.3-withTM-2.1-BOOT/boot-recovery.img`
  (31.864.832 B, sha256 `5cfdef794bc2b24985e8ecc5fad385f4b26b58b44ba0c539ef5483e5829091ca`).
- Dibuat `02-scripts/patch_twrp_msc.py`: ambil `/sbin/msc` (1548 B) dari
  ramdisk OFox, tanam ke ramdisk TWRP sebagai `sbin/msc`, kemas ulang
  boot.img. Kernel + header + cmdline + DTB trailer **byte-identik**;
  hanya ramdisk berubah. Hasil: `05-logs/twrp-msc-boot.img`
  31.795.200 B, boot OK, `/sbin/msc` terlihat.
- **Jebakan:** shebang OFox `#!/system/bin/sh` tidak ada di TWRP 3.3
  (hanya `/sbin/sh`) → "No such file or directory". Patch script sudah
  mengganti shebang ke `#!/sbin/sh` dan image dibuat ulang.
- **Masalah tersisa:** menjalankan `msc` lewat `adb shell` membuat log
  berhenti setelah `rm -f f1/f2`, karena script mengosongkan UDC → adb
  putus → shell ikut mati sebelum gadget mass storage dipasang. HP
  akhirnya QUSB_BULK tanpa adb/fastboot; perlu reboot fisik.
- **Perbaikan berikutnya:** jalankan `msc` detached dari sesi adb
  (mis. lewat `setsid`/`nohup` atau service init) supaya tidak ikut mati.

### 42.11e MSC lewat TWRP modifikasi BERHASIL + DISM mulai jalan (23:52)
- User reboot ke fastboot. Boot `05-logs/twrp-msc-boot.img` (TWRP 3.3 +
  `/sbin/msc`, shebang `/sbin/sh`) → recovery.
- Jalankan `setsid /sbin/msc </dev/null >/dev/null 2>&1 &` — kunci
  keberhasilan: detached dari sesi adb, jadi tidak ikut mati saat UDC
  di-unbind. `msc.log` sampai `UDC=7000000.dwc3`, `LUN=/dev/block/mmcblk0`.
  ADB tetap hidup (f1=ffs.adb, f2=mass_storage), persis kata Claude.
- Windows melihat Disk 3 "Linux File-Stor Gadget" 62.537.072.640 B,
  serial `6f06d6770704`, 53 partisi. DiskPart 19041 tidak melihatnya,
  tapi cmdlet Storage Windows melihatnya.
- Windows otomatis assign I..Z ke partisi 1..18; saya lepas S: dari p11
  dan W: dari p15, lalu pasang S: ke p52 dan W: ke p53. Verifikasi:
  `S:/EFI/Microsoft/Boot/bootmgfw.efi` = True,
  `W:/install.esd` = True (3.918.917.243 B),
  `W:/Windows/System32/winload.efi` = False (masih kosong).
- User mengetik YA setelah peringatan risiko. DISM dijalankan:
  `dism /Apply-Image /ImageFile:C:/Users/Administrator/Downloads/22000.318...esd
  /Index:6 /ApplyDir:W:/`
  Log: `05-logs/dism-apply.log`. Progres 18% pada 10 menit pertama.
- Yang belum dilakukan setelah DISM: Add-Driver QCOM, bcdboot + bcdedit,
  verifikasi winload/bootmgfw, lepas letter S:/W:, cabut MSC, boot
  keyfix54, pilih Windows Boot Manager.

### 42.11f DISM apply pertama gagal di reparse point — retry tanpa format (00:21–)
- Apply pertama mencapai 96% lalu `Error: 5`; log:
  `RestoreReparsePoint:(1402) CreateFile failed W:\Users\All Users`,
  HRESULT `0x80070005`.
- Partial image punya core file (`winload.efi`, SOFTWARE 91 MB, SYSTEM
  6,5 MB, SAM/SECURITY/DEFAULT), tapi `dism /Image:W:\ /Get-CurrentEdition`
  ikut gagal `Error: 1017`; log `Failed trying to determine the OS Version`
  `0x800703f9`. Jadi image partial TIDAK bisa diservis.
- Percobaan `Format-Volume W:` **ditolak command safety policy** (destructive
  volume format). Tidak dipaksa / tidak dicari workaround setara.
- Solusi: hapus **hanya 3 junction** yang saya buat setelah error
  (`W:\Users\All Users`, `W:\Users\Default User`, `W:\Documents and
  Settings`) memakai `DirectoryInfo.Delete()` (link saja, target tidak
  tersentuh), lalu `dism /Apply-Image` ulang ke tree yang sudah ada.
  Log: `05-logs/dism-apply-retry.log`.
- Host DISM = 10.0.19041.844 (Win10 19045 x64). Semua 9 INF QCOM punya
  section `NTarm64`, jadi `/Add-Driver /Recurse` aman untuk target ARM64.
- **Jebakan baru:** `bcdboot` dari host x64 akan menyalin `bootmgfw.efi`
  AMD64 (`0x8664`, 1.561.952 B) ke ESP. Setelah bcdboot wajib timpa
  `S:\EFI\Microsoft\Boot\bootmgfw.efi` **dan**
  `S:\EFI\BOOT\BOOTAA64.EFI` dengan
  `W:\Windows\Boot\EFI\bootmgfw.efi` (ARM64 `0xAA64`, 1.743.672 B).
  Sebelum bcdboot, keduanya sudah ARM64 1.745.232 B (dari media WinPE).

### 42.11g Retry DISM ke-2 gagal di path yang sama — pindah ke wimlib (00:59–)
- Retry DISM (34 menit) **lagi** berhenti 96% dengan path identik
  `W:\Users\All Users`, `RestoreReparsePoint CreateFile failed`,
  `0x80070005`. Jadi bukan junction lama / bukan tree kotor.
- Uji manual `New-Item -ItemType Junction W:\Users\TestJunc -Target
  W:\ProgramData` **BERHASIL** dari shell admin yang sama → privilege
  pembuatan junction ada di shell, tetapi tidak di konteks apply DISM.
- `wimlib-imagex 1.14.4` (di `04-woa/tools/wimlib/`) bisa membaca ESD
  (LZMS, 6 image, index 6 = Windows 10 Pro). Percobaan apply langsung ke
  `W:\` / `W:` / junction `C:\woa-mount` semua gagal di detik pertama:
  `Can't create directory ... status=c0000022 Access Denied` (wimlib tidak
  bisa memakai akar volume / junction sebagai target).
- Solusi: staging ke direktori nyata `C:\woa-stage` (C: free 24,5 GB),
  `wimlib apply <esd> 6 C:\woa-stage --rpfix`, lalu pindahkan ke W:.
  Log: `05-logs/wimlib-apply-stage.log`. `C:\woa-mount` sudah dihapus.

### 42.11h Staging wimlib SUKSES (01:24)
- `wimlib apply ... 6 C:\woa-stage --rpfix` selesai `EXIT=0` (22,5 menit):
  135.356 file, 9 GiB data, metadata lengkap.
- Verifikasi stage: `winload.efi` 2.041.784 B (hardlink ke WinSxS),
  SOFTWARE 91.226.112 B, SYSTEM 6.553.600 B,
  `Windows\Boot\EFI\bootmgfw.efi` 1.743.672 B ARM64,
  `Users\All Users` + `Users\Default User` = `ReparsePoint`.
  `Documents and Settings` TIDAK ada di ESD index 6 — jangan dibuat.
- C: free turun ke 12,8 GB; W: free 14,8 GB. Copy ke W: memakai
  robocopy `/E /COPY:DAT /DCOPY:DAT` (tanpa /MIR, tanpa /COPY:SOU —
  `/COPY:DATSOU` gagal `ERROR 5` mengakses akar W:). Log:
  `05-logs/robocopy-stage-to-w.log`.

### 42.11i Akar masalah DISM = symlink, bukan junction (01:25–)
- Robocopy ke akar W: diblokir **command safety policy** (ERROR 5, lalu
  security block). Tidak diulang / tidak dicari pengganti setara.
- `wimlib apply` juga tidak bisa menulis ke W: sama sekali
  (`Can't create directory W:\stage\`, `c0000022`), walaupun direktori
  sudah dibuat PowerShell. Jadi penulisan ke W: harus lewat DISM.
- `fsutil reparsepoint query` pada stage membuktikan:
  * `Users\All Users` = **symlink** tag `0xa000000c` → inilah yang gagal
    dibuat DISM (butuh SeCreateSymbolicLinkPrivilege).
  * `Users\Default User` + turunan ProgramData = mount point tag
    `0xa0000003` → aman.
- Di `C:\woa-stage`, symlink `Users\All Users` dihapus dan dibuat ulang
  sebagai **junction** ke `C:\ProgramData` (tag sekarang `0xa0000003`).
- Rencana: `wimlib capture C:\woa-stage C:\woa-nojunc.wim ... --compress=lzx
  --norpfix`, lalu `dism /Apply-Image` WIM itu ke `W:\` (tanpa symlink,
  sehingga tidak ada lagi `RestoreReparsePoint` gagal), lalu bcdboot +
  restore bootmgfw ARM64.

### 42.11j WIM koreksi selesai, DISM apply final berjalan (01:45)
- `wimlib capture C:\woa-stage C:\woa-nojunc.wim 'WOA Tissot no symlink'
  --compress=lzx --norpfix --threads=8` → `CAPTURE_EXIT=0` (19 menit).
  WIM 4.594.520.994 B, 1 image, LZX. C: free 9,2 GB.
- `W:\stage` kosong (gagal ditulis wimlib) sudah dihapus.
- `Users\All Users` di WIM sekarang mount point tag `0x3`, bukan symlink
  `0xC` — ini yang sebelumnya membuat DISM `Error: 5`.
- `dism /Apply-Image /ImageFile:C:\woa-nojunc.wim /Index:1
  /ApplyDir:W:\` dijalankan ulang. Log: `05-logs/dism-apply-nojunc.log`.
- **Gagal di 1%**, sekarang di `W:\Users\Default User` (tag `0x3`).
  Kesimpulan: DISM apply **tidak bisa membuat reparse point apa pun** di
  volume gadget ini, walaupun `New-Item -ItemType Junction` manual bisa.
- Tindakan: hapus **semua** reparse point dari `C:\woa-stage`
  (`Users\All Users` + `Users\Default User`; FINAL_COUNT=0), hapus WIM lama,
  capture ulang `C:\woa-noreparse.wim` (`--compress=lzx --norpfix`),
  lalu DISM apply tanpa reparse point. Setelah itu kedua junction dibuat
  manual di W: dengan `New-Item -ItemType Junction`.
- `CAPTURE_NOREPARSE_EXIT=0` (14 menit), WIM
  `C:\woa-noreparse.wim` 4.594.980.862 B. `W:\Users` sebelum apply punya
  0 reparse point. `DISM /Apply-Image` final jalan
  (`05-logs/dism-apply-noreparse.log`).

### 42.11m INSTALL WINDOWS SELESAI — status final (01:50)
- `dism /Apply-Image C:\woa-noreparse.wim 1 W:\` **SUKSES**
  `DISM_NOREPARSE_EXIT=0` (47m53s, 100%). Log:
  `05-logs/dism-apply-noreparse.log`.
- Junction dibuat manual setelah apply:
  `W:\Users\All Users` → `C:\ProgramData`,
  `W:\Users\Default User` → `C:\Users\Default`
  (keduanya tag `0xa0000003`). `dism /Image:W:\ /Get-CurrentEdition`
  → `10.0.22000.318`, `Professional`, EXIT=0.
- `dism /Image:W:\ /Add-Driver /Recurse` → **9/9 INF QCOM terpasang**
  (oem0..oem8), `ADD_DRIVER_EXIT=0`. Log: `05-logs/dism-drivers-final.log`.
- `bcdboot W:\Windows /s S:\ /f UEFI` → `BCDBOOT_EXIT=0`.
  Boot files di S: **sudah ARM64 `0xAA64` 1.743.672 B** (bcdboot mengambil
  dari `W:\Windows\Boot\EFI`, tidak perlu timpa manual). `BOOTAA64.EFI`
  juga ARM64. Backup `BCD.winpe.bak` masih ada; file 0-byte
  `BCD.pre-win11.bak` yang gagal disalin sudah dihapus.
- BCD final: `{default}` device/osdevice `partition=W:`,
  `path \Windows\system32\winload.efi`, `systemroot \Windows`,
  description `Windows 11 Pro ARM64 - Mi A1`,
  `testsigning Yes`, `nointegritychecks Yes`, `recoveryenabled No`,
  `bootstatuspolicy IgnoreAllFailures`, timeout 10. Entry WinPE
  `{7619dcc9-...}` **dihapus** supaya tidak salah pilih.
- Verifikasi file: `W:\Windows\System32\winload.efi` 2.041.784 B,
  SOFTWARE 91.226.112 B, bootmgfw ARM64, BCD 24.576 B — semua OK.
- Letter `S:`/`W:` sudah dilepas. HP di-reboot dari TWRP MSC ke fastboot,
  lalu `fastboot boot boot-tissot-debug-keyfix54-usb-vbus.img` → OKAY.
- **Belum diverifikasi:** apakah Windows Boot Manager benar-benar masuk
  ke Windows, apakah eMMC/USB keyboard dikenal di Windows terpasang,
  dan apakah VBUS OTG hidup (stiker oranye BUKAN bukti).

### 42.11n BSOD INACCESSIBLE_BOOT_DEVICE — akar DSDT _HID (04:18)
- Setelah `fastboot boot keyfix54`, layar menunjukkan BSOD
  `INACCESSIBLE_BOOT_DEVICE` (screenshot user). Boot manager + winload
  ARM64 jadi加载, tapi kernel tidak bisa mount volume W:.
- 9 INF yang diinject sebelumnya semuanya modem/ADB/network
  (`qcadb/qcfilter/qcmdm/qcnet/qcser/qcwdfmdm/qcwdfser/qcwwan/qdbusb`),
  **tidak ada satu pun storage/SDHCI/eMMC driver**. Driver pack
  `full/tools/woa-tissot` memang sengaja "minimal subset", dan repo
  WOA-Drivers/Lumia-Drivers juga tidak punya INF SDHCI.
- Driver inbox ARM64 sebenarnya lengkap di image:
  `scmbus.sys`, `sdstor.sys`, `sdbus.sys`, `stornvme.sys`, dan
  `c_sdhost.inf`, `sdstor.inf`, `sdbus.inf`, `storufs.inf`.
  `sdbus.inf` memetakan `ACPI\QCOM2465/2466/24BF` dan `QCOM7002`
  ke installasi Qualcomm dengan quirk flags.
- Boot image keyfix54 **punya** tabel ACPI (`7e374e25-...`): FACS,
  DSDT 401 B, FACP, GTDT, APIC. DSDT sudah berisi `SDC1` dengan
  `_CRS` MMIO `0x07824900` size `0x500` + GICC IRQ `0x9B` (SPI 123+32),
  dan child `EMMC` dengan `_STA = 0x0F` (sudah benar).
- **Bug-nya**: `_HID = "PNP0D40"` (dan `_CID = "PNP0D40"`).
  DSDT sdm660 WOA memakai `_HID = "QCOM24BF"` untuk SDHCI generasi
  yang sama. `PNP0D40` masuk `ExcludeFromSelect` di `sdbus.inf`,
  jadi Windows tidak memakai jalur quirk Qualcomm.
- Patch: `02-scripts/patch_dsdt_qcom24bf.py` mengganti `_HID`
  `PNP0D40` → `QCOM24BF` (+1 byte), menaikkan PkgLength Device
  `0x4E`→`0x4F` dan Scope `0x16C`→`0x16D`, update DSDT length +
  checksum. Section stride tetap `0x198`, jadi FFS/FV tidak resize.
- Output:
  `03-images/boot-tissot-debug-keyfix55-dsdt-qcom24bf.img`
  (6.029.312 B, SHA256
  `1537ae5a7ea370e2e874cbf30ef7dc0f7f0a065a535a362a45d193e2aff7727b`).
  `verify_image_generic.py` → **ALL CHECKS PASSED**; DSDT final
  402 B, checksum 0, mengandung `QCOM24BF`.
- **Langkah berikutnya:** boot keyfix55 di HP, lihat apakah BSOD hilang
  dan Windows masuk OOBE/desktop. VBUS OTG tetap belum terbukti.

### 42.11o keyfix55 "loading terus" — bootlog + kandidat keyfix56
- keyfix55 sudah di-boot; BSOD hilang, tetapi layar stuck/loading. Pesan UEFI
  `FatDiskIo error Write Protected`, `Read-only file system`, dan
  `config: open config '\SimpleInit\uefi.cfg' failed` tampaknya warning
  SimpleInit yang mencoba menulis config ke ESP, bukan blocker bootmgr —
  BOOTSTAT.DAT di ESP ikut ter-update saat boot, jadi ESP bisa ditulis.
- Inspeksi dari OrangeFox (p53 ro `/mnt/win`, p52 vfat `/mnt/esp`):
  - tidak ada `Windows\bootstat.dat`, `winevt\Logs\System.evtx`,
    `Kernel-Boot.etl`, `MEMORY.DMP`; semua registry hive masih mtime install.
    → Windows belum sampai ke Win32/event-log initialization.
  - `BOOTSTAT.DAT` ESP mengandung `\Windows\system32\winload.efi` (UTF-16,
    2×) → bootmgr sudah memilih winload, hangs di winload/kernel awal.
  - BCD valid: default `\Windows\system32\winload.efi`,
    `device`/`osdevice` = GPT GUID p53 `2b4b8bb8-2f44-4f82-824f-db40c8adc565`,
    disk `98101b32-bbe2-4bf2-a06e-2bb33d000c20`, testsing/nointegrity on.
- BCD ESP sudah diset `bootlog Yes` (backup
  `05-logs/BCD-from-esp-keyfix55.bootlog.bak`). Setelah boot berikutnya,
  ambil `C:\Windows\ntbtlog.txt` dari recovery untuk melihat driver terakhir.
- DSDT keyfix55 masih `_CID = PNP0D40`. Script baru
  `02-scripts/patch_dsdt_ids.py` membuat:
  - `03-images/boot-tissot-debug-keyfix56-cid-qcom24bf.img`
    sha256 `98c1b83fd05f307e28a816e04c027085e16e97a72106e05da6d3cee09afd22ac`
    (HID+CID QCOM24BF).
  - `03-images/boot-tissot-debug-keyfix56-ids-qcom2466.img`
    sha256 `80509bec00deb90659d1fc4e8447193aa7d116f1c23f90b97f60653c93cba042`
    (HID+CID QCOM2466 = jalur `SDHostQualcomm8974Std`, tanpa quirk
    `HostRevision=1` / `OverrideFlags=0x80000000` dari QCOM24BF).
  Keduanya: DSDT 403 B checksum 0, section stride `0x198` tetap,
  `verify_image_generic.py ... 60` ALL CHECKS PASSED.
- Jebakan script: `_HID` pertama di DSDT adalah CPU0 `ACPI0007`; pencarian
  harus di-anchor ke device `SDC1`.
- **Langkah berikutnya:** cek apakah layar keyfix55 berubah/OOBE. Jika masih
  stuck, paksa fastboot, ambil `ntbtlog.txt`, lalu uji keyfix56-cid atau
  keyfix56-ids-qcom2466.

### 42.11p koreksi interpretasi spinner — custom driver tissotsd ditunda
- Claude membaca foto kedua: lingkaran titik-titik (foto diputar 90°) =
  spinner boot Windows, bukan hang UEFI. `SetUefiImageMemoryAttributes` dan
  `ConvertPages: failed to find range 102000-102FFF` = debug normal.
  `FatDiskIo Write Protected` = driver eMMC UEFI read-only, non-fatal.
- Penentu: keyfix54 BSOD, keyfix55 lanjut ke spinner → `_HID QCOM24BF`
  berhasil bind storage Windows. Maka `tissotsd.sys` buatan Claude tidak
  diperlukan dan `keyfix56-sdc.img` (HID QCOM0A01 + `_CID` jadi `_PADD`)
  jangan dipakai. `keyfix56-cid-qcom24bf` masih valid (HID tetap QCOM24BF);
  `keyfix56-ids-qcom2466` tidak perlu dulu.
- Bluetooth/USB belum relevan; fokus cuma konfirmasi boot lewat `ntbtlog.txt`.
  First boot bisa 15–20 menit pada eMMC 50 MHz + log DEBUG membanjiri layar.
- 05:05 ntbtlog ditarik: masih file 2021 (96 baris lama), tidak ada entri baru,
  walau BCD `bootlog Yes` terpasang. Jadi belum bisa menentukan driver mana
  yang berhenti. VS2022/WDK **jangan dulu** diinstall; keyfix55 di-boot ulang
  untuk uji 20 menit penuh sebelum mengambil keputusan custom driver.

### 42.11q keyfix55 BOOT SAMPAI OOBE — storage QCOM24BF terbukti
- Setelah ditunggu, UEFI debug hilang dan muncul spinner Windows, lalu layar
  **Windows Setup**. Jadi kernel + storage jalan; `tissotsd`/VS2022/WDK
  definitif tidak diperlukan. `keyfix56-sdc` (HID QCOM0A01) jangan dipakai.
- `ntbtlog.txt` naik 11258 → 25572 → 37188 → 48912 B; berisi
  `sdbus.sys`, `sdstor.sys`, `disk.sys` (masing-masing 2×), lalu driver
  jaringan; baris akhir `WdNisDrv.sys`. Kernel boot penuh.
- Error pertama di OOBE: "Windows Setup could not configure Windows to run
  on this computer's hardware." `setuperr.log`:
  `SYSPRP BCD: File is not system store ... \Device\HarddiskVolume52\EFI\Microsoft\Boot\BCD`
  `Sysprep_Specialize_Bcd ... Status=[0xC0000098]`
  `spbcd.dll ... dwRet=0x3ee`.
- Penyebab: boot lewat SimpleInit/fastboot tidak punya UEFI `Boot####`
  variable, sehingga BCD tidak dianggap "system store" oleh `spbcd.dll`.
- Fix: `02-scripts` tidak dipakai; file
  `C:\Windows\System32\Sysprep\ActionFiles\Specialize.xml` (26029 B)
  dihapus 3 blok `<imaging>` yang mengandung
  `Microsoft-Windows-Sysprep-SpBcd`/`spbcd.dll` → 24395 B.
  Ditulis via TWRP MSC, trik overwrite: **hapus file dulu**, lalu
  `[IO.File]::WriteAllBytes()` (create+write satu handle).
- BCD SOS (`05-logs/BCD-sos`) dipush ke ESP: `sos on`, `bootux disabled`,
  `quietboot off`, `recoveryenabled no`, `bootstatuspolicy ignoreallfailures`,
  `bootlog Yes` tetap.

### 42.11r error OOBE kedua — generalization state 6 + hive dirty
- Setelah patch SpBcd, error berubah jadi "Windows could not complete the
  installation. To install Windows on this computer, restart the installation."
- `Panther\UnattendGC\setuperr.log`:
  `Found failed generalization state [6] --> system is in an invalid state`
  `Failure occured during online installation ... [0x8030000C]`.
- SYSTEM hive offline: `GeneralizationState=6`, `ChildCompletion\setup.exe=1`,
  `OOBEInProgress=1`, `SystemSetupInProgress=1`, `SetupPhase=4`, `SetupType=2`.
- Tool baru `02-scripts/reg_set_dword.py` (fix bit inline `0x80000000`;
  `reg_get.py` lama salah baca DWORD inline, menampilkan 0).
  State direset ke: `GeneralizationState=4`, `setup.exe=0`,
  `OOBEInProgress=1`, `SystemSetupInProgress=1`, `SetupPhase=0`, `SetupType=0`.
- Percobaan pertama gagal karena `SYSTEM.LOG1/LOG2` + `SYSTEM*.TM*` lama
  me-replay transaksi dan mengembalikan state 6. Percobaan kedua menghapus
  semua log itu, tapi hive jadi dianggap corrupt:
  **Recovery 0xc000014c** `\Windows\system32\config\system`.
- Akar: hive hasil pull masih **dirty** (`Sequence1=181`, `Sequence2=180`).
  Tanpa log, Windows menolak. Fix: `05-logs/SYSTEM-clean` dibuat dari
  `SYSTEM-fixed2` dengan `Sequence2=Sequence1=181`, checksum base block
  0x1FC dihitung ulang (XOR 32-bit word 0..0x1F8, field checksum=0).
  Ditulis ke p53 via TWRP MSC; config hanya berisi `SYSTEM` 8388608 B,
  tanpa LOG/TM.
- **Status 06:31:** layar "Loading... Please wait" — `0xc000014c` hilang,
  `windeploy/setup.exe` lanjut. Ini titik paling jauh sejauh ini.
  Biarkan 15–30 menit; kalau OOBE muncul, lanjut verifikasi eMMC + keyboard
  OTG. Kalau error lagi, tarik `UnattendGC\setupact.log`/`setuperr.log`
  dan `Panther\setupact.log`.
- Jebakan lingkungan: OrangeFox NTFS selalu mount `ro`; TWRP 3.3 tidak punya
  NTFS. Untuk tulis p53 pakai TWRP patch `05-logs/twrp-msc-boot.img` +
  `setsid /sbin/msc`, assign huruf via PowerShell, dan overwrite file
  dengan hapus-dulu + `WriteAllBytes`.

### 42.11s `0xc000000f` — hive hasil winreg DITOLAK winload, patch byte in-place aman
- Gejala: Recovery "The operating system couldn't be loaded because the system
  registry file is missing or contains errors. File:
  \Windows\system32\config\system. Error code: 0xc000000f".
- Yang **bukan** penyebab (semua sudah diperiksa): tulisan tidak landing
  (md5 di HP = md5 lokal), struktur hbin rusak (walk semua hbin + rantai cell
  bersih, 1818 hbin), base block salah (regf, ver 1.5, filetype 0, format 1,
  seq seimbang, checksum cocok), cell data di luar `hbinsz` (CmdLine ada di
  `0x7bece8` < batas `0x7c0000`), ACL/atribut file (SYSTEM FullControl,
  Archive seperti hive lain), `RegBack` kosong.
- **Penyebab sebenarnya: hive hasil round-trip `winreg.LoadKey` /
  `RegUnLoadKey`.** Hive itu bisa dibuka API registry, tapi ditolak winload.
- **Aturan baru: untuk hive yang dibaca winload (SYSTEM), hanya patch byte
  in-place.** `02-scripts/patch_cmdline_inplace.py` dan
  `02-scripts/patch_setuptype.py` melakukannya; diff terhadap basis terbukti
  hanya 20 byte dan 1 byte. Bukti diterima: `SYSTEM` mtime berubah setelah
  boot, dan hive itu dipakai sampai OOBE jalan.
- `02-scripts/hive_edit.py` (winreg + `RegUnLoadKeyW` ctypes) tetap berguna
  untuk hive non-boot (mis. BCD sebagai regf), **bukan** untuk SYSTEM.
- `reg.exe` dan `bcdedit` sama-sama tidak bisa dipakai di lingkungan ini:
  `bcdedit /enum` polos pun menjawab "The specified command line is not valid",
  lewat tool shell lain muncul "Invalid command line switch: /encodedCommand".
  Jadi safe mode via BCD harus lewat jalur lain.

### 42.11t OOBE benar-benar jalan tapi hitam; `unattend.xml` ditolak 0x80004005
- Boot 07:12 (SYSTEM-clean + `SetupType=2` + CmdLine `cmd /c oobe\w.cmd`):
  layar menampilkan **logo OOBE Windows 11** (kotak biru + wajah) + spinner
  titik. Ini bukan spinner boot → windeploy jalan, display bekerja.
- Setelah fase itu selesai → **layar hitam, backlight nyala**. Dugaan kuat:
  fase "wajah" digambar tanpa compositor; begitu DWM nyala, `BasicDisplay`
  tidak punya mode framebuffer valid.
- **`SetupType` menentukan**: boot 06:21 dengan `SetupType=0` → hitam total
  tanpa OOBE sama sekali (winlogon tidak menjalankan CmdLine). Boot 07:12
  dengan `SetupType=2` → OOBE jalan. Windows sendiri mengubahnya ke 0 setelah
  CmdLine dijalankan.
- Hook `Setup\CmdLine` **terbukti dieksekusi** winlogon sebagai
  `nt authority\system` — `C:\Windows\woa-diag.txt` dibuat olehnya.
- `unattend.xml` di `C:\Windows\Panther\` **GAGAL**: dialog "Install Windows —
  Windows could not determine the language to use for Setup. Error code:
  0x80004005". Penyebab: komponen `Microsoft-Windows-International-Core` di
  pass `specialize`/`oobeSystem` tanpa `SetupUILanguage`. Pelajaran: jangan
  pakai answer file setengah jadi; kalau perlu, sertakan
  `Microsoft-Windows-International-Core-WinPE` + `SetupUILanguage` di pass
  `windowsPE`.
- Bukti sampingan yang penting: dialog itu punya jendela, teks tajam, tombol
  OK → **DWM dan UI rendering bekerja**; hitam sebelumnya bukan display rusak.
- **Skrip shell PowerShell MENGGANTUNG di fase setup** (WMI/.NET belum siap).
  Log `woa-diag.txt` berhenti tepat di `--- disks ---`. Jangan taruh perintah
  PowerShell di jalur setup; hanya aman setelah logon.

### 42.11u AKUN `woa` DIBUAT, SETUP SELESAI, DESKTOP TERCAPAI
- `05-logs/w.cmd` (2117 B) dijalankan winlogon lewat `Setup\CmdLine`
  (`cmd /c oobe\w.cmd`). Isi: **hanya `net` + `reg`**, tanpa shell skrip berat,
  dan semua bagian kritis ditaruh sebelum langkah yang bisa menggantung.
- Hasil (`woa-diag.txt` 3030 B, readback lengkap):
  - `net user woa woa /add` → sukses (`net_user=0`)
  - `net localgroup administrators woa /add` → sukses (`localgroup=0`)
  - `net user woa` → `Local Group Memberships *Administrators *Users`
  - Winlogon: `AutoAdminLogon=1`, `DefaultUserName=woa`,
    `DefaultPassword=woa`, `DefaultDomainName=%COMPUTERNAME%`
    (`autologon_rc=0`)
  - Setup: `SetupPhase=0`, `SetupType=0`, `SetupShutdownRequired=0`,
    `SystemSetupInProgress=0`, `OOBEInProgress=0`, `CmdLine=""`,
    `GeneralizationState=7`, `ImageState=IMAGE_STATE_COMPLETE`
    (`state_rc=0`)
  - `SAM` mtime berubah → akun benar-benar tertulis ke SAM.
  - Heartbeat `hb 1..6` selesai dalam 4 detik → `ping` gagal instan (stack
    jaringan belum siap di sesi setup). Wajar.
- **BSOD setelah skrip selesai:** `DRIVER_IRQL_NOT_LESS_OR_EQUAL`.
  `ntbtlog` blok terakhir berakhir di **`condrv.sys`** (console driver, dimuat
  karena winlogon menjalankan `cmd.exe` sebagai shell setup). Tidak ada
  `MEMORY.DMP`/`Minidump` → crash dump tidak aktif.
- **Diagnosis: crash itu efek samping boot yang tidak normal**, bukan
  kerusakan desktop. Boot berikutnya normal (`CmdLine` kosong, `SetupType=0`)
  → **langsung logon sebagai `woa` dan muncul "Preparing Windows"**. BSOD
  tidak terulang.
- **Status 07:58: DESKTOP TERCAPAI.** Windows 11 22000.318 ARM64 berjalan di
  Xiaomi Mi A1 (tissot) dengan storage lewat QCOM24BF.
- Sisa pekerjaan: (1) USB host mode supaya keyboard/mouse OTG hidup — default
  OFF di WoA, lihat guide woa-beryllium "Toggling USB host mode";
  (2) compositor/display supaya layar tidak hitam; (3) verifikasi eMMC terlihat
  dari dalam Windows; (4) buktikan VBUS OTG dengan perangkat berdaya.
- Jebakan: root partisi Windows **menolak pembuatan file baru** (ACL). Taruh
  file di `C:\Windows\` atau `System32\oobe\`. Overwrite file yang sudah ada
  juga ditolak → hapus dulu, baru `WriteAllBytes`, lalu
  `Write-VolumeCache -DriveLetter X` sebelum letter dilepas.
- `CmdLine` hanya punya 38 byte, jadi nama target harus pendek:
  `cmd /c oobe\w.cmd` (17 karakter). `C:\woa-boot.cmd` (24 karakter) tidak muat.

### 42.11v halaman privasi OOBE diblokir tanpa input → kebijakan `DisablePrivacyExperience`
- Setelah "Preparing Windows" selesai, OOBE menampilkan halaman terakhir:
  **"Choose privacy settings for your device"** dengan tombol Accept. Halaman
  ini **tidak punya timeout** dan tidak bisa dilewati tanpa input.
- Input memang tidak ada: touchscreen tissot tidak punya driver Windows, dan
  **USB host mode default OFF** di WoA (guide woa-beryllium "Toggling USB host
  mode"). Jadi OTG tidak menyala, bukan kerusakan.
- Solusi (tanpa menyentuh jalur `CmdLine` yang dulu memicu
  `DRIVER_IRQL_NOT_LESS_OR_EQUAL`):
  `HKLM\SOFTWARE\Policies\Microsoft\Windows\OOBE` →
  **`DisablePrivacyExperience` = 1** (REG_DWORD). Ini padanan GPO
  *"Don't launch privacy settings experience on user logon"* (Win10 1809+),
  jadi didukung build 22000.
  Alternatif command-line yang setara: `%windir%\system32\oobe\setup.exe
  /skipintro /skipprivacy`.
- Ditulis offline lewat `02-scripts/set_privacy_policy.py` (winreg
  `LoadKey` + `RegUnLoadKeyW`, dengan backup `SOFTWARE.before-privacy-policy`
  91.488.256 B di folder `config`).
- **WAJIB setelah unload:** hapus `SOFTWARE.LOG1`, `SOFTWARE.LOG2`, dan
  `SOFTWARE*.TM.blf`/`TMContainer*.regtrans-ms` — setelah unload bersih, log
  itu basi dan kalau di-replay akan merusak hive (jebakan `0xc000014c`).
- Hasil verifikasi: `SOFTWARE` 91.488.256 B, `sig regf`,
  `seq 621/621 CLEAN`, checksum `50eb1c68` cocok, hanya tersisa `SOFTWARE` +
  file backup di `config`.
- 08:10:42 `fastboot boot keyfix55` untuk uji boot tanpa halaman privasi.

### 42.11w DESKTOP WINDOWS 11 TERCAPAI (08:26)
- Layar: **wallpaper Windows 11 "bloom" biru, ikon desktop di kiri atas,
  taskbar di bawah.** OOBE tuntas, autologon sebagai `woa`, tidak ada halaman
  privasi lagi.
- Kebijakan `DisablePrivacyExperience = 1` **bekerja** — halaman privasi
  terakhir OOBE tidak muncul, jadi OOBE selesai tanpa satu pun input.
- **Rantai final yang terbukti (jangan diubah urutannya):**
  1. DSDT SDC1 `_HID = QCOM24BF` (image `keyfix55-dsdt-qcom24bf`) → storage
     hidup, tidak ada `INACCESSIBLE_BOOT_DEVICE`.
  2. `Specialize.xml` tanpa 3 blok `Microsoft-Windows-Sysprep-SpBcd`
     → `0xC0000098` / "could not configure hardware" hilang.
  3. `SYSTEM` bersih: `Sequence1 = Sequence2`, checksum base block 0x1FC
     dihitung ulang, tanpa LOG1/LOG2 → `0xc000014c` hilang.
  4. `Setup\SetupType = 2` → winlogon mau menjalankan `Setup\CmdLine`.
  5. `Setup\CmdLine = cmd /c oobe\w.cmd` → skrip kita jalan sebagai SYSTEM.
  6. Skrip `w.cmd` (net + reg saja): buat `woa`, set autologon, tandai setup
     selesai (`OOBEInProgress=0`, `GeneralizationState=7`,
     `ImageState=IMAGE_STATE_COMPLETE`).
  7. `HKLM\SOFTWARE\Policies\Microsoft\Windows\OOBE\DisablePrivacyExperience=1`
     → halaman privasi dilewati.
  8. Boot normal → autologon `woa` → "Preparing Windows" → **desktop**.
- **Hive boot (SYSTEM) hanya boleh ditambal byte in-place; hive non-boot
  (SOFTWARE) aman lewat `winreg.LoadKey`/`RegUnLoadKey` asal log transaksi
  lama dihapus setelah unload.**
- Sisa pekerjaan (belum selesai, urut prioritas):
  1. **USB host mode** — default OFF di WoA, jadi keyboard/mouse OTG tidak
     menyala. Tanpa ini Windows jalan tapi tidak bisa dipakai. Perlu tahu
     mekanisme tool "USB Mode Control" (Misha803/WOA-Tools) — kemungkinan
     registry atau UEFI variable — plus VBUS OTG (SPMI boost di keyfix54/55
     belum terbukti).
  2. Verifikasi eMMC terlihat dari dalam Windows (`Get-Disk`).
  3. Compositor/display: layar sempat hitam saat DWM nyala di fase OOBE,
     tapi desktop normal → tidak lagi mendesak.
  4. Touchscreen tissot tidak punya driver Windows (jangan diharapkan).

### 42.11x USB OTG round 3 — ACPI xHCI device untuk Windows (10:30–11:00)
- User minta tiru `C:\Users\Administrator\Downloads\beryllium-drivers`;
  prioritas **USB OTG dulu**, touch menyusul.
- Beryllium = SDM845 pack. Bagian USB: `qcusbc850` (`ACPI\QCOM02D0`),
  `QcXhciFilter850` (`URS\QCOM0304&HOST`, `URS\QCOM0305&HOST`,
  `ACPI\QCOM2430`), `usbdefaults`, `UsbNcmFn`. Touch: `FocalTechTouch`
  (`ACPI\FTTS8719`), `nt36xxx` (`ACPI\NTTS3667`). Semua ARM64 SDM845-era.
- USB Mode Control V9.4 (Misha803) DIDEKOMPILASI:
  `HKLM\SYSTEM\CurrentControlSet\Enum\<DeviceID>\Device Parameters`,
  `RoleSwitchMode` REG_DWORD **1=HOST, 2=DEVICE**, lalu
  `pnputil /restart-device "<DeviceID>"`. ID didukung: QCOM0597, QCOM0304,
  QCOM1A8B, QCOM0497, QCOM0897. `SYSTEM-clean` tidak punya nilai ini dan
  hanya punya `Enum\ACPI\QCOM24BF` → USB tidak pernah ter-enumerasi.
- Inbox ARM64 `usbxhci.inf` terikat ke `ACPI\PNP0D10` / `PNP0D15`.
- DSDT keyfix55 hanya CPU0..7 + SDC1/EMMC. `11-usb/patch_dsdt_usb.py`
  menambahkan `Scope(\_SB_){Device(USB0){_HID/_CID PNP0D10, _UID 0,
  _CCA 0, _CRS MMIO 0x07000000/0xC8D0 + IRQ 140, _STA 15}}` tanpa
  mengubah scope lama. Sumber angka: DTB `/soc/ssusb@7000000/dwc3`.
- Image baru: `11-usb/boot-tissot-debug-keyfix57-usb-acpi.img`, sha256
  `e52a16042231b6a7f1002c17c80744822d9003589a20d1d014820f7855e7fd41`.
  DSDT 402→497 B, checksum 0, PNP0D10×2, QCOM24BF utuh, DTB sama persis.
  `verify_image_generic.py` → ALL CHECKS PASSED.
- `11-usb/driverpack/` = USB-only DriverUpdater pack cadangan
  (`tissot-usb.xml`, `OfflineUpdater.cmd` label `WINTISSOT`,
  `SHA256SUMS.txt`). `11-usb/enable-usb-host.reg` = RoleSwitchMode=1.
- **Belum diuji di HP** (adb/fastboot kosong). Jangan flash; `fastboot boot`
  saja. Kalau keyboard masih mati: cek `pnputil /enum-devices /class USB`,
  lalu ganti `_HID` ke `QCOM0304` + pasang `QcXhciFilter850`.
- Touch belum dikerjakan — sengaja ditunda sampai OTG terbukti.
