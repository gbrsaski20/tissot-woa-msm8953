HANDOFF — OTG + Touch, Xiaomi Mi A1 (tissot)

Dokumen ini self-contained. Kamu tidak melihat percakapan sebelumnya. Pembaca: agen yang bisa membaca/mengubah file di PC user dan menjalankan perintah.

0. Cara memakai dokumen ini
Baca bagian 1 (aturan) dan 2 (fakta) sampai habis SEBELUM menyentuh file apa pun.
Kerjakan bagian 4 berurutan. Berhenti di setiap titik "BERHENTI" dan lapor ke user.
Pisahkan selalu: TERVERIFIKASI (sudah diukur) vs ASUMSI (belum terbukti). Jangan mengubah asumsi jadi fakta di laporanmu.
1. Aturan keras (tidak boleh dilanggar)
Jangan fastboot flash. Hanya fastboot boot <img>, dan hanya setelah user mengonfirmasi di chat bahwa HP terhubung dan siap. Jangan menjalankan fastboot sendirian.
Jangan ubah GPT/partisi. Layout final: p51 pe FAT32 @ LBA 59596800 (2000 MiB); p52 esp FAT32 @ LBA 58593281 (489 MiB); p53 win NTFS @ LBA 63692800; disk GUID 98101b32-bbe2-4bf2-a06e-2bb33d000c20.
Jangan hapus/ubah 04-woa/backup-tissot-20261127/.
Tulis ke eMMC dari UEFI hanya di atas WRITE_FLOOR_LBA 58593281.
Semua kompilasi dari PowerShell, bukan bash MSYS2.
Jangan kirim/boot image yang belum lolos verifikasi (bagian 3). Jangan timpa image lama; beri nama baru (keyfix53, dst.) dan catat SHA256.
Tidak ada serial console. Semua hasil uji harus digambar ke layar lewat EFI_GRAPHICS_OUTPUT_PROTOCOL->Blt (pola: TissotDiagDraw di TissotKeyDxe.c).
Jangan menambal FFS di image jadi untuk driver BARU (FVMAIN penuh). Tambah INF ke tissot.fdf.inc + tissot.dsc, lalu build penuh.
Jangan pakai MSG_EMMC_DP (0x1D) (-> 0xc000000d); pakai VenHw. Untuk touch pakai AbsolutePointer, bukan SimplePointer. mountvol \\?\Volume{GUID-GPT}\ tidak bekerja; pakai diskpart.
Di MSYS2: export MSYS_NO_PATHCONV=1 untuk adb pull/push.
2. Fakta (diverifikasi pada 2026-11-28 dari file yang diunggah)
2.1 Image
File	SHA256	FFS di FvMain
boot-tissot-debug-keyfix28-tapenter.img	6a50f7cd66455612b20bb0d66cbbf3630066f2c4236fde6911e563f0072aeb53	53
boot-tissot-debug-keyfix52-venhw.img	78266d34a2fe213b68ac069dfff0fce9db0807aa8353ad623e681e489ddc555f	56 (+TissotEmmcDxe)
Struktur: header Android (page 2048, ramdisk 1 byte) -> kernel = gzip -> payload 0x2000090 (0x90 byte header + FD 32 MB) -> compact FV -> FFS FV_IMAGE berisi LZMA -> FvMain.
Keduanya lolos pemeriksaan struktur (verify_image.py): checksum FV header, LZMA, 0 FFS bad.
Modul TissotKeyDxe (FFS 8f6b2d41-0c7e-4a35-9d18-5f2a6b1c0e77, PE 20480 B) IDENTIK byte-per-byte di keyfix28 dan keyfix52 (SHA256 cd65d51823cce78eee5a8c60361e98057a12c61a5132b04124efe9cf4760235c). Jadi uji touch di salah satunya memberi hasil yang sama.
Driver USB di image: hanya UsbBusDxe, UsbMouseDxe, UsbMassStorageDxe. TIDAK ADA XhciDxe, UsbKbDxe, driver DWC3 UEFI. (String "dwc3" di image berasal dari blob Linux tertanam, bukan driver UEFI.)
2.2 Touch (TissotKeyDxe.c)
Poll timer 20 ms (POLL_PERIOD_100NS 200000). TissotDiagDraw berhenti saat PollTicks >= 50 => indikator layar hanya tampil ~1 detik setelah driver dimuat. (Kemungkinan alasan uji lama "belum pernah diuji dengan benar" — ini DUGAAN, bukan terbukti.)
Blok diagnostik di baris y=80 (28x28 px): x=0 warna probe I2C (merah=0x38 ACK, hijau=0x40, biru=tidak ada); x=36 putih bila TouchState.ActiveButtons != 0 (state yang dipublikasikan ke GUI); x=72 putih bila TD_STATUS > 0; x=108 putih bila chip ID 0xA3 == 0x54.
Konstanta 36/72/108/80/28 ada di biner PE => kode indikator ada. Kecocokan PE vs source belum dibuktikan (tidak ada kompiler AArch64 saat itu).
Hasil uji touch di HP: BELUM ADA. User yang mengujinya.
2.3 OTG — alamat dari tissot.dtb (dibaca dengan parser FDT independen, cocok dengan HANDOFF lama)
dwc3@7000000: reg 0x07000000 size 0xC8D0; ssusb wrapper reg 0x07000000 size 0xFC000 + 0x7E000/0x400.
qusb@79000: reg 0x00079000 size 0x180 (+ 0x01841030, 0x0193F044, 0x0193F020, masing-masing 4 B).
dwc3 usb-phy = <qusb@79000, usb_nop_phy> => USB2 saja; QMP SS PHY (0x78000) TIDAK dipakai.
qcom,qusb-phy-init-seq (value@offset): F8@80 B3@84 83@88 C0@8C 14@9C 30@08 79@0C 21@10 00@90 9F@1C 00@18.
PHY butuh supply vdd, vdda18, vdda33; dwc3 butuh vbus_dwc3-supply; clock: core, iface, utmi, sleep, xo, cfg_ahb.
Register DWC3 (Linux core.h): GCTL 0xC110 (CORESOFTRESET bit11, PRTCAPDIR bits13:12, host=1), GSNPSID 0xC120, GUSB2PHYCFG0 0xC200 (SUSPHY bit6, PHYSOFTRST bit31), DCTL 0xC704 (CSFTRST bit30).
2.4 Struktur build (dari file yang dikirim)
tissot.dsc -> !include Platform/Qualcomm/msm8953/msm8953.dsc; FDF = Platform/Qualcomm/msm8953/msm8953.fdf, yang !include $(DEVICE_DXE_FV_COMPONENTS) = Platform/Xiaomi/msm8953/tissot.fdf.inc.
tissot.fdf.inc saat ini memuat: dtb FFS, TissotKeyDxe, TissotSdccDxe, NonDiscoverablePciDeviceDxe, SdMmcPciHcDxe, EmmcDxe, TissotEmmcDiagDxe. TissotEmmcDxe (b7a41e2c-5d93-4c18-9f06-3a8e2d7c1b50) TIDAK ada di FDF — ia disisipkan ke image oleh build_keyfix51.py (menukar FFS di FvMain). Jadi build FDF murni TIDAK sama dengan keyfix52. Periksa dulu bagaimana pipeline mengatasinya.
Pola driver yang terbukti jalan: TissotSdccDxe.c memanggil RegisterNonDiscoverableMmioDevice(NonDiscoverableDeviceTypeSdhci, ...NonCoherent, NULL, NULL, 1, base, size); clock/regulator/pinmux dibiarkan seperti yang diprogram LK.
Tree sebenarnya: full/work/edk2-msm/; upstream: Common/edk2/.
3. Verifikasi image sebelum dikirim (wajib)

