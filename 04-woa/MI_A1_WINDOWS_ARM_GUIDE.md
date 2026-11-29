# Windows on ARM64 — Xiaomi Mi A1 (tissot)

> Guide adaptasi **Mi A1 / tissot / MSM8953 (Snapdragon 625)** dari:
> - 4ntonoff — Poco F1: https://github.com/4ntonoff/Windows-11-on-ARM-device
> - n00b69 — Poco F1 / beryllium: https://github.com/n00b69/woa-beryllium/tree/main/guide
> - Renegade status: https://renegade-project.tech/en/state
> - WOA drivers: https://github.com/edk2-porting/WOA-Drivers/releases
>
> Disusun: 2026-11-27. File ini juga ringkasannya ada di `MEMORY.md` proyek.
>
> **STATUS: EKSPERIMENTAL.** Tidak ada port Windows on ARM resmi / driver
> MSM8953 untuk tissot. UEFI kita sudah masuk menu dan punya BlockIo eMMC,
> tetapi driver Windows (GPU, WiFi, touch, baterai, modem) **tidak tersedia**.
> Guide ini ditujukan untuk: masuk boot menu → partisi → apply WinPE/Windows
> → lihat sejauh mana stage berikutnya jalan. Jangan flashing permanen.

---

## 0. Langkah paling mendesak: uji image `keyfix41`

File:
```
C:\Users\Administrator\Downloads\boot-tissot-debug-keyfix41-bootmenu.img
sha256 6bc371caa7c323cfc992c379b65b34b7d04183072f3b780e455cd9a3825f527c
```
Perubahan penting: `TissotEmmcDiagDxe` **dibuang** karena `CpuDeadLoop()`-nya
membekukan SimpleInit boot menu (keyfix40). Rantai eMMC standar tetap ada:
`TissotSdccDxe` → `NonDiscoverablePciDeviceDxe` → `SdMmcPciHcDxe` → `EmmcDxe`.

Uji:
```cmd
cd C:\platform-tools
fastboot devices
fastboot boot boot-tissot-debug-keyfix41-bootmenu.img
```
**Kriteria lulus:** menu SimpleInit muncul, tombol volume atas/bawah bisa
memindahkan pilihan, tombol power/Enter bisa masuk EFI Shell, dan menu tidak
kembali ke layar diag / tidak diam beku. Belum akan ada entri Windows karena
Windows belum di-install — itu normal.

Kalau lolos, lanjut ke §2. Kalau masih beku, jangan lanjut partisi; kirim
foto menu + nomor FFS yang gagal.

**Catatan USB:** untuk muat ke GUIDED section yang sama, 3 driver USB
(`UsbHostDxe`, `XhciDxe`, `UsbKbDxe`) sengaja dibuang dari keyfix37. Jadi
**mouse/keyboard OTG tidak dipakai di UEFI**. Pakai tombol fisik
volume + power. Ini berbeda dengan guide Poco F1 yang menyarankan OTG mouse.

---

## 1. Fakta riset yang mengubah rencana (baca dulu)

