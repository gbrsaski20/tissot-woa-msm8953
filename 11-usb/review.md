# Round 3 review — USB OTG ACPI + driver pack

## Critical
- None found. Image verifier reports ALL CHECKS PASSED; DSDT checksum zero;
  appended `Scope(\_SB_)` PkgLength 92 matches body, `Device(USB0)`
  PkgLength 83 matches name+terms; DTB sha256 unchanged.

## Major
- Runtime behaviour is UNKNOWN: no device connected, so no `fastboot boot`
  was performed. `USBXHCI.SYS` binding to `PNP0D10` on 22000.318 ARM64 is
  supported by the inbox INF (CONFIRMED from `usbxhci.inf`), but whether the
  controller needs clocks/GDSC left by LK is INFERRED only.
- Beryllium USB `.sys` files are SDM845-era. They are packaged as fallback,
  not as the primary path. Do not install them unless inbox xHCI fails.
- Touchscreen not implemented. FT5435 driver is absent from both packs.

## Minor
- DriverUpdater ARM64 runtime is 159 MB because all .NET runtime DLLs are
  copied. Locale subfolders removed; English fallback expected.
- `enable-usb-host.reg` writes five ACPI keys even though only one can exist.
  Harmless but requires admin, and only useful after enumeration.
- `gzip` header timestamp kept at `0x6B079ADA` for reproducibility.

## Verdict
Ready for one controlled `fastboot boot` test. Rollback = previous keyfix55
image. Do not flash permanently.