Gunakan verify_image.py (disertakan; ditulis ulang karena verify_kf51.py tidak tersedia saat itu) DAN verify_kf51.py bila ada di 09-emmcdrv/tissot-emmc-driver/. Syarat lolos: magic ANDROID!; payload tepat 0x2000090; checksum FV header compact dan FvMain = 0; LZMA terbuka; semua checksum header FFS = 0; PE TissotKeyDxe machine 0xAA64; jumlah FFS sesuai harapan; LZMA muat di budget; modul yang tidak boleh berubah tetap identik (bandingkan SHA256 PE-nya). Verifikasi struktur BUKAN bukti image akan boot. Katakan itu di laporanmu.

4. Pekerjaan (berurutan)
TUGAS 1 — Touch (user menguji di HP; kamu menyiapkan)

1.1 Pastikan 01-source/TissotKeyDxe.c yang ada di tree == versi yang dibahas (ada blok ActiveButtons di y=80). Kalau berbeda, laporkan diff, jangan ubah. 1.2 Bangun/ambil image keyfix28 apa adanya dan jalankan verifikasi bagian 3. SIAPKAN, jangan boot sendiri. 1.3 BERHENTI. Minta user menjalankan fastboot boot boot-tissot-debug-keyfix28-tapenter.img, menyentuh layar dan menahan jari SEJAK logo muncul (jendela ~1 detik), lalu melaporkan warna 4 blok di y=80. Tafsir: (36,80) putih => touch selesai, JANGAN sentuh I2C lagi. (72,80) putih tapi (36,80) hitam => masalah di penerusan state ke GUI. (108,80) putih => chip ID 0x54 terbaca. 1.4 Hanya jika jendela 1 detik menyulitkan user dan user setuju: buat varian dengan batas PollTicks >= 50 dinaikkan (mis. 3000 = 60 s). Catatan source: diagnostik sengaja dibatasi karena Blt terus-menerus membuat LVGL mencatat "modifying dirty areas in render". Beri nama image baru, verifikasi, laporkan.

