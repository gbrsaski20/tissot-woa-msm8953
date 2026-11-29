# Target jangka panjang — status beryllium (n00b69/woa-beryllium)

Sumber: https://github.com/n00b69/woa-beryllium/blob/main/guide/status.md
(dibaca 2026-11-29). Ini **target**, bukan hasil tissot hari ini.

## Feature matrix beryllium

| Feature | Beryllium | Tissot sekarang | Catatan |
|---|---|---|---|
| Audio (speakers) | ✅ | ❌ belum | butuh driver MSM8953 / TAS2559-like |
| Audio (3.5mm) | ❌ | ❌ | belum didukung di beryllium pun |
| Battery status | ✅ | ❌ belum | Beryl: `qcbattminiclass850`, `qcbattmngr850` |
| Bluetooth | ✅ | ❌ belum | `qcbtfmuart850` + firmware `.tlv/.bin` |
| Brightness | ✅ | ~ | UEFI panel jalan; Windows brightness belum dicek |
| Camera | ❌ | ❌ | beryllium pun masih broken |
| LTE | ✅ | ❌ belum | butuh modem partition + APN; jangan hapus modem |
| Charging | ✅ (lambat, QC 3.0) | ❌ belum diverifikasi | PMI8940 ada di DTB |
| Display | ✅ | ✅ | desktop Windows 11 tercapai |
| Flashlight | ✅ | ❌ belum | |
| GPU | ✅ (tanpa akselerasi x64) | ~ | basicdisplay saat ini |
| SD card | ✅ | ❌ belum | eMMC p53 jalan; SD eksternal belum |
| SMS | ❌ | ❌ | beryllium pun belum |
| Touchscreen | ✅ | ❌ | FT5435; driver beryllium bukan untuk IC ini |
| UFS/eMMC | ✅ | ✅ | `QCOM24BF` + keyfix55 |
| USB | ✅ | 🟡 round 3 | `keyfix57-usb-acpi.img`, belum diuji |
| Wi-Fi | ✅ | ❌ belum | `qcwlan850` + firmware `bdwlan.*` |
| Accelerometer | ✅ | ❌ belum | SSC / `qcsensors850` |
| Fingerprint | ❌ | ❌ | |
| GPS | ✅ | ❌ belum | |
| Gyroscope | ✅ | ❌ belum | |
| Light sensor | ❌ | ❌ | |
| Magnetometer | ✅ | ❌ belum | |
| Proximity | ❌ | ❌ | |

## Urutan realistis untuk tissot

1. **USB OTG** — round 3, uji dulu. Tanpa keyboard, semua item lain sulit
   divalidasi dari dalam Windows.
2. **Touchscreen** — cari/port driver FT5435 ARM64; jangan pakai
   `FocalTechTouch` (`FTTS8719`) atau `nt36xxx` (`NTTS3667`) beryllium apa adanya.
3. **Battery/charging** — paling dekat ke hardware yang sudah dikenal
   (PMI8940 di DTB), tapi INF beryllium `850` harus disesuaikan.
4. **Wi-Fi + Bluetooth** — butuh firmware MSM8953, bukan file `bdwlan.*` SDM845.
5. **Sensors, audio, LTE** — terakhir; butuh blob/vendor tree MSM8953.

## Halangan struktural
- WOA-Drivers punya komponen **AnySoC / MSM8998 / SDM845** saja. Tidak ada
  komponen MSM8953/tissot. Banyak INF beryllium mengikat HID `QCOMxxxx`
  spesifik SDM845.
- Jadi "salin semua driver beryllium" **tidak** akan langsung working.
  Yang bisa ditiru: **struktur pack, urutan install, dan pola HID/ACPI**,
  bukan biner driver SoC-nya.
- Jangan hapus atau flash partisi modem; beryllium sendiri punya langkah
  restore modem jika hilang.
