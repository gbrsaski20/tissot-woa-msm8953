# tissot-woa-msm8953

Source snapshot for continuing the Mi A1 / tissot (MSM8953) UEFI + Windows on ARM work.
Goal for the next agent: build a **silicium / tissot UEFI** image with working **USB OTG host mode**, then touchscreen.

## What is here

- `firmware/edk2-msm/` — full EDK2 tree for tissot including all locally patched submodules,
  flattened as ordinary files. **Do not run `git submodule update`; there are no gitlinks.**
  Build entry point: `firmware/edk2-msm/build.sh`.
- `firmware/tissot.dtb`, `firmware/scripts/`, `firmware/README.md`, `firmware/CHECKLIST.md`.
- `02-scripts/` — image inspection, DSDT patching, registry hive, verification scripts.
- `11-usb/` — USB OTG round-3 work: `patch_dsdt_usb.py`, `build_driverpack.py`, decompiled
  USB Mode Control evidence, `beryllium-target.md`, `beryllium-uefi-analysis.md`, `review.md`.
- `images/` — `boot-tissot-debug-keyfix55-dsdt-qcom24bf.img` (last known booting baseline) and
  `boot-tissot-debug-keyfix57-usb-acpi.img` (untested USB ACPI attempt).
- `logs/` — build logs, ntbtlog, BCD/registry hives, DSDT dump, USB INF evidence.
- `04-woa/` — small Windows install scripts/configs; large WIM images intentionally excluded.
- `memory/`, `MEMORY.md`, `design.md`, `plan.md`, `CLAUDE.md`, `HANDOFF-*.md` — full project history.

Excluded to keep the repo pushable: `workspace/Build/` outputs, WinPE WIMs, recovery RAM disks,
stock ROM reference kernels, extracted Windows trees, screenshots, and DriverUpdater runtime DLLs.
Nothing excluded is required to rebuild the firmware.

## Build command used previously

From `firmware/edk2-msm`:

```bash
export PATH="<workspace>/Conf/BaseToolsCBinaries:<edk2>/BaseTools/Source/C/bin:<repo>/05-logs/bin:$PATH"
export CLANG38_BIN="C:/PROGRA~1/LLVM/bin/"
export CLANG38_AARCH64_PREFIX="C:/PROGRA~1/LLVM/bin/llvm-"
export PYTHON_COMMAND=python PYTHONHASHSEED=1 SKIP_BASETOOLS=1 BUILD_JOBS=1
export PYTHONPATH="C:\\...\\BaseTools\\Source\\Python${PYTHONPATH:+;$PYTHONPATH}"

./build.sh --device tissot --release RELEASE --skip-rootfs-gen
```

Local toolchain in the original workspace: Windows + PortableGit + Python 3.13 + LLVM/Clang at
`C:/Program Files/LLVM`, plus `05-logs/bin` and `workspace/Conf/BaseToolsCBinaries`.

## Current state (important)

- Windows 11 ARM64 already reached desktop on tissot with `keyfix55` + the OOBE hives/scripts in `logs/`.
- `keyfix57` adds a `PNP0D10` `Device(USB0)` to the DSDT (MMIO `0x07000000`, IRQ 140) using
  `11-usb/patch_dsdt_usb.py`. It has **not been tested on device yet**.
- USB Mode Control V9.4 writes `RoleSwitchMode` DWORD 1=HOST / 2=DEVICE under
  `HKLM\SYSTEM\CurrentControlSet\Enum\<DeviceID>\Device Parameters`, then restarts the device.
  Known IDs: `QCOM0597`, `QCOM0304`, `QCOM1A8B`, `QCOM0497`, `QCOM0897`.
- Beryllium drivers in the original Downloads folder are for SDM845 and are **not** drop-in for tissot.
  Touch IC is different (FT5435 vs FocalTech/NT36xxx in the beryllium pack).

## Next acceptance test

1. `fastboot boot images/boot-tissot-debug-keyfix57-usb-acpi.img`
2. Plain OTG adapter + keyboard, no powered hub.
3. If keyboard works: proceed to touchscreen. If an ASSERT appears, capture the exact protocol names
   and compare with `11-usb/beryllium-uefi-analysis.md`.