| Temuan | Dampak ke Mi A1 |
|---|---|
| Renegade resmi **tidak mendukung MSM8953/SD625**; SDM660 juga `N`. Hanya MSM8998/SDM845/SM8150/dll. | Tidak ada UEFI, driver, firmware, atau `firstboot-paneltype.img` siap pakai untuk tissot. |
| WOA-Drivers release `2210.1-fix` berisi `beryllium.zip`, `cheeseburger.zip`, … | **Jangan flash driver `beryllium.zip` apa-adanya ke tissot.** Isinya terikat ACPI `QCOM8450`, Adreno 630, panel SDM845. |
| n00b69 dulu pakai OrangeFox, tapi proyek akhirnya pindah ke **modded TWRP** karena `adb shell msc` di OrangeFox bermasalah. | OrangeFox tissot yang kita punya **belum terbukti** bisa `msc`. Ada fallback di §3 tanpa `msc`. |
| 4ntonoff pakai `/dev/block/sda` (UFS Poco F1). | Tissot pakai **eMMC → `/dev/block/mmcblk0`**. Jangan meniru `sda` mentah-mentah. |
| `devcfg-beryllium_FixTS.img`, `firstboot-paneltype.img`, WOA Helper APK, `adb shell panel` | Semua **khusus beryllium**. Jangan di-flash / dipakai di tissot. |
| Poco F1 pakai 23H2; n00b69: **"DO NOT USE 24H2"** | Pakai image WinPE/Windows **23H2 build 22631**. |
| Mi A1 = eMMC, bukan UFS | Lebih lambat, tapi `parted` dan `mkfs` tetap bisa. |
| Renegade: **hindari Tiny11 / Windows strip-down**; pakai **UUP Dump** dengan `Include updates`. | Image utuh lebih stabil. Jangan pakai Tiny11 di tissot. |
| Renegade: WOA-Drivers hanya untuk **Snapdragon 835 / 845**. | Tidak ada driver pack untuk SD625. Ini bukan masalah cara pasang, tapi tidak tersedia. |
| Renegade: mass storage di UEFI lewat `UEFI Boot Menu → USB Attached SCSI (UAS) Storage`. | keyfix41 **tidak punya driver USB**, jadi jalur UAS kemungkinan tidak ada. Pakai OrangeFox `msc` / fallback adb. |
| Renegade: OOBE tanpa WiFi → `Shift+F10`, `oobe\bypassnro`. | Ini jalur yang benar untuk tissot (WiFi tidak ada driver). |

Kesimpulan: guide Poco F1 dipakai sebagai **prosedur**, bukan sebagai **biner**.

---

## 2. Bahan yang perlu disiapkan

Wajib:
- Bootloader unlock ✅ (sudah).
- `platform-tools` (ADB/fastboot): https://developer.android.com/studio/releases/platform-tools
- Recovery: `C:\Users\Administrator\Downloads\OrangeFox-R12.0-Enchanted-tissot.img`
  (sha256 untuk image UEFI di §0; sha256 OrangeFox tidak dicatat di proyek).
- `parted` statis (dari guide 4ntonoff atau https://renegade-project.tech/tools/parted.7z ;
  taruh di `/sbin/parted` di recovery). Opsional `gdisk`:
  https://renegade-project.tech/tools/gdisk.7z
- Image **WinPE ARM64** (23H2) + **`install.esd`/`install.wim` 23H2**:
  https://arkt-7.github.io/woawin#23h2l atau UUP Dump https://uupdump.net/
  (centang **Include updates** di Conversion options; pakai Release Preview
  kalau ingin stabil). Jangan Tiny11.