TUGAS 2 — OTG (host USB)

Draf ada di TissotUsbDxe/ (TissotUsbDxe.c, .inf, tissot.fdf.inc.add, tissot.dsc.add, NOTES-OTG.md). Draf BELUM pernah dikompilasi di tree asli dan BELUM diuji di HP. Hanya lolos gcc -fsyntax-only dengan header stub. 2.1 Salin ke Platform/Xiaomi/msm8953/TissotUsbDxe/. Bandingkan dengan TissotSdccDxe.inf ([Packages], [LibraryClasses], [Depex]) dan sesuaikan ejaannya. 2.2 Cek terhadap header ASLI di Common/edk2/: signature RegisterNonDiscoverableMmioDevice, enum NonDiscoverableDeviceTypeXhci, gDS->AddMemorySpace/SetMemorySpaceAttributes, nama library (DxeServicesTableLib, IoLib). Perbaiki yang berbeda dan LAPORKAN daftar perbaikannya. 2.3 Cek PlatformMemoryMapLib (Platform/Xiaomi/msm8953/Library/tissot/PlatformMemoryMapLib): apakah 0x07000000 dan 0x00079000 sudah dipetakan sebagai device memory? Draf memanggil AddMemorySpace + SetMemorySpaceAttributes sendiri; kalau sudah dipetakan, status error dari AddMemorySpace tidak berbahaya. 2.4 Tambahkan baris dari tissot.fdf.inc.add ke tissot.fdf.inc dan tissot.dsc.add ke tissot.dsc. Pastikan XhciDxe dan UsbKbDxe ikut terbuild (UsbBus/UsbMouse/UsbMassStorage sudah ada di image). 2.5 Selesaikan masalah TissotEmmcDxe (bagian 2.4) supaya image baru tidak kehilangan driver eMMC: pakai FDF resmi bila pipeline sudah mengaturnya, atau terapkan langkah penyisipan seperti build_keyfix51.py SETELAH full build. Jangan menebak; baca pipeline yang ada. 2.6 Build penuh dari PowerShell. Kalau gagal, kirim pesan error APA ADANYA ke user. 2.7 Verifikasi image (bagian 3). Pastikan XhciDxe dan UsbKbDxe benar-benar muncul di daftar FFS. 2.8 BERHENTI. Minta user mengonfirmasi dan menjalankan fastboot boot dengan hub USB bertenaga + kabel OTG. Perhatikan: begitu driver jalan, controller masuk host mode sehingga koneksi fastboot ke PC PUTUS (normal). 2.9 Baca hasil dari layar (baris y=130, blok 28 px, pitch 36, putih = lulus): 0 GSNPSID[31:16]==0x5533 | 1 core reset selesai | 2 PRTCAPDIR=host | 3 HCIVERSION masuk akal (0x0090..0x0120) 4 USBSTS.HCH==0 | 5 >=1 USB_IO | 6 >=2 USB_IO (hub+device) | 7 PHY 0x38 bit5. Baris bit 8x8 (MSB kiri): y=202 GSNPSID, 214 GCTL, 226 cap(HCIVERSION:CAPLENGTH), 238 USBSTS, 250 PHY[0xB4,0x38,0x1C,0x18]. - 0..2 putih, 3 gelap -> core tidak merespons sebagai xHCI (MMIO/clock bermasalah) - 3,4 putih, 5 gelap -> xHCI hidup tapi tidak ada device: curigai VBUS / kabel OTG / hub - 5,6 putih -> UsbBus melihat hub+device; UsbKbDxe seharusnya mengikat keyboard Kalau xHCI sudah benar dan hanya VBUS yang kurang -> lanjut TUGAS 3.

