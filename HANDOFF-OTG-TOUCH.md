# HANDOFF — OTG (USB host) & TOUCHSCREEN — Xiaomi Mi A1 `tissot`

> **Untuk Claude.** Dokumen ini **self-contained**: kamu tidak akan melihat percakapan
> sebelumnya. Semua angka di bawah sudah diverifikasi dari DTB asli device dan dari
> pengujian di HP, bukan dari ingatan.
>
> Proyek: menjalankan **Windows on ARM** di Xiaomi Mi A1 (MSM8953, ARM64) memakai
> EDK2 UEFI custom yang **hanya** dijalankan lewat `fastboot boot <img>`.
>
> Dokumen pendamping: `MEMORY.md` (riwayat lengkap, 2170 baris). Baca §6 (touch),
> §12 (inventaris hardware), §13 (roadmap driver), §33 (status terakhir).
> Dokumen ini fokus **hanya** pada 2 tugas: OTG dan touchscreen.
>
> ⚠️ **Versi yang lebih baru dan lebih akurat: `HANDOFF-OTG-TOUCH-v2-CLAUDE.md`.**
> Dokumen ini (v1) punya beberapa klaim yang sudah dikoreksi di §35 `MEMORY.md`
> (terutama soal driver USB yang ternyata sudah ada sebagian di image). Baca v2 dulu.

---

## 0. Ringkasan untuk kamu (baca ini dulu)

Saat ini HP sudah bisa: boot UEFI → baca eMMC → Windows Boot Manager → **WinPE jalan**.
Yang **belum** bisa: **mengetik apa pun**. Tidak ada USB keyboard (OTG mati) dan
touchscreen mati. Akibatnya setiap debugging harus lewat "baca layar + foto", yang
sangat lambat.

Dua tugasmu:

- **TUGAS A — USB OTG host**: supaya keyboard USB jalan di UEFI Shell.
  FDF saat ini **tidak punya satu pun driver USB** (§4.2). Ini pekerjaan driver baru.
- **TUGAS B — Touchscreen FT5435**: I2C sudah terbukti ACK dan controller sudah
  melaporkan sentuhan (`TD_STATUS > 0`). Masalahnya ada di penerusan state ke GUI.
  **Jangan langsung ubah kode** — build terakhir (`keyfix28`) belum pernah diuji
  dengan benar (§5.4).

> **Catatan penting dari saya (yang menulis dokumen ini):** untuk menyelesaikan
> instalasi Windows, **input sebenarnya tidak dibutuhkan**. Installer sudah otomatis
> lewat `startnet.cmd`. Blocker terakhir bukan input, tapi bug `mountvol` di skrip
> itu (sudah diperbaiki, tinggal di-push). Jadi kerjakan OTG/touch sebagai
> *unblocker untuk debugging jangka panjang*, bukan sebagai syarat install.

---

## 1. Kondisi proyek saat ini

### 1.1 Sudah beres (jangan diutak-atik)

