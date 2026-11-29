# Gates

Mark a box only when the evidence file it refers to exists.

## Stage 0 — evidence

- [ ] `./scripts/preflight.sh` passes on the build host (still misses system `make`; portable Make lives in `tools/win/make/bin`)
- [x] Windows toolchain works: BootShim + BaseTools built, CLANG38->Zig wrappers smoke-tested (`docs/05-WINDOWS-BUILD.md`)
- [x] `evidence/stock-boot_a.img` + `stock-boot_b.img` present, SHA256 in `evidence/stock-sha256.txt`
- [x] `evidence/tissot-iomem.txt` captured from rooted recovery
- [x] `evidence/tissot-dmesg.txt` captured from rooted recovery
- [x] `evidence/bootimg-info.txt` produced by `scripts/bootimg-info.py`
- [x] Bootloader unlock state confirmed: `unlocked:yes`, `kernel:lk` (`evidence/tissot-fastboot-getvar.txt`)
- [x] `modem_a` / `modem_b` / `persist` backed up
- [x] `evidence/tissot-runtime.dtb` captured from `/sys/firmware/fdt`

## Stage 1 — serial

- [ ] UARTDM source path quoted from `msm_serial.c` in a note
- [ ] Initial UART clock justified from `gcc-msm8953.c`, not assumed
- [x] Polling SerialPortLib implemented (`work/edk2-msm/Silicon/Qualcomm/msm8953/Library/Msm8953UartSerialPortLib`), no GENI, no DMA
- [ ] UART log captured at 115200 8N1 — still unvalidated on hardware; needs MSM8953 DSC/FDF first

## Stage 2 — SoC skeleton

- [x] `configs/msm8953.conf` uses measured `FD_BASE` / `FD_SIZE` (`0xC0000000` / `0x00800000`, candidate until first boot)
- [ ] `Silicon/Qualcomm/msm8953` and `Platform/Xiaomi/msm8953` exist
- [ ] Memory map matches `/proc/iomem`, including holes / no-map regions
- [ ] `build -a AARCH64` finishes with zero errors
- [ ] Build log saved

## Stage 3 — first boot

- [ ] mkbootimg parameters taken from stock header, not copied from beryllium
- [ ] `boot-tissot.img` built
- [ ] `fastboot boot boot-tissot.img` reaches UEFI
- [ ] First-boot UART/framebuffer log saved
- [ ] Device returned to stock with `fastboot reboot`

## Stage 4 — graphics

- [ ] Framebuffer base/stride sourced from stock log, not guessed
- [ ] 1080x1920 UEFI menu visible and stable

## Stage 5 — storage/input

- [ ] eMMC block IO enumerated
- [ ] Volume up/down selectable in UEFI menu
- [ ] Touchscreen works (deferred until basic menu works)

## Stage 6 — Linux

- [ ] Mainline MSM8953 kernel boots through EFI
- [ ] UART console alive in Linux
- [ ] Storage and USB usable

## Stage 7 — Windows (optional)

- [ ] ACPI tables authored/verified for tissot
- [ ] Windows ARM64 boot reached
- [ ] Storage, USB, display, input drivers working

Definition of done for this project: stages 0–6 pass. Stage 7 is a separate project.