- Opsional DISM++ GUI: https://renegade-project.tech/tools/dism++_eng.7z
- `boot-tissot-debug-keyfix41-bootmenu.img` (UEFI kita).
- Driver pack minimal tissot yang sudah disiapkan:
  ```
  C:\Users\Administrator\WorkBuddy AI\2026-11-25-21-51-48\tissot-uefi\tools\woa-tissot\
  ```
  salinannya ada di `full\tools\woa-tissot\`.
  Pakai `04-woa\OfflineUpdater.cmd` + `tissot-minimal-INTERNAL.xml` /
  `tissot-minimal-PE.xml`. Hanya berisi driver USB Qualcomm generik + setup;
  **tidak** berisi GPU/WiFi/touch untuk tissot.
- Kabel USB, daya > 50%, dan akses PC Windows x86/x64 untuk diskpart/DISM.

Opsional tapi sangat disarankan:
- Backup partisi sensitif (`fsg`, `fsc`, `modemst1`, `modemst2`) — §3.
- Image `boot.img` Android yang sedang dipakai (untuk balik ke Android).
- boot.img auto-flasher: https://github.com/Misha803/My-Scripts/releases/tag/boot.img-Auto-Flasher
  (pasang; UEFI yang tertinggal di `boot` bisa menguras baterai saat mati).

---

## 3. Backup dulu (jangan dilewati)

Masuk recovery:
```cmd
fastboot boot OrangeFox-R12.0-Enchanted-tissot.img
```
Cek root & nama partisi:
```cmd
adb shell id
adb shell readlink -f /dev/block/bootdevice/by-name/userdata
```
Output biasanya `/dev/block/mmcblk0pXX`. `mmcblk0` = eMMC. **Bukan `sda`.**

Backup modem/EFS (jalankan dari CMD Windows, folder platform-tools):
```cmd
cmd /c "for %i in (fsg,fsc,modemst1,modemst2) do (adb shell dd if=/dev/block/bootdevice/by-name/%i of=/tmp/%i.bin & adb pull /tmp/%i.bin)"
```
Backup boot:
```cmd
adb pull /dev/block/bootdevice/by-name/boot boot.img
```
Verifikasi keempat file `.bin` + `boot.img` benar-benar ada di PC sebelum
melangkah. Simpan di tempat lain juga.

> ⚠️ Partisi berikutnya **menghapus userdata Android**. Semua foto/WA/app
> harus di-backup ke PC.

---

## 4. Partisi ESP / WIN / PE

### 4.1 Coba mass storage dulu (jalur cepat)

Ada dua jalur:

1. **Di recovery OrangeFox**
   ```cmd
   adb shell msc
   ```
2. **Di UEFI Renegade** (bukan keyfix41): boot menu → `UEFI Boot Menu` →
   `USB Attached SCSI (UAS) Storage`.

Untuk tissot: keyfix41 tidak memuat `UsbHostDxe`/`XhciDxe`, jadi jalur UAS
**kemungkinan tidak tersedia**. Mulai dari OrangeFox `msc`. OrangeFox yang
kamu pakai **tidak perlu di-mod** untuk ini: `system/bin/recovery` sudah
mendukung `mass_storage[,adb]` lewat `init.recovery.usb.rc` + configfs
`mass_storage.0`. Kalau PC muncul disk baru → lanjut §4.3. Kalau `msc` error /
perangkat tidak muncul → **jangan diulang-ulang**, pakai fallback §4.4.

Catatan isi recovery: OrangeFox sudah punya `sgdisk`, `mkfs.fat`, `mke2fs`,
`pigz`, `toybox`; **tidak punya** `parted` dan `mkfs.ntfs`. Makanya `parted`
harus di-push, dan format NTFS dilakukan dari PC lewat diskpart.

### 4.2 Buat partisi dengan parted

```cmd
adb push parted /sdcard/
adb shell
```
Di dalam `adb shell`:
```sh
cp /sdcard/parted /sbin/ && chmod 755 /sbin/parted
umount /data && umount /sdcard
parted /dev/block/mmcblk0
```
Di parted:
```text
print
```
Catat **nomor dan start value userdata** (jangan pakai angka 1611 MB dari
Poco F1; tissot beda).

**Metode A — `resizepart` (direkomendasikan Renegade, lebih aman):**
```text
resizepart <nomor userdata>
End? [<end lama>]? 30GB
mkpart esp fat32 30GB 30.5GB
mkpart pe  fat32 30.5GB 32.5GB
mkpart win ntfs  32.5GB -1MB
set <nomor esp> esp on
print
quit
```
`resizepart` mengubah ujung partisi, bukan menghapusnya. Setelah itu tetap
**Format Data** di recovery supaya Android tidak boot-loop.

**Metode B — `rm` + `mkpart` (dipakai n00b69/4ntonoff, lebih destruktif):**
```text
rm <nomor userdata>
mkpart userdata ext4 <start lama> 30GB
mkpart esp fat32 30GB 30.5GB
mkpart pe  fat32 30.5GB 32.5GB
mkpart win ntfs  32.5GB -1MB
set <nomor esp> esp on
print
quit
```
Keterangan:
- `userdata` **30 GB**, bukan 40 GB: image Windows 11 Pro di ESD kita
  berukuran ~18,8 GB uncompressed. Kalau userdata 40 GB, sisa eMMC 64 GB
  tidak cukup untuk `win`.
- `esp` 512 MB (FAT32) → bootloader Windows (sama seperti Renegade).
- `pe` 2 GB (FAT32) → WinPE. Boleh dilewat kalau install langsung dari PC
  lewat mass storage.
- `win` sisa eMMC (NTFS) → Windows, kira-kira 25 GB.
- Kalau mau 100% Windows: buat `userdata` minimal saja, tapi dualboot hilang.

Peringatan: **jangan reboot di tengah parted**, jangan jalankan semua command
sekaligus, dan jangan ulangi command yang terputus. Kalau ragu, `print` dulu,
foto, baru lanjut. Renegade: "You may permanently break your device!"

Bahan yang sudah disiapkan di PC:
- `04-woa\tools\parted` (ELF ARM 32-bit, dari guide 4ntonoff) →
  `adb push 04-woa\tools\parted /sdcard/`
- `04-woa\INSTALL_FROM_PC.cmd` → script admin yang memandu format ESP/WIN,
  apply image index 6, inject driver, bcdboot + bcdedit. Jalankan **hanya**
  kalau mass storage (OrangeFox `msc`) berhasil dan kamu sudah yakin nomor
  disk/partisinya.

### 4.3 Format (kalau `msc` jalan)

Di recovery:
```cmd
adb shell mkfs.fat -F32 -s1 /dev/block/by-name/pe  -n PETISSOT
adb shell mkfs.fat -F32 -s1 /dev/block/by-name/esp -n ESPTISSOT
adb shell mkfs.ntfs -f /dev/block/by-name/win -L WINTISSOT
```
Lalu lewat mass storage, salin ke partisi PE: `boot`, `efi`, `sources`,
`bootmgr.efi`, `dism`, driver pack, `install.esd`, tool Diskpart/DISM.

### 4.4 Fallback kalau OrangeFox `msc` tidak jalan

Format & isi PE langsung lewat adb shell (tidak butuh mass storage):
```cmd
adb shell "mkdir -p /mnt/pe && mount /dev/block/by-name/pe /mnt/pe"
adb push boot efi sources bootmgr.efi dism /mnt/pe/
adb push drivers install.esd /mnt/pe/
adb push C:\path\to\OfflineUpdater.cmd C:\path\to\tissot-minimal-PE.xml /mnt/pe/
adb shell sync
adb shell umount /mnt/pe
```
>NB: `adb push` beberapa sumber sekaligus tidak selalu diterima semua
> recovery; kalau error, push satu per satu.

### 4.5 Hasil aktual tissot ini (27 Nov 2026)

Tabel asli: 62,5 GB, GPT hanya **52 entry**, `userdata` = partisi **49**
(17.113–62.537 MB). Yang sudah dikerjakan di device:

| Partisi | Nomor | Rentang | Ukuran | Format |
|---|---|---|---|---|
| userdata | 49 | 16321–28610 MiB | 12,0 GiB | ext4 (diformat ulang) |
| esp | 52 | 58593281–59596799 s | 490 MiB | FAT32 `ESPTISSOT`, type EF00 |
| pe | 51 | 59596800–63692799 s | 2000 MiB | FAT32 `PETISSOT` |
| win | 53 | 63692800–122142686 s | 27,9 GiB | NTFS (dari PC) |

Catatan penting:
- GPT 52 entry **tidak cukup** untuk partisi ke-53. Harus
  `sgdisk --resize-table 128` (backup GPT dulu).
- `parted mkpart ... -1MiB` gagal (dibaca sebagai option). Pakai end sector
  eksplisit; jangan lewat `last usable sector` (122142686).
- `adb shell msc` **tidak ada** di OrangeFox ini. Pakai recovery mod:
  `OrangeFox-R12.0-Enchanted-tissot-msc.img` (parted + `/sbin/msc`),
  sha256 `4c43e8d9b44763690acd7d398d0f5f64686efacd5487166d1d2175e3e0c50f5a`.
  `msc` harus menghapus symlink `configs/b.1/f1`/`f2` lama sebelum
  meng-link `mass_storage.0`; kalau tidak, UDC tetap membawa ADB/MTP dan
  PC tidak melihat disk.
- Backup: `04-woa/backup-tissot-20261127/` (fsc, fsg, modemst1, modemst2,
  boot.img, gpt-tissot-backup.bin). **Jangan hapus.**

---

## 5. Boot WinPE lewat UEFI

```cmd
fastboot boot boot-tissot-debug-keyfix41-bootmenu.img
```
Di menu SimpleInit:
1. Pilih **EFI Shell** atau entri `PE` / `Windows Boot Manager` bila tampil.
2. Kalau UEFI tidak menemukan `bootmgr.efi`, cek di shell:
   ```text
   fs0:
   ls
   bootmgr.efi
   ```
   Nama `fsX:` bisa beda; coba `fs1:`, `fs2:`.

Kalau WinPE tidak boot sama sekali: kemungkinan besar build ARM64 WinPE
atau partisi FAT32 tidak sesuai (`-s1` penting). Ulangi §4.3/§4.4.

---

## 6. Install Windows di WinPE

### 6.1 Diskpart — **HANYA assign letter, jangan create/delete/format**

> ⚠️ Guide Poco F1 mengingatkan: salah perintah di diskpart bisa merusak
> seluruh storage dan butuh EDL. Di sini kita **tidak** create partisi.

```cmd
diskpart
list volume
select volume <nomor WINTISSOT>
assign letter X
select volume <nomor ESPTISSOT>
assign letter Y
exit
```

### 6.2 Apply image (CLI, paling bisa diprediksi)

```cmd
dism /get-imageinfo /ImageFile:install.esd
dism /apply-image /ImageFile:install.esd /index:<index Windows 11 Pro> /ApplyDir:X:\
```
Bisa juga pakai GUI DISM seperti 4ntonoff: *File → Apply Image*, pilih ISO,
tujuan `X:\`, centang Add boot + Format, lalu *Drivers → Add*.

Index 6 dipakai contoh di guide beryllium, tapi **cek sendiri** dengan
`get-imageinfo`; jangan pakai 6 kalau image kamu beda.

### 6.3 Driver minimal tissot

Salin `boot.img` Android (yang sudah di-root bila tersedia) ke `X:\boot.img`.
Lalu jalankan dari driver pack:
```cmd
04-woa\OfflineUpdater.cmd
```
Script otomatis mendeteksi volume `WINTISSOT`; kalau gagal, ketik manual
`X:`. Manifest yang dipakai: `tissot-minimal-INTERNAL.xml` (atau `-PE.xml`
untuk WinPE). Directory driver lengkap ada di `tools\woa-tissot`.

Alternatif resmi Renegade (umum untuk Qualcomm, terutama SDM845) — jalankan
dari folder driver pack yang sudah diekstrak:
```cmd
dism /Image:X: /Add-Driver /Driver:<path ke folder driver> /Recurse
```
`DriverUpdater` dengan `.txt` definition resminya hanya untuk SM8150; untuk
tissot kita memakai `OfflineUpdater.cmd` + XML yang sudah disiapkan.

**Jangan** memakai `beryllium.zip` / `tissot-minimal` + `QC845` bersamaan.
Renegade juga mengingatkan: unduh **zip dari halaman Releases**, jangan
"Source code" — source code menghasilkan driver zip yang rusak.

### 6.4 Bootloader Windows

```cmd
bcdboot X:\Windows /s Y: /f UEFI
bcdedit /store Y:\EFI\Microsoft\BOOT\BCD /set "{default}" testsigning on
bcdedit /store Y:\EFI\Microsoft\BOOT\BCD /set "{default}" nointegritychecks on
bcdedit /store Y:\EFI\Microsoft\BOOT\BCD /set "{default}" recoveryenabled no
bcdedit /store Y:\EFI\Microsoft\BOOT\BCD /set "{default}" bootstatuspolicy IgnoreAllFailures
mountvol Y: /d
```
Kalau `bcdboot` gagal copy file, assign huruf baru ke ESP di diskpart lalu
ganti `Y:` pada semua perintah di atas.

Matikan:
```cmd
shutdown -s -t 0
```

---

## 7. Boot Windows pertama kali

```cmd
fastboot boot boot-tissot-debug-keyfix41-bootmenu.img
```
Pilih **Windows Boot Manager** di menu SimpleInit.

- Pakai tombol fisik (volume + power), bukan mouse OTG.
- Kalau belum ada entri Windows tapi `Y:\EFI\Microsoft\BOOT\BCD` sudah ada,
  kemungkinan UEFI BDS belum meng-enum ESP; cek lewat EFI Shell `fsX:\EFI\Microsoft\BOOT\BCD`.
- Jangan colok kabel USB saat first boot bila tidak diperlukan (guide beryllium
  memperingatkan USB saat OOBE bisa bikin crash).

Setup OOBE tanpa akun (WiFi tidak ada driver di tissot):

1. Klik *I don't have internet* → *Continue with limited setup*.
2. Kalau tombol Next abu-abu / tidak ada tombol itu: tekan **Shift+F10**,
   lalu ketik:
   ```cmd
   oobe\bypassnro
   ```
   kalau gagal:
   ```cmd
   cd oobe
   bypassnro.cmd
   ```
   Perangkat akan restart, lalu tombol *I don't have internet* tersedia.

Ini adalah metode resmi Renegade untuk "Oops, you've lost internet connection".

---

## 8. Dual boot Android ↔ Windows

Tidak ada WOA Helper APK untuk tissot. Caranya:

- **Ke Android:** `fastboot boot boot.img` (image Android yang dibackup), atau
  `reboot system` dari UEFI bila LK mengizinkan.
- **Ke Windows:** `fastboot boot boot-tissot-debug-keyfix41-bootmenu.img`,
  lalu pilih Windows Boot Manager.

Kalau Android ROM diganti, backup ulang `boot.img` dan simpan di `X:\boot.img`.

---

## 9. Setelah Windows jalan (tweak dari guide beryllium)

- **USB host mode:** hanya relevan kalau driver USB tissot someday ada.
  ⚠️ Jangan pakai powered USB hub — bisa merusak perangkat permanen.
  Tool: https://github.com/Misha803/My-Scripts/releases/tag/USB-Host-Mode-Control
- **Keyboard melayang** (jalankan **di perangkat**, bukan PC):
  ```cmd
  reg delete HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Scaling /v MonitorSize
  ```
  lalu reboot.
- **Office:** https://gravesoft.dev/office_c2r_links → pilih **Online x64**.
- **Aktivasi:** https://github.com/massgravel/Microsoft-Activation-Scripts
- Daftar app ARM: https://armrepo.ver.lt/ · https://windowsonarm.org/

### 9.1 Debugging Windows (dari halaman Renegade Developers)

Kalau Windows boot gagal dan perlu log kernel, siapkan **WinDbg Preview**
https://apps.microsoft.com/store/detail/windbg-preview/9PGJGD53TN86 , lalu di
BCD (jalankan di Windows atau dari WinPE dengan `bcdedit /store`):
```cmd
bcdedit /store BCD /set "{default}" bootstatuspolicy IgnoreAllFailures
bcdedit /store BCD /set "{default}" recoveryenabled no
bcdedit /store BCD /set "{default}" debug on
bcdedit /store BCD /dbgsettings net HOSTIP:169.254.255.255 PORT:50000 KEY:1.2.3.4 NODHCP
```
`HOSTIP` harus diganti dengan IP PC yang menjalankan WinDbg. Di WinDbg:
*Start Debugging → Attach to kernel*, Port `50000`, Key `1.2.3.4`.

Untuk driver tracing:
```cmd
bp ACPI!DriverEntry;g;g
!wmitrace.start whatever -kd
!wmitrace.searchpath C:\path\to\tmf\files
!wmitrace.enable whatever EF49A24A-40CD-46D0-8A8A-3623B7A18969 -level 0xFF
!wmitrace.enable whatever CE0458F5-EE40-403A-AF35-A3E7FACC2BD0 -level 0xFF
g
```
TMF: https://github.com/edk2-porting/WOA-Drivers-debug

Catatan tissot: KDNET butuh jaringan yang jalan di Windows; karena driver
WiFi/MSM8953 belum ada, ini baru berguna kalau someday ada Ethernet/USB
network driver. Simpan dulu sebagai referensi.

---

## 10. Status hardware yang realistis di tissot

Berdasarkan Renegade + fakta bahwa driver beryllium terikat SDM845:

| Fungsi | Harapan |
|---|---|
| Boot UEFI → menu | ✅ (keyfix38/39/40/41) |
| eMMC BlockIo di UEFI | ✅ ada (kotak putih diag), tapi write belum diuji |
| Boot WinPE / Windows | ⚠️ experimental |
| Display / GPU | ⚠️ kemungkinan besar gagal (Adreno 506 tidak ada driver WOA) |
| Touchscreen FT5435 | ⚠️ UEFI gagal; Windows tidak ada driver |
| WiFi / Bluetooth | ⚠️ tidak ada driver MSM8953 |
| Baterai / charging | ⚠️ tidak ada driver |
| LTE / SMS | ⚠️ tidak ada driver |
| USB | ❌ di keyfix41 sengaja dibuang |
| Audio / kamera | ⚠️ tidak ada driver |

Jadi target realistis hari ini: **menu + partisi + apply image**, bukan
"Windows sehari-hari". Kalau Windows mau boot tapi layar mati, itu bukan bug
partisi — itu driver GPU.

---

## 11. Troubleshooting cepat

| Gejala | Aksi |
|---|---|
| `fastboot boot` balik ke fastboot | Cek sha256 image; jangan flash permanen; pakai `fastboot boot`. |
| Menu beku di kotak diag | Itu keyfix39/40. Pakai keyfix41. |
| `msc` OrangeFox error | Pakai fallback §4.4 (mount + adb push). |
| `dism` Error 87 | Jalankan `dism /get-imageinfo`, ganti `/index:`. |
| `bcdboot` gagal copy | Assign huruf ESP baru, ganti `Y:`. |
| Tidak ada entri Windows | Cek `fsX:\EFI\Microsoft\BOOT\BCD` dari EFI Shell. |
| Windows crash saat OOBE | Cabut USB, ulangi; `Shift+F10` → `oobe\bypassnro`. |
| OOBE Next abu-abu (no WiFi) | `Shift+F10` → `oobe\bypassnro` (§7). |
| Ragu salah partisi | Jangan lanjut. `print` di parted, foto, bandingkan. |
| Error/aneh di tengah install | Jangan ulangi command yang terputus; cek https://renegade-project.tech/en/Troubleshooting . |
| eMMC tidak terbaca di Windows | Drive bisa jadi read-only di UEFI; cek ulang BlockIo. |
| Butuh kembali ke Android darurat | `fastboot boot boot.img`; EDL hanya last resort. |

---

## 12. Referensi / sumber riset (diakses 2026-11-27)

- https://github.com/4ntonoff/Windows-11-on-ARM-device — parted, mkfs, DISM GUI, devcfg, dualboot.
- https://raw.githubusercontent.com/n00b69/woa-beryllium/main/guide/1-partition.md — backup fsc/fsg/modemst, panel check, parted.
- https://raw.githubusercontent.com/n00b69/woa-beryllium/main/guide/2-root.md — Magisk patched boot.img.
- https://raw.githubusercontent.com/n00b69/woa-beryllium/main/guide/3-install.md — msc, diskpart, dism, bcdboot, bcdedit, firstboot.
- https://raw.githubusercontent.com/n00b69/woa-beryllium/main/guide/4-dualboot.md — WOA Helper (beryllium only).
- https://raw.githubusercontent.com/n00b69/woa-beryllium/main/guide/materials.md — USB host, auto-flasher, Office, activation, reg tweak.
- https://raw.githubusercontent.com/n00b69/woa-beryllium/main/guide/status.md — status hardware beryllium.
- https://renegade-project.tech/en/state — daftar SoC/device resmi; MSM8953 tidak ada.
- https://renegade-project.tech/en/install — resizepart, UAS mass storage,
  UUP Dump/Tiny11 warning, WOA-Drivers hanya 835/845, dism /Add-Driver,
  bcdedit + bootstatuspolicy, bypassnro, modem backup/restore.
- https://renegade-project.tech/en/developers/windows — KDNET/WinDbg,
  bcdedit debug settings, wmitrace/TMF.
- https://github.com/edk2-porting/WOA-Drivers/releases — `2210.1-fix`, beryllium.zip dll.
- https://arkt-7.github.io/woawin#23h2l — image Windows ARM 23H2.
- Pencarian web tambahan: tidak ditemukan guide Windows-on-ARM khusus
  Xiaomi Mi A1 / tissot / MSM8953. Ini guide adaptasi pertama di proyek ini.