TUGAS 3 — VBUS (hanya jika Tugas 2 menunjukkan xHCI benar)

PMI8940 lewat SPMI/SMB charger. Baca dulu DTB (02-scripts/fdt_props.py full/tissot.dtb "smb|spmi|pmi8940|vbus") sebelum menulis apa pun. Jangan menebak register; kalau tidak ada bukti dari DTB atau hasil uji, laporkan bahwa datanya kurang.

5. Asumsi yang BELUM terbukti (jangan dianggap fakta)
Clock GCC dan regulator PHY (vdd/vdda18/vdda33) masih menyala dari LK karena fastboot memakai USB.
Register status PLL PHY: dokumen lama bilang 0x1C bit0; ingatan penulis draf bilang 0x38 bit5 (downstream msm-qusb-phy, POWERDOWN di 0xB4). Keduanya hanya ditampilkan di layar, bukan gerbang. Tugasmu: cari di source/DTB mana yang benar, jangan menebak.
Wrapper Qualcomm QSCRATCH (0x07000000+0xF8800) tidak diprogram; mungkin perlu.
Hub bertenaga belum tentu cukup tanpa VBUS dari host (sebagian hub self-powered butuh VBUS upstream).
Window MMIO 0xC8D0 yang dikirim ke XhciDxe mencakup register global DWC3 — belum diuji.
Penyebab uji touch lama "tidak valid" = indikator hanya 1 detik — dugaan, belum terbukti.
6. Format laporan ke user (setiap titik BERHENTI)
Yang kamu ubah (path file + ringkasan diff), dan yang TIDAK kamu ubah.
Output verifikasi image (lengkap) + SHA256 image baru.
Daftar hal TERVERIFIKASI vs ASUMSI.
Satu perintah fastboot yang user harus jalankan, dan persis apa yang harus diamati di layar.
Kalau tidak yakin, katakan tidak yakin. Jangan mengarang hasil, alamat register, atau SHA256.
7. Jalur penting

CLAUDE.md, HANDOFF-OTG-TOUCH.md, MEMORY.md (§6, §12, §13, §33, §34) | 01-source/TissotKeyDxe.c | 07-sdcc/TissotSdccDxe.c | 07-sdcc/tissot.fdf.inc, tissot.dsc | full/tissot.dtb | full/work/edk2-msm/ | 09-emmcdrv/tissot-emmc-driver/build_keyfix51.py, verify_kf51.py | 02-scripts/fdt_props.py
