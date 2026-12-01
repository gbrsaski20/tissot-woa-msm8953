# Status Fitur — Windows 11 ARM64 di Xiaomi Mi A1 (tissot, MSM8953)

Terakhir diperbarui: 2026-11-30

Dokumen ini meniru gaya
[n00b69/woa-beryllium status.md](https://github.com/n00b69/woa-beryllium/blob/main/guide/status.md),
tapi isinya **khusus tissot** dan hanya menyatakan apa yang sudah
**dibuktikan di perangkat ini**, bukan yang diharapkan bisa jalan.

Tanda:
- `[x]` berfungsi, teruji di tissot
- `[~]` sebagian / belum lengkap
- `[ ]` belum berfungsi
- `[!]` sudah dicoba dan **terbukti tidak bisa** — jangan diulang

---

## Fitur

- [x] **Display** — desktop Windows 11 ARM64 tercapai lewat UEFI
      DisplayEngine + panel DSI. Ini yang jadi dasar semua pengujian lain.
- [ ] **Touchscreen** — FT5435 di I2C3 `0x78B7000`, addr `0x38`,
      INT GPIO65, RST GPIO64. Driver sendiri (bit-bang I2C, WDM) sudah
      **termuat dan dieksekusi** di Windows; lihat bagian Touchscreen di
      bawah untuk status terkini.
- [ ] **USB (host / OTG)** — DSDT keyfix86 **tidak punya node USB sama
      sekali** (`Device()` hanya CPU0–7, SDC1, EMMC, GIO0, IC13, TSC1).
      Tanpa node ACPI, Windows tidak punya controller untuk di-bind.
      keyfix104 menambahkan node itu; lihat bagian USB di bawah.
- [ ] **Charging** — PMI8940 ada di DTB, tapi pengisian dari Windows
      belum diverifikasi. Butuh `qcbattmngr`-style driver MSM8953.
- [ ] **Battery status** — belum ada driver battery miniclass.
- [~] **GPU** — baru `basicdisplay`/`basicrender` (tanpa akselerasi).
      Driver Adreno MSM8953 belum ada.
- [ ] **Audio (speaker)** — butuh driver codec MSM8953 + WSA881x.
- [!] **Audio (3.5mm)** — di beryllium pun belum didukung.
- [ ] **Bluetooth** — butuh `qcbtfmuart`-style + firmware `.tlv/.bin`.
- [ ] **Wi-Fi** — butuh `qcwlan`-style + `bdwlan.*` per-region.
- [ ] **LTE / SMS** — butuh akses partisi modem + driver RIL. Jangan hapus
      partisi modem.
- [ ] **SD card** — eMMC (p53) jalan lewat `QCOM24BF`; SD eksternal belum.
- [ ] **Flashlight** — butuh driver flash LED (PMI8940).
- [ ] **Brightness control** — panel hidup di UEFI; kontrol brightness dari
      Windows belum diuji.
- [ ] **Camera** — di beryllium pun masih rusak.
- [!] **Fingerprint** — di beryllium pun belum.

## Sensor

- [ ] **Accelerometer** — butuh SSC / `qcsensors`-style.
- [ ] **Gyroscope**
- [ ] **Magnetometer**
- [ ] **Proximity**
- [ ] **Light sensor**
- [ ] **GPS**

---

## Touchscreen — catatan teknis

### Yang sudah terbukti

Driver sendiri (`14-driver-build/`, WDM, 29.104 B, ARM64, import hanya
`ntoskrnl` + `HAL`) **berjalan di Windows** dan menulis hasil probe ke
registry. Bukti dari hive:

| Nilai | Hasil | Arti |
|---|---|---|
| `DriverEntryRan` | 1 | `DriverEntry` benar-benar dieksekusi |
| `Stage` | 7 (READY) | seluruh jalur probe selesai |
| `MapOk` | 1 | TLMM berhasil di-map |
| `Ctl10` / `Ctl11` | `0x83` | GPIO10/11 = fungsi GPIO, pull-up, 8 mA |
| `BusIdle` | 1 | SCL & SDA terukur tinggi saat diam |
| `AckAddr` | 1 | ada slave menarik ACK di `0x38` (lihat catatan di bawah) |

Jadi bit-bang I2C di GPIO10/11 **tidak mustahil** — itu sudah lewat.

### Kenapa datanya nol (sudah diperbaiki, menunggu verifikasi)

Versi pertama membaca `ChipId = 0x00` dan `RegDump` 32 byte nol, padahal
`BusIdle = 1`. Dua gejala itu bertentangan **hanya kalau** kita menganggap
delay tetap. Penjelasannya: **rise time**.

Pull-up TLMM bersifat internal dan lemah (puluhan kOhm). Digabung
kapasitansi PCB, rise time SDA bisa 10–20 µs. Kode lama melepas SDA lalu
menunggu 5 µs tetap sebelum membaca:

- setiap bit data terbaca `0` → `ChipId = 0x00`, `RegDump` nol
- ACK terbaca "rendah" secara palsu → `AckAddr = 1` walau chip diam
- `BusIdle` tetap 1 karena di situ pin dibiarkan statis lama

Perbaikannya: **jangan pakai delay tetap untuk sampling — tunggu levelnya
dengan timeout** (`WaitLevel`, `I2C_RISE_TIMEOUT_US = 1000`). Versi v3 juga
menambahkan:

- cek ACK penulisan **alamat register** (bukan cuma alamat slave)
- bus recovery 9-clock (NXP UM10204 §3.1.16)
- pengukuran rise time SCL/SDA yang ditulis ke registry (`RiseScl`/`RiseSda`)
- scan bus `0x08..0x77` (`ScanMap`, `FoundCount`)
- uji dua alamat: `0x38` dan `0x70` (`DetAddr`, `DetId`)
- 8 sampel chip ID (`IdSamples`, `IdStable`)

### Alamat: 0x38 atau 0x70?

DTB stock menulis `reg = 0x38` (7-bit). Tapi konfigurasi FT5435 di stock
ROM Android menyebut `Slave_Addr = 0x70`, dan `0x70 == 0x38 << 1`. Di DTB
ada juga node kedua `focaltech@0x40` untuk varian lain. Karena itu v3
menguji kedua alamat dan memilih yang menghasilkan ID wajar
(`0x54`/`0x55`/`0x64`/…).

### Yang sudah dipastikan TIDAK bisa

- [!] **`FocalTechTouch.sys` (LumiaWoA, FT5x06)** — hang saat boot.
      Import-nya hanya `ntoskrnl`, `HAL`, `WDFLDR`, `WppRecorder`; tidak ada
      SpbCx/I2C/GPIOClx, hanya bicara ke `\Device\RESOURCE_HUB\`. Diuji
      D4 (`keyfix103`, TSC1 `_HID=FTTS8719` tapi `_CRS` **kosong**):
      tetap hang **sebelum logo Windows**. Jadi bukan soal resource I2C —
      binernya sendiri yang fatal di MSM8953.
- [!] **`qci2c850.sys`** — driver GENI/QUP untuk SDM845/SDM8180
      (INF-nya pakai `Qup\N\NumSe`, `Instance\N\GPII`, `OP_MODE_GPI`;
      PDB path `i2c8180_new`). MSM8953 memakai BLSP QUP **v1**
      (`qcom,i2c-msm-v2`). Register-nya tidak kompatibel.
- [!] **`qcpep850.sys`** — BSOD `SYSTEM_THREAD_EXCEPTION_NOT_HANDLED`
      di MSM8953. `inject-offline.ps1` dikunci 5 paket, qcpep diparkir di
      `12-win-drivers/rejected-qcpep/`. **Jangan diulang.**
- [!] **Permutasi ACPI keyfix78–103** — semuanya gagal. Penyebabnya baru
      dipahami setelah D4: bukan resource, tapi binernya.

---

## USB OTG — catatan teknis

### Temuan

DSDT `keyfix86` **tidak punya node USB sama sekali**. Disassembly hanya
berisi `Device()`: CPU0–7, SDC1/EMMC, GIO0, IC13, TSC1. Tidak ada `USB0`,
tidak ada `PNP0D10`, tidak ada `QCOM2430`.

Karena Windows memetakan hardware lewat ACPI, tanpa node itu controller
xHCI tidak akan pernah muncul di Device Manager — apa pun driver yang
dipasang. Ini menjelaskan kenapa injeksi `qcusbc850` + `QcXhciFilter850`
tidak menghasilkan apa pun, dan kenapa LED mouse tidak menyala.

### Data hardware (dari stock DTB, bukan tebakan)

| Item | Nilai | Sumber |
|---|---|---|
| `ssusb@7000000` reg | `0x7000000`, `0xFC000` | DTB |
| `dwc3@7000000` reg | `0x7000000`, `0xC8D0` | DTB |
| IRQ `hs_phy_irq` | **136 (0x88)** | DTB `interrupts` |
| IRQ `dwc3` | **140 (0x8C)** | DTB `interrupts` |
| IRQ `pwr_event_irq` | **220 (0xDC)** | DTB `interrupts` |
| IRQ `dp_hs_phy_irq` | **134 (0x86)** | DTB `interrupts` |
| Interrupt controller | QGIC2, phandle 1, `#interrupt-cells=3` | DTB |

Catatan: percobaan `keyfix57`/`keyfix61` memakai IRQ 172 dan 140 — 172 itu
**bukan** IRQ yang terdaftar di DTB. `keyfix104` memakai **136** dengan
flags `0x19` (Level / ActiveHigh / Shared).

### Status

- [x] `TissotUsbDxe` diperbaiki: APID SPMI di-resolve **per peripheral**, bukan
      satu APID untuk semua alamat. Ini akar masalah VBUS (lihat di bawah).
- [x] DSDT sekarang punya node `USB0` (`PNP0D10`) dengan `_CRS` dari DTB:
      MMIO `0x07000000`/`0xC8D0`, interupsi **140 (0x8C)** = inti DWC3.
- [x] Image `boot-tissot-otg-acpi.img` dibangun: 6.014.976 B,
      `os_version 0x0`, FV **tidak tumbuh** (0x1BA96A0 tetap), DSDT 703 B
      checksum valid. `sha256 bff6b8a1…1c6541`
- [ ] Diuji di perangkat: apakah `USB xHCI` muncul di Device Manager?
- [ ] VBUS 5 V: `EnableVbusOtgBoost()` sudah diperbaiki, belum dibuktikan
      mengeluarkan 5 V.

### Akar masalah VBUS: APID SPMI salah sasaran

Versi lama mencari **satu** APID (untuk `BAT_IF 0x1242`, PPID 0x212) lalu
memakai jendela APID itu untuk **semua** alamat. Padahal PMIC punya satu
PPID per halaman `0x100` byte:

| alamat | PPID | register |
|---|---|---|
| `0x1012` | 0x210 | CHGR_CFG |
| `0x11F6` | 0x211 | DCDC_OTG_TRIM6 |
| `0x1242` | 0x212 | BAT_IF CMD_CHG |

Jadi tulis ke DCDC `0x11F6` (`TR_ENB_SKIP`, syarat agar boost tidak kena
komparator over-current) mendarat di jendela BAT_IF offset `0xF6`. `CMD_CHG`
sendiri kebetulan benar, sehingga `OTG_EN` **terbaca menyala** walau 5 V
tidak pernah keluar. Bukti: jarak `chnls`→`obsrvr` tepat `0x800000` dan
`0x100 × 0x8000 = 0x800000` → `max-peripherals` = 256, bukan 512.

### Batas keras saat menambah node ACPI

FV tinggal **12 byte** ruang, dan budget LZMA pas habis. Menumbuhkan FFS =
menumbuhkan FV = `ConvertPages: failed to find range 102000-102FFF`
(itulah yang membunuh keyfix104). Karena itu DSDT baru harus **mengecil**.

Caranya: buang `TSC1` (`FTTS8719`, `_STA = 0`, tidak pernah berfungsi) lalu
tambahkan `USB0`. Hasil 703 B vs 786 B sebelumnya → −83 B, jadi FFS tetap
muat dan FV tidak berubah. `GIO0`/`IC13` dipertahankan karena `TSC1._CRS`
merujuk keduanya dan keduanya tidak berbahaya (`_STA = 0`).

### Kenapa keyfix104 tidak dipakai

keyfix104 sudah punya `USB0`, tapi (a) `_STA` sebagai `Name` bukan method,
(b) memakai IRQ **136** = `hs_phy_irq`, bukan 140, dan (c) FFS-nya tumbuh
sehingga FV tumbuh dan image gagal dipetakan. Perbaikan di image baru
menghindari ketiganya.

Urutan uji yang disarankan: boot `boot-tissot-otg-acpi.img` → cek Device
Manager (`USB xHCI` muncul?) → kalau muncul tapi device tidak terdeteksi,
itu masalah VBUS → pakai hub OTG bertenaga untuk memisahkan daya dari data.

---

## Pohon keputusan

```
Touch tidak jalan
├── Stage < 4            -> pin/mapping salah, cek Ctl10/Ctl11
├── Stage 4, AckAddr 0   -> chip belum dapat daya (L10 2.85V / L6 1.8V)
├── AckAddr 1, ChipId 0  -> rise time / alamat / bit order  <-- v3 di sini
└── ChipId 0x54          -> I2C OK, lanjut tahap 2 (VHF/HID multitouch)

USB OTG tidak jalan
├── Tidak ada node di Device Manager -> DSDT tanpa node USB  <-- keyfix104
├── Node ada, Problem 10/43          -> driver belum bind / gagal start
└── Node OK, LED mouse mati          -> VBUS 5V tidak ada (PMI8940 boost)
```

---

## Aturan keras proyek ini

1. **Jangan pernah** menaruh TSC1 dengan `_HID = FTTS8719` di DSDT.
   Itu sendiri sudah fatal, terlepas dari `_CRS` (dibuktikan D4).
2. **Jangan pernah** mengulang `qcpep`/`PEP0`. Sudah BSOD.
3. **Jangan flash** — semua uji lewat `fastboot boot`. Rollback = reboot.
4. Selalu verifikasi image baru dengan `02-scripts/verify_image_generic.py`
   sebelum boot.
