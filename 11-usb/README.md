# TISSOT — USB OTG round 3 (Windows side)

Status: **built and locally verified, not yet tested on device**.
Device was not connected (`adb devices` and `fastboot devices` empty) at build time.

## What changed

- `boot-tissot-debug-keyfix57-usb-acpi.img`
  - sha256 `e52a16042231b6a7f1002c17c80744822d9003589a20d1d014820f7855e7fd41`
  - based on `boot-tissot-debug-keyfix55-dsdt-qcom24bf.img` (the image that
    reached the Windows 11 desktop).
  - DSDT gains `Scope(\_SB_) { Device(USB0) { _HID/_CID = "PNP0D10",
    _UID = 0, _CCA = 0, _CRS = Memory32Fixed(0x07000000, 0xC8D0) +
    GICC IRQ 140, _STA = 15 } }`.
  - Inbox ARM64 `usbxhci.inf` binds `ACPI\PNP0D10` to `USBXHCI.SYS`, so no
    Qualcomm driver is needed for the first trial.
  - CPU/SDC1/EMMC AML, every other FFS, and the DTB are byte-identical.
  - `verify_image_generic.py`: ALL CHECKS PASSED.

- `driverpack/` — minimal DriverUpdater pack copied from beryllium, USB only:
  - `qcusbc850` (Type-C/PD switch), `QcXhciFilter850` (xHCI lower filter),
    `usbdefaults`, `UsbNcmFn`; ARM64 DriverUpdater only.
  - `definitions/Desktop/ARM64/{Internal,PE}/tissot-usb.xml`
  - `OfflineUpdater.cmd` auto-detects volume label `WINTISSOT`.
  - `SHA256SUMS.txt` for every file.
  - Use only if the inbox xHCI driver is not enough. These are SDM845-era
    binaries; binding to MSM8953 is **not confirmed**.

- `USB_Mode_Control_V9.4.exe` + `decompiled/` — evidence only, not a fix.
  Confirmed mechanism: `HKLM\SYSTEM\CurrentControlSet\Enum\<DeviceID>\Device Parameters`,
  value `RoleSwitchMode` REG_DWORD, **1 = HOST / 2 = DEVICE**, then
  `pnputil /restart-device "<DeviceID>"`. Supported IDs: `QCOM0597`,
  `QCOM0304`, `QCOM1A8B`, `QCOM0497`, `QCOM0897`.

- `enable-usb-host.reg` — ready if a role-switch device is later enumerated.

## Next action (user)

1. Connect the phone in fastboot.
2. `fastboot boot "C:\Users\Administrator\Desktop\tissot-uefi-backup\11-usb\boot-tissot-debug-keyfix57-usb-acpi.img"`
3. Plug a plain (unpowered) USB OTG adapter + keyboard. Do **not** use a
   powered hub together with host mode.
4. Report: does the keyboard LED light up / does typing work in Windows?
   No flash. Rollback = boot the previous keyfix55 image.

## If keyboard still dead

1. From Windows, run `pnputil /enum-devices /class USB` and report output.
2. If a `QCOM0597`/`QCOM0304` device exists with `RoleSwitchMode=2`, set 1.
3. If no USB controller appears, next round changes `_HID` to `QCOM0304`
   and installs `QcXhciFilter850` from `driverpack/`.

## Touchscreen — NOT done yet

Beryllium pack has `FocalTechTouch` (`ACPI\FTTS8719`) and `nt36xxx`
(`ACPI\NTTS3667`), but tissot uses FT5435 on I2C. Those binaries are for
SDM845 and are not expected to work as-is. Touch is deliberately postponed
until keyboard/OTG is confirmed.
