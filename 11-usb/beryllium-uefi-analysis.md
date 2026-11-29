# Bongkar `beryllium-uefi-tianma.img`

Sumber: `C:\Users\Administrator\Downloads\beryllium-uefi-tianma.img`
sha256 `7f4fed910ad8fa5ac4044694067605d38ad8b27ecd0e93c5a48bb9649bc32343`
ukuran 6.526.976 B.

## Kesimpulan cepat
**Image ini firmware SDM845 / Poco F1, bukan tissot.** Boot di tissot
msa crash di DXE dengan `Reset Arch Protocol not present!!` +
`Real Time Clock Arch Protocol not present!!`. Jangan dipakai di tissot.
Yang kamu lihat di screenshot **bukan** image `keyfix57` kita.

## Bukti CONFIRMED

### 1. Header boot.img
- Android boot image v1, page `0x800`, kernel `0x638107`, ramdisk 1 B.
- payload = gzip FD `0x700000` + DTB trailer 475.311 B.

### 2. DTB di dalam image = beryllium
- `model = Xiaomi Technologies, Inc. Beryllium MP v2.1`
- `compatible = qcom,sdm845-mtp | qcom,sdm845 | qcom,mtp`
- `qcom,msm-id = 0x141 0x20001`
- sha256 DTB `5d37576ca670973e25a7a6f2752b745325037880f9d6a94f5ee671b2817acf4d`

DTB tissot kita:
- `model = Qualcomm Technologies, Inc. MSM8953 + PMI8950 QRD SKU3`
- `compatible = qcom,msm8953-qrd-sku3 | qcom,msm8953-qrd | qcom,msm8953 | qcom,qrd`
- `qcom,msm-id = 0x125 0x0`
- sha256 `a5ec5caf50c1a4e9af22dad900c1f8b63cbbf4c27232dcf6bf02e191bfbedd5c`

SoC beda (SDM845 vs MSM8953). PMIC, clock, SPMI, GPIO, dan alamat register
juga beda.

### 3. Isi FV
- 83 FFS (image kita punya ~60).
- Ada stack USB UEFI lengkap: `XhciPciEmulation`, `XhciDxe`, `UsbPwrCtrlDxe`,
  `UsbfnDwc3Dxe`, `UsbKbDxe`, `UsbConfigDxe`, `UsbInitDxe`, `UsbDeviceDxe`,
  `UFSDxe`, `UsbMsdDxe`, `UsbBusDxe`, `UsbMouseDxe`, `UsbMassStorageDxe`.
- Ada driver Qualcomm SDM845: `DALSys`, `ChipInfo`, `PlatformInfoDxeDriver`,
  `HALIOMMU`, `NpaDxe`, `RpmhDxe`, `PdcDxe`, `ClockDxe`, `SPMI`, `PmicDxe`,
  `SMemDxe`, `CmdDbDxe`, `ULogDxe`.
- `ResetSystemRuntimeDxe` dan `RealTimeClock` **ada** di FV, jadi bukan FFS hilang.

### 4. DEPEX driver yang bikin ASSERT
- `ResetSystemRuntimeDxe` → `gEfiPcdProtocolGuid` saja.
- `RealTimeClock` → `gEfiPcdProtocolGuid` AND `gEfiVariableArchProtocolGuid`.
- `PcdDxe` dan `VariableRuntimeDxe` ada di FV/Apriori.

Jadi secara struktural dependency terpenuhi. Kegagalan install protocol
**INFERRED** karena `ResetSystemLib` / RTC lib platform SDM845 tidak bisa
berjalan dengan hardware + DTB MSM8953 (entries gagal, protocol tak terpasang),
lalu `DxeMain.c:552` melakukan ASSERT.

### 5. Screenshot
- Teks: `Reset Arch Protocol not present!!`, `Real Time Clock Arch Protocol not present!!`
- `ASSERT_EFI_ERROR (Status = Not Found) ... DxeMain.c(552)`
- `Synchronous Exception at 0x8005798`, backtrace di `DxeCore.dll`.
- Path debug: `/home/aliao/edk2-msm/out/workspace/build/tissot/...` — ini
  environment build firmware beryllium, bukan workspace kita.

## DSDT beryllium (untuk referensi, bukan disalin)
Ukuran `0x3ec0e`. Berisi:
- `URS0` dengan `_HID` `QCOM0304` / `QCOM0305` (role-switch USB).
- `QCOM02D0` (Type-C/PD switch).
- `NTTS3667` (touch Novatek).
- Tidak ada `PNP0D10`, `PNP0D15`, `QCOM0597`, `FTTS8719`.

Ini cocok dengan driver beryllium `QcXhciFilter850.inf`, tapi **tidak** cocok
dengan tissot: DTB kita tidak punya node URS0 / NTTS3667, dan IC touch tissot
adalah FT5435.

## Apa yang bisa dipakai
- **Tidak ada biner yang bisa dipindah langsung.** Semua driver DXE di image
  ini terikat ke DTB/PMIC SDM845.
- Yang bisa dijadikan referensi: pola `URS0` + `QCOM0304/0305` untuk USB,
  dan urutan driver USB UEFI. Itu sudah kita capai lewat `TissotUsbDxe` +
  `XhciDxe` + `UsbKbDxe` di image sendiri.
- Untuk Windows, jalur kita tetap `ACPI\PNP0D10` → `usbxhci.inf`, seperti di
  `keyfix57`.

## Tindakan
1. Jangan boot image beryllium lagi di tissot.
2. Uji `11-usb/boot-tissot-debug-keyfix57-usb-acpi.img` (image kita).
3. Kalau crash dengan teks yang sama, baru kirim screenshot itu — berarti
   masalah di image kita dan saya perbaiki DEPEX/Apriorinya.
4. Touch tetap menyusul; cari driver FT5435, bukan NTTS3667/FTTS8719.

## File hasil bongkar
- `11-usb/beryllium-fd.bin` — FD 7 MB hasil gzip
- `11-usb/beryllium-fv.bin` — FV dalam (~32 MB)
- `11-usb/beryllium-DSDT.aml` + `APIC/FACP/GTDT/IORT/PPTT/DBG2`
- `11-usb/inspect_beryllium_img.py` — script pembongkar