| Hal | Status |
|---|---|
| Boot UEFI via `fastboot boot` | jalan |
| eMMC baca (8-bit HS 50 MHz, ADMA2) | jalan, CRC GPT valid, 53 partisi |
| `0xc000000d` Windows Boot Manager | **fixed** — penyebabnya device path `MSG_EMMC_DP 0x1D`, diganti `VenHw` |
| WinPE boot | jalan (setelah `InstRoot` di hive SOFTWARE diperbaiki jadi `X:\`) |
| Payload installer | `boot.wim` p51+p52 sudah diganti, `install.esd` sudah ada di p53 |

### 1.2 Belum beres

| Hal | Gejala |
|---|---|
| **USB OTG** | tidak ada reaksi sama sekali; FDF tidak punya driver USB |
| **Touchscreen** | tidak ada reaksi; I2C ACK OK, tapi GUI tidak dapat event |
| Installer Windows | `startnet.cmd` gagal di `mountvol` (bug GUID) — **sudah diperbaiki, belum dipasang** |

---

## 2. Aturan keras (JANGAN dilanggar)

1. **Jangan pernah flash permanen.** Hanya `fastboot boot <img>`. Partisi boot tidak boleh ditulis.
2. **Jangan ubah GPT / partisi.** Layout sudah final:
   - p51 `pe` FAT32 @ LBA **59596800** (2000 MiB) — extract ISO + `sources/boot.wim`
   - p52 `esp` FAT32 @ LBA **58593281** (489 MiB) — ESP asli, `\EFI\BOOT\BOOTAA64.EFI`
   - p53 `win` NTFS @ LBA **63692800** — `install.esd`, `Drivers\components\QCOM`
   - disk GUID `98101b32-bbe2-4bf2-a06e-2bb33d000c20`
3. **Jangan hapus** `04-woa/backup-tissot-20261127/`.
4. Kalau menulis eMMC dari UEFI, hormati `WRITE_FLOOR_LBA 58593281` (di bawah ESP = region Qualcomm).
5. Semua build **dari PowerShell**, bukan bash (lihat §6.3).

---

## 3. Kenapa input jadi prioritas

Sekarang satu-satunya input adalah 3 tombol fisik (Power→Enter, Vol+/Vol−).
Itu cukup untuk navigasi menu SimpleInit, **tidak cukup untuk mengetik perintah**.

`EmbeddedPkg/Drivers/VirtualKeyboardDxe` yang ada di FDF **bukan** keyboard layar —
itu jembatan `gPlatformVirtualKeyboardProtocolGuid` → `SimpleTextIn` (dipakai HiKey
untuk tombol fastboot → huruf 'f'). Tidak ada GUI keyboard di UEFI Shell.

Jadi jalan keluarnya hanya dua: **keyboard USB** (TUGAS A) atau **touch** yang benar
(TUGAS B, tapi touch hanya membantu GUI SimpleInit, bukan Shell).

---

## 4. TUGAS A — USB OTG host (keyboard USB)

### 4.1 Fakta hardware (diverifikasi dari `full/tissot.dtb`)

Semua alamat di bawah **sudah dibaca dari DTB asli**, jangan diganti dengan tebakan.

| Blok | Alamat | Keterangan |
|---|---|---|
| `ssusb@7000000` | `0x07000000` size `0xFC000` | wrapper Qualcomm, `compatible = qcom,dwc-usb3-msm` |
| ↳ `ahb2phy_base` | `0x0007E000` size `0x400` | TCSR/ahb2phy |
| ↳ `dwc3@7000000` | `0x07000000` size `0xC8D0` | `compatible = snps,dwc3` — **inti xHCI ada di sini** |
| ↳ `usbbam@7104000` | `0x07104000` size `0x1A934` | BAM DMA (tidak wajib untuk host sederhana) |
| `qusb@79000` | `0x00079000` size `0x180` | **QUSB2 PHY (HS)** — `compatible = qcom,qusb2phy` |
| ↳ `ref_clk_addr` | `0x01841030` | |
| ↳ `tcsr_phy_clk_scheme_sel` | `0x0193F044` | |
| ↳ `tcsr_phy_level_shift_keeper` | `0x0193F020` | |
| `ssphy@78000` | `0x00078000` size `0x9F8` | QMP SS PHY — **tidak dipakai** (lihat di bawah) |
| `usb_nop_phy` | — | `usb-nop-xceiv` |
| `dbm@70f8000` | `0x070F8000` | DBM (debug) |

**Penting — perangkat ini USB 2.0 saja.** `dwc3` punya `usb-phy = <0x138 0x139>`;
`0x138` = `qusb@79000`, `0x139` = `usb_nop_phy` (bukan `ssphy@78000`).
Artinya **SuperSpeed QMP PHY tidak perlu diinisialisasi**. Ini memotong pekerjaan
hampir separuh — cukup QUSB2 PHY + DWC3.

Interrupt (dari DTB, kalau nanti mau pakai IRQ):
`dwc3` IRQ **140** (`0x8c`); `ssusb` punya `hs_phy_irq` 136 (`0x88`),
`ss_phy_irq` 220 (`0xdc`), `pwr_event_irq` 134 (`0x86`).
EDK2 `XhciDxe` **polling**, jadi IRQ tidak wajib.

Clock yang disebut DTB (`core_clk`, `iface_clk`, `utmi_clk`, `sleep_clk`, `xo`,
`cfg_ahb_clk`) — **belum ada driver clock**. Lihat §4.5 soal ini.

### 4.2 Kenapa belum jalan

**KOREKSI (lihat §35 MEMORY.md):** klaim lama "tidak ada driver USB sama sekali"
**salah**. Hasil parse FFS `keyfix52` menunjukkan yang **sudah ada** di image:

```
UsbBusDxe          240612b7-a063-11d4-9a3a-0090273fc14d
UsbMouseDxe        2d2e62aa-9ecf-43b7-8219-94e7fc713dfe
UsbMassStorageDxe  9fb4b4a7-42c0-4bcd-8540-9bcc6711f83e
```

Yang **benar-benar tidak ada**: **`XhciDxe`, `UsbKbDxe`, dan driver DWC3 UEFI**.
(String "dwc3" di image berasal dari blob Linux yang tertanam, bukan driver UEFI.)

Jadi pekerjaannya bukan "menambah seluruh stack USB", tapi menambah **host
controller driver + keyboard driver** di atas `UsbBusDxe` yang sudah ada.

`tissot.fdf.inc` sendiri memuat: dtb FFS, TissotKeyDxe, TissotSdccDxe,
NonDiscoverablePciDeviceDxe, SdMmcPciHcDxe, EmmcDxe, TissotEmmcDiagDxe.
**`TissotEmmcDxe` TIDAK ada di FDF** — ia disisipkan ke image oleh
`build_keyfix51.py`. Artinya **build FDF murni ≠ keyfix52**; ini harus diatasi
supaya image baru tidak kehilangan driver eMMC.

Tambahan: LK/bootloader meninggalkan controller DWC3 dalam **device mode**
(itu yang dipakai `fastboot`). UEFI harus me-reset dan memaksanya ke **host mode**.

### 4.3 Rencana implementasi

Driver-driver yang dibutuhkan **sudah ada** di tree (tidak perlu menulis dari nol):

```
Common/edk2/MdeModulePkg/Bus/Pci/XhciDxe/XhciDxe.inf
Common/edk2/MdeModulePkg/Bus/Usb/UsbBusDxe/UsbBusDxe.inf
Common/edk2/MdeModulePkg/Bus/Usb/UsbKbDxe/UsbKbDxe.inf
Common/edk2/MdeModulePkg/Bus/Usb/UsbMassStorageDxe/UsbMassStorageDxe.inf
Common/edk2/MdeModulePkg/Bus/Usb/UsbMouseDxe/UsbMouseDxe.inf
Common/edk2/MdeModulePkg/Bus/Pci/NonDiscoverablePciDeviceDxe/NonDiscoverablePciDeviceDxe.inf
```

**Langkah:**

1. **Tulis `Platform/Xiaomi/msm8953/TissotUsbDxe/TissotUsbDxe.inf` + `.c`.**
   Tugasnya hanya:
   a. Nyalakan regulator/PHY yang diperlukan (kalau perlu).
   b. Reset + init DWC3 ke host mode.
   c. Daftarkan controller sebagai *non-discoverable PCI device* dengan
      **class code xHCI** supaya `XhciDxe` mau bind.

   Cara (c) — pola yang sudah terbukti di `TissotSdccDxe.c` untuk eMMC; tiru saja:

   ```c
   NON_DISCOVERABLE_DEVICE_DESC  Desc = {
     0,                      // Controller
     EFI_PCI_CLASS_CODE_USB, // 0x0C
     0x03,                   // USB / xHCI programming interface
     0x30,
     DWC3_BASE,              // 0x07000000
     DWC3_SIZE               // 0xC8D0
   };
   ```

   `XhciDxe` akan mem-`LocateDevicePath` dan bind. Ini jauh lebih murah daripada
   menulis driver xHCI sendiri.

2. **Init DWC3 ke host mode.** Urutan minimal (offset register DWC3, dari
   `drivers/usb/dwc3/core.h` — sudah diverifikasi):

   ```
   DWC3_GSBUSCFG0      0xC100
   DWC3_GCTL           0xC110   CORESOFTRESET = BIT(11), PrtCapDir = bits[13:12]
   DWC3_GSNPSID        0xC120
   DWC3_GUSB2PHYCFG(n) 0xC200 + n*4
   DWC3_GUSB3PIPECTL(n)0xC2C0 + n*4
   DWC3_DCFG           0xC700
   DWC3_DCTL           0xC704   RUN_STOP = BIT(31), CSFTRST = BIT(30), LSFTRST = BIT(29)
   DWC3_DSTS           0xC70C
   ```

   Urutan yang disarankan:

   ```c
   /* 1. reset core */
   RegW(DWC3_BASE + 0xC110, RegR(DWC3_BASE + 0xC110) | BIT11);   /* CORESOFTRESET */
   while (RegR(DWC3_BASE + 0xC110) & BIT11) { }                   /* tunggu clear */
   /* 2. reset device controller */
   RegW(DWC3_BASE + 0xC704, BIT30);                               /* DCTL.CSFTRST */
   while (RegR(DWC3_BASE + 0xC704) & BIT30) { }
   /* 3. paksa host mode */
   RegW(DWC3_BASE + 0xC110,
        (RegR(DWC3_BASE + 0xC110) & ~(3u << 12)) | (1u << 12));   /* PrtCapDir = Host */
   /* 4. jalankan controller */
   RegW(DWC3_BASE + 0xC704, RegR(DWC3_BASE + 0xC704) & ~BIT31);   /* RUN_STOP = 0 */
   /* 5. PHY tidak suspend */
   RegW(DWC3_BASE + 0xC200, RegR(DWC3_BASE + 0xC200) & ~BIT6);    /* GUSB2PHYCFG.SusPHY */
   ```

   Setelah `GCTL.PrtCapDir = Host`, area BAR0 DWC3 menjadi register xHCI
   (`CAPLENGTH` di `0x00`, `HCIVERSION` di `0x02`), sehingga `XhciDxe` bisa jalan.

3. **Init QUSB2 PHY** di `0x00079000` dengan tabel dari DTB (pasangan
   *value, register offset*, urut):

   ```c
   /* qcom,qusb-phy-init-seq — 11 pasang (value, offset) */
   0xF8, 0x80,
   0xB3, 0x84,
   0x83, 0x88,
   0xC0, 0x8C,
   0x14, 0x9C,
   0x30, 0x08,
   0x79, 0x0C,
   0x21, 0x10,
   0x00, 0x90,
   0x9F, 0x1C,
   0x00, 0x18,
   ```

   Tulis `*(UINT32 *)(QUSB_BASE + off) = val;` berurutan, dengan jeda kecil.
   Tambahan yang biasanya diperlukan setelah tabel: clear `PLL_RST` dan tunggu
   `PLL_LOCK` di `QUSB2_PHY_PLL_STATUS` (`offset 0x1C` bit 0).

4. **Tambahkan ke FDF/DSC** (`tissot.fdf.inc` + `tissot.dsc`):

   ```
   INF Platform/Xiaomi/msm8953/TissotUsbDxe/TissotUsbDxe.inf
   INF MdeModulePkg/Bus/Pci/XhciDxe/XhciDxe.inf
   INF MdeModulePkg/Bus/Usb/UsbBusDxe/UsbBusDxe.inf
   INF MdeModulePkg/Bus/Usb/UsbKbDxe/UsbKbDxe.inf
   INF MdeModulePkg/Bus/Usb/UsbMassStorageDxe/UsbMassStorageDxe.inf
   ```

   **Urutan penting**: `TissotUsbDxe` harus jalan **sebelum** `XhciDxe`
   (pakai DEPEX ke `gEfiNonDiscoverablePciDeviceProtocolGuid`, atau letakkan
   lebih dulu di FDF — FDF menentukan urutan dispatch).

5. **Rebuild penuh** (bukan menambal FFS di image jadi — itu jebakan yang sudah
   pernah gagal, lihat §7). Lihat §6.

### 4.4 Jebakan terbesar: **VBUS**

Ini yang paling sering membuat "driver benar tapi tetap mati".

- Dalam host mode, HP harus **memberi 5 V** ke VBUS. Itu dilakukan oleh charger
  IC **PMI8940** (SPMI SID 2) lewat blok `qcom,otg@1100` /
  `qcom,smbcharger-boost-otg` (lihat DTB `/soc/qcom,spmi@200f000/qcom,pmi8940@2/`).
- **Belum ada driver SPMI/charger di UEFI.** Tanpa itu, VBUS tidak menyala dan
  keyboard tidak akan terdeteksi walau xHCI sudah sempurna.
- **Cara menguji tanpa menyentuh PMIC**: pakai **USB hub bertenaga** (self-powered)
  atau kabel Y dengan power injection. Kalau dengan hub bertenaga keyboard sudah
  terdeteksi, berarti driver USB-mu benar dan sisanya cuma masalah VBUS.
  **Lakukan ini lebih dulu** — memisahkan dua masalah yang sangat berbeda.
- Kalau nanti mau menyalakan VBUS dari UEFI: butuh tulis SPMI ke PMI8940
  (SID 2), register OTG di SMB2. Referensi Linux: `qpnp-smb2.c` /
  `smb2-charger.c`, fungsi `smblib_set_opt_otg_control` /
  `smblib_masked_write(chg, OTG_CMD_CTL_REG, ...)`.

### 4.5 Jebakan kedua: **clock & regulator belum ada driver**

DWC3 dan QUSB2 butuh `core_clk`, `iface_clk`, `utmi_clk`, `cfg_ahb_clk`, dan
regulator (`vdd` 0.9 V, `vdda18`, `vdda33`, `USB3_GDSC`).

**Kemungkinan besar LK sudah menyalakannya** dan tidak mematikannya (sama seperti
kasus eMMC, di mana `TissotEmmcDxe` bisa jalan tanpa driver clock). **Coba dulu
tanpa driver clock.** Kalau PHY tidak mau lock atau `CAPLENGTH` terbaca
`0xFFFFFFFF`, baru curiga clock/regulator.

Cara cepat memastikan: baca `CAPLENGTH` (offset `0x00`) dan `HCIVERSION`
(offset `0x02`) di `0x07000000`. Kalau masuk akal — `CAPLENGTH` biasanya
`0x40`, `HCIVERSION` `0x0100` (xHCI 1.0) atau `0x0110` (1.1) — berarti clock
hidup. Kalau `0xFFFFFFFF` atau `0x00000000`, clock/regulator belum nyala.

### 4.6 Verifikasi tanpa input

Karena tidak bisa mengetik, **setiap hasil harus terlihat di layar**. Buat
`TissotUsbDxe` menggambar indikator dengan `EFI_GRAPHICS_OUTPUT_PROTOCOL`
(`Blt(EfiBltVideoFill)`) — pola ini sudah dipakai di `TissotKeyDxe.c`
(fungsi `TissotDiagDraw`) dan `TissotEmmcDiagDxe.c`, **tiru saja**.

Kotak yang disarankan (koordinat 8×8 px, di baris `y=0`):

| Posisi | Warna | Arti |
|---|---|---|
| (0,0) | merah | DWC3 `CAPLENGTH` terbaca wajar (clock hidup) |
| (12,0) | hijau | QUSB2 PHY `PLL_LOCK` = 1 |
| (24,0) | biru | `GCTL.PrtCapDir == Host` |
| (36,0) | putih | ada handle `gEfiUsbIoProtocolGuid` (device terdeteksi) |
| (48,0) | kuning | ada handle `gEfiSimpleTextInProtocolGuid` dari USB (keyboard!) |

Kalau kotak (48,0) kuning → **selesai**, keyboard hidup.

---

## 5. TUGAS B — Touchscreen FT5435

### 5.1 Fakta hardware (diverifikasi dari DTB)

| Item | Nilai |
|---|---|
| Controller | FocalTech **FT5435** (`compatible = focaltech,5435`) |
| I2C bus | `i2c@78b7000` = **`0x078B7000`**, size `0x600`, `qcom,i2c-msm-v2` |
| I2C IRQ | 97 (`0x61`), clock out 400 kHz (`0x61A80`) |
| Alamat I2C | **`0x38`** (node kedua `focaltech@40` juga ada di DTB, `focaltech,fts`) |
| SDA | TLMM GPIO **10** |
| SCL | TLMM GPIO **11** |
| RESET | TLMM GPIO **64** — DTB flag `0` = **ACTIVE HIGH** |
| IRQ | TLMM GPIO **65** (`interrupts = <0x41 0x2>`, falling edge) |
| Display | 1080×1920 (0x438 × 0x780) |
| Reset delay | 200 ms (DTB `hard-reset-delay`) |
| Regulator | `vdd-supply` phandle `0xe6`, `vcc_i2c-supply` phandle `0xea` (belum ada driver) |

TLMM: `TLMM_BASE = 0x01000000`, `GPIO_CFG(n) = base + 0x1000*n`,
`GPIO_IN_OUT(n) = +0x4`. Konfigurasi GPIO: `mux=2 (func0)`, `pull=0`,
`oe=9`; **pull-up = `0x3`**, `0x1` = pull-down (salah, membuat mati).

### 5.2 Yang sudah TERBUKTI (jangan diulang lagi)

Ini hasil pengujian nyata di HP, bukan dugaan:

1. **I2C ACK di `0x38` berhasil** — dibuktikan kotak MERAH pada `keyfix25`,
   dan grid scan `keyfix23`.
2. **Reset polarity benar**: assert **HIGH** 20 ms → de-assert **LOW** 100 ms.
   Polaritas terbalik (mengira active-low) menahan IC dalam reset permanen dan
   membuat **seluruh bus I2C tidak ACK** — ini bug lama yang sudah diperbaiki.
3. **Controller melaporkan sentuhan**: kotak ke-3 (`TD_STATUS > 0`) **PUTIH**
   saat jari menempel (`keyfix26`). Jadi IC hidup, scan jalan, dan ada finger data.
4. **Chip ID** dibaca dari reg `0xA3` (harapan `0x54`).
5. Consumer GUI ada dan aktif: `GPLDrivers/Library/SimpleInit/src/gui/drivers/uefi_touch.c`
   memakai `EFI_ABSOLUTE_POINTER_PROTOCOL`; log SimpleInit menunjukkan
   `uefitouch: found new uefi absolute ...`.

### 5.3 Status kode sekarang (`01-source/TissotKeyDxe.c`)

- `TissotTouchRead()` membaca 7 byte mulai reg `0x02`:
  `Buf[0]=TD_STATUS`, `Buf[1]=P1_XH`, `Buf[2]=P1_XL`, `Buf[3]=P1_YH`, `Buf[4]=P1_YL`.
  Dekode: `X = ((Buf[1] & 0x0F) << 8) | Buf[2]`, `Y = ((Buf[3] & 0x0F) << 8) | Buf[4]`.
- **Press indicator = `Buf[0] > 0`** (bukan event flag — event bit FT5x06 tidak
  cocok dengan firmware ini).
- Consumer (`TissotKeyPoll`) mengisi `EFI_ABSOLUTE_POINTER_STATE`,
  `ActiveButtons = 1` saat pressed, dan hanya `SignalEvent` kalau
  X/Y/ActiveButtons berubah.
- Ada fallback **tap → `CHAR_CARRIAGE_RETURN`** pada rising edge.

### 5.4 ⚠️ LANGKAH PERTAMA WAJIB: uji ulang, jangan langsung ubah kode

Build terakhir yang **pernah benar-benar diuji** adalah `keyfix26`/`keyfix27`.
`keyfix28` (yang memperbaiki box diagnostik + menambah tap→Enter) **tidak pernah
diverifikasi** — user langsung pindah ke Windows. Ada kemungkinan besar touch
**sudah jalan** dan laporan "masih mati" berasal dari image lama yang ter-boot.

**Lakukan ini dulu:** build image yang membawa `keyfix28` apa adanya, tambahkan
satu indikator baru yang **paling menentukan**:

```
kotak (0, 0)   : PUTIH kalau g_BS->HandleProtocol(handle AbsolutePointer)
                 mengembalikan TouchState.ActiveButtons != 0
```

Kalau kotak itu putih saat disentuh → masalahnya **bukan** di driver, tapi di
consumer LVGL / SimpleInit. Jangan buang waktu di I2C lagi.

### 5.5 Kalau memang masih mati: dump byte mentah

Daripada menebak register map, **gambar byte mentahnya di layar**. Tambahkan
fungsi yang, saat `TD_STATUS > 0`, menggambar 7 kotak berisi bit dari
`Buf[0..6]` (putih = 1). Dengan begitu kamu bisa membaca register map yang
sebenarnya tanpa serial console.

Yang perlu dipastikan dari dump itu:

- Apakah `Buf[1]` bits 7:6 berubah antara DOWN/CONTACT/UP?
- Apakah `Buf[1] & 0x0F` (X high nibble) masuk akal untuk 1080 lebar?
  (nilai harus ≤ 4, karena 1080 = 0x438)
- Apakah `Buf[3] & 0x0F` ≤ 7 untuk 1920 tinggi (0x780)?

Kalau X/Y nibble tidak masuk akal → layout register berbeda; coba mulai dari
reg `0x03` (varian FT5x06 lain) atau baca `0x01` (`GEST_ID`) sebagai pembeda.

### 5.6 Hipotesis yang sudah gugur (jangan diulang)

| Hipotesis | Status |
|---|---|
| Alamat I2C salah | **gugur** — ACK di `0x38` |
| Polaritas reset salah | **gugur** — sudah dibetulkan di `keyfix25` |
| Pin mux / pull-up salah | **gugur** — bus ACK, scan jalan |
| IC tidak terdeteksi | **gugur** — chip ID terbaca, `TD_STATUS` bergerak |
| Register map bergeser 1 | **sudah diperbaiki** (`Buf[1..4]`, bukan `Buf[2..5]`) |
| Event flag FT5x06 | **gugur** — dipakai `TD_STATUS` sebagai gantinya |
| `(TISSOT_KEY_PRIVATE *)This` cast salah | **sudah diperbaiki** dengan `CR(...)` |

---

## 6. Toolchain build

### 6.1 Lokasi

```
full/work/edk2-msm/                          <- tree edk2-msm (platform)
full/work/edk2-msm/Common/edk2/              <- EDK2 upstream (MdeModulePkg, dst)
full/work/edk2-msm/Platform/Xiaomi/msm8953/  <- driver custom + tissot.dsc + tissot.fdf.inc
full/work/edk2-msm/Platform/Qualcomm/msm8953/<- msm8953.dsc / msm8953.fdf
full/work/edk2-msm/build.sh                  <- build resmi edk2-msm
```

Salinan kerja skrip/konfigurasi yang dipakai selama ini ada di `07-sdcc/`
(`tissot.dsc`, `tissot.fdf.inc`) dan `08-buildfix/` (`tissot.dsc`,
`msm8953.fdf.*`, `verify_fv.py`).

### 6.2 Build penuh

```bash
cd full/work/edk2-msm
./build.sh --device tissot --release RELEASE
```

Syarat layout FD (sudah terbukti): **32 MB @ `0xCE000000` dengan FVMAIN LZMA**.
Kalau lupa, image tidak akan di-boot oleh BootShim.

### 6.3 Compile satu driver saja (untuk iterasi cepat)

Untuk driver yang **sudah ada slot-nya** di image (seperti `TissotEmmcDxe`),
lebih cepat compile satu `.efi` lalu tukar FFS-nya — pola ini ada di
`09-emmcdrv/tissot-emmc-driver/build_keyfix51.py` dan `verify_kf51.py`.

**Wajib dari PowerShell**, bukan bash:

```powershell
$edk = "C:\Users\Administrator\Desktop\tissot-uefi-backup\10-edk2\edk2\MdePkg\Include"
clang --target=aarch64-unknown-windows-msvc -O2 -ffreestanding `
  -I"$edk" -I"...\01-source" -c TissotKeyDxe.c -o v.obj
lld-link /subsystem:efi_application /entry:EfiMain /nodefaultlib `
  /out:v.efi v.obj
```

Alasan: bash MSYS2 gagal (`Uefi.h not found`) dan `lld-link` menganggap
`/subsystem:...` sebagai path file.

**Tapi untuk TUGAS A (USB) kamu WAJIB build penuh** — karena menambah driver
baru, bukan menukar FFS yang sudah ada.

### 6.4 Verifikasi sebelum dikirim (WAJIB)

Jangan pernah kirim image tanpa diverifikasi. Pakai
`09-emmcdrv/tissot-emmc-driver/verify_kf51.py` sebagai pola; yang diperiksa:

- header Android `boot.img` v0, page 2048, payload `0x2000090`
- DTB trailer 269968 byte di akhir kernel
- checksum FV `FVMAIN_COMPACT` + `FvMain`
- ukuran deklarasi LZMA cocok
- setiap FFS: `Size`/`State 0xF8`/checksum header
  (`(sum(hdr[:24]) - hdr[23] - hdr[17]) & 0xFF == 0`)
- section `0x13` (DEPEX) / `0x10` (PE32) / `0x15` (UI) ada
- PE tertanam == PE hasil build

### 6.5 Kirim ke HP

```bash
fastboot boot boot-tissot-<nama>.img
```

**Jangan** `fastboot flash`. Jangan sentuh partisi.

---

## 7. Jebakan yang sudah memakan banyak waktu (hindari)

1. **Jangan menambal slot FFS di image jadi untuk menambah driver baru.**
   Pernah berakhir "FVMAIN penuh, sisa 22 byte". Tambah `INF` ke
   `tissot.fdf.inc` + `tissot.dsc` lalu build penuh.
2. **`adb pull/push /mnt/...` dari bash MSYS2 gagal** — path absolut diubah jadi
   `C:/.../PortableGit/mnt/...`. Selalu `export MSYS_NO_PATHCONV=1`.
3. **`wimlib-imagex update` hanya boleh satu `--command`** — sisanya lewat stdin.
4. **Jangan pakai device path `MSG_EMMC_DP (0x1D)`** untuk media yang harus dibaca
   Windows — parser Windows tidak mengenalnya → `0xc000000d`. Pakai `VenHw`.
5. **`mountvol W: \\?\Volume{GUID-GPT}\` tidak pernah bekerja.** Windows memakai
   *volume GUID* sendiri (dibuat mountmgr), bukan GUID partisi GPT. Pakai `diskpart`.
6. **`LOG=W:\...` sebelum W: ada** = log tidak pernah tertulis, dan gejalanya
   membingungkan (bagian log kosong). Tulis log ke `X:\` (ramdisk).
7. **Touch: jangan percaya laporan "masih mati" tanpa memastikan image mana yang
   ter-boot.** Sudah dua kali laporan negatif ternyata dari image lama.
8. **Jangan pakai `MSG_EMMC_DP`/subtype messaging baru** di mana pun untuk boot path.
9. **Jangan install `SimplePointer`** untuk touch — `uefi_pointer.c` men-set
   `continue_reading = true` setiap read → loop LVGL tidak berhenti. Pakai
   `AbsolutePointer`.
10. **Debug output**: tidak ada serial console. Satu-satunya kanal adalah
    **gambar di layar** (`EFI_GRAPHICS_OUTPUT_PROTOCOL->Blt`) atau `DEBUG()` yang
    tidak terlihat. Rancang setiap eksperimen agar hasilnya *terlihat*.

---

## 8. Definisi selesai

### TUGAS A (OTG)
- [ ] `TissotUsbDxe` ter-dispatch, `GCTL.PrtCapDir == Host`
- [ ] `XhciDxe` bind ke controller (tidak ada `EFI_UNSUPPORTED` di log)
- [ ] `UsbBusDxe` menemukan minimal 1 device saat keyboard/hub dicolok
- [ ] `UsbKbDxe` menghasilkan handle `SimpleTextIn` → **bisa mengetik di Shell**
- [ ] Diuji dengan **hub bertenaga** DAN dengan VBUS dari PMIC (kalau sudah ada)

### TUGAS B (touch)
- [ ] `TouchState.ActiveButtons != 0` terbukti di layar saat jari menempel
- [ ] Koordinat yang dilaporkan masuk akal (0..1080, 0..1920), bukan pojok
- [ ] Menu SimpleInit bisa dipilih dengan tap
- [ ] Release tidak "melompat" ke pojok kiri atas

---

## 9. File & path penting

| Path | Isi |
|---|---|
| `MEMORY.md` | riwayat lengkap proyek (2170 baris). §6 touch, §12 hardware, §13 roadmap, §33 status |
| `01-source/TissotKeyDxe.c` | driver tombol + touch FT5435 + diagnostik on-screen |
| `01-source/TissotKeyDxe.inf` | |
| `07-sdcc/TissotSdccDxe.c` | contoh pola NonDiscoverablePciDevice untuk eMMC — **tiru untuk USB** |
| `07-sdcc/tissot.fdf.inc` / `tissot.dsc` | daftar driver (tambahkan USB di sini) |
| `09-emmcdrv/tissot-emmc-driver/` | driver eMMC aktif (`TissotEmmcDxe`), skrip build+verify FFS |
| `full/work/edk2-msm/` | tree build sebenarnya |
| `full/tissot.dtb` | DTB asli — **sumber kebenaran semua alamat** |
| `02-scripts/fdt_props.py` | parser DTB baru: `python 02-scripts/fdt_props.py full/tissot.dtb "usb\|qusb"` |
| `02-scripts/dtb.py` | dump struktur DTB |
| `02-scripts/bcd_dump.py`, `reg_get.py`, `reg_set.py` | tool hive BCD/registry offline |
| `04-woa/` | WinPE, WIM, ISO, OrangeFox recovery |
| `05-logs/` | log sesi (`dtb.txt`, `sys32.txt`, `bcd-now/`) |

### Perintah DTB yang sering dipakai

```bash
python 02-scripts/fdt_props.py full/tissot.dtb "ssusb|dwc3|qusb|ssphy"
python 02-scripts/fdt_props.py full/tissot.dtb "focaltech|i2c@78b7000"
python 02-scripts/fdt_props.py full/tissot.dtb "tlmm|pinctrl"      # cari pin mux
python 02-scripts/dtb.py full/tissot.dtb                            # struktur penuh
```

---

## 10. Saran urutan kerja (paling efisien)

1. **TUGAS B dulu, hanya 1 build**: uji ulang `keyfix28` + indikator
   `ActiveButtons != 0`. Kalau putih → touch **sudah selesai**, lanjut ke A.
   Ini bisa selesai dalam satu iterasi dan langsung memberi kita mouse.
2. **TUGAS A dengan hub bertenaga**: jangan tunggu driver PMIC/VBUS. Kalau
   keyboard hidup lewat hub bertenaga, berarti xHCI-mu benar dan sisa pekerjaan
   hanya VBUS.
3. **Baru** sentuh PMIC/SPMI untuk VBUS kalau langkah 2 sudah lolos.

Jangan mengerjakan VBUS/PMIC lebih dulu — itu pekerjaan besar (SPMI arbiter +
SMB2 charger) dan bisa menutupi bug di driver USB yang sebenarnya sederhana.
