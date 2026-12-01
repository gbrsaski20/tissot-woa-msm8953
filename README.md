# tissot-woa-msm8953

Source snapshot for continuing the Mi A1 / tissot (MSM8953) UEFI + Windows on ARM work.
Goal for the next agent: build a **silicium / tissot UEFI** image with working **USB OTG host mode**, then touchscreen.

## Current state (2026-12-01)

Read `STATUS.md` first — it separates what is **proven on the device** from what is
merely expected. Summary:

- Windows 11 ARM64 **boots to desktop** through this UEFI (display + eMMC work).
- **USB OTG does not work yet.** Mouse never enumerates.
- Touch does not work yet.

## What is here

- `firmware/edk2-msm/` — full EDK2 tree for tissot including all locally patched submodules,
  flattened as ordinary files. **Do not run `git submodule update`; there are no gitlinks.**
  Build entry point: `firmware/edk2-msm/build.sh`.
- `firmware/tissot.dtb`, `firmware/scripts/`, `firmware/README.md`, `firmware/CHECKLIST.md`.
- `02-scripts/` — image inspection, DSDT patching, registry hive, verification scripts.
  Key tools added on 2026-12-01:
  - `build-driver.py` — rebuild a single EDK2 module without `build -m`
    (`build -m` re-runs `gen_libs`, which fails here because `Trim` is a shell
    script and `cmd.exe` cannot call it).
  - `dsdt_extract.py` / `dsdt_fit.py` — dump DSDT out of a boot.img, and measure
    whether a candidate DSDT still fits the LZMA budget (LZMA is not monotonic).
  - `inject-dsdt.py` — replace the DSDT section with hard guarantees: FV length
    never changes, LzmaCompress `d24` only, FFS header checksums recomputed.
  - `acpi_audit.py` — parse the ACPI FFS and the `_CRS` resource descriptors.
- `11-usb/` — USB OTG round-3 work: `patch_dsdt_usb.py`, `build_driverpack.py`, decompiled
  USB Mode Control evidence, `beryllium-target.md`, `beryllium-uefi-analysis.md`, `review.md`.
- `12-win-drivers/` — driver injection scripts and the rejected-`qcpep` record. The
  `*.hive` captures and `driverpack/` payloads are excluded (large, and re-derivable).
- `images/` — `boot-tissot-debug-keyfix55-dsdt-qcom24bf.img` (last known booting baseline) and
  `boot-tissot-debug-keyfix57-usb-acpi.img` (untested USB ACPI attempt).
- `logs/` — build logs, ntbtlog, BCD/registry hives, DSDT dump, USB INF evidence.
- `04-woa/` — small Windows install scripts/configs; large WIM images intentionally excluded.
- `STATUS.md`, `memory/`, `MEMORY.md`, `design.md`, `plan.md`, `CLAUDE.md`, `HANDOFF-*.md` —
  full project history. `memory/2026-12-01.md` has the OTG post-mortem.

## Two traps that wasted the most time (do not repeat)

1. **LZMA must come from EDK2's own `LzmaCompress.exe`, and the dictionary must stay
   16 MB (`d24`).** Python's `lzma` module always writes an end marker that EDK2's
   `LzmaDecode` rejects. Worse, when the stream does not fit the budget it is
   tempting to switch to `d25`/`d26` — those write a 32/64 MB dictionary, and
   because `LzmaDecode` is given an output buffer of `usize`, a larger window lets
   the encoder reference bytes that are not decoded yet. Result: decode fails,
   DXE core never loads, boot stops **before** the Windows logo.
2. **Never grow or shrink the FV.** The working image has **12 bytes** of FV
   headroom and its LZMA stream is exactly 5,720,600 bytes = 100% of budget.
   Growing the FV shifts FVMAIN and DxeCore fails to map it
   (`ConvertPages: failed to find range 102000 - 102FFF`); truncating it deletes
   real FFS files. If the DSDT must change, it has to *shrink enough* that `d24`
   still fits — measure with `02-scripts/dsdt_fit.py`, do not assume.

## Open problem

The ACPI FFS of the current image contains **no USB node at all** (DSDT is 786 bytes:
`CPU0-7`, `SDC1`+`EMMC`, `GIO0`, `IC13`, `TSC1`). Without it Windows cannot bind a
controller. Attempts to add `Device(USB0)` were built, but every image that touched
the DSDT so far failed to boot — and the last two failures were caused by the
packaging traps above, not by the ACPI content. `STATUS.md` records the exact
`_CRS` values taken from the DTB (`0x07000000`/`0xC8D0`, interrupt **140 = 0x8C**,
the DWC3 core line) so the next attempt does not have to rediscover them.

Also worth noting: `ssusb@7000000` has a **second** register window at `0x7E000`
(the DWC3 wrapper/QSCRATCH that Linux's `dwc3-qcom` drives) which the current
driver does not touch. A `PNP0D10`-only ACPI node may never be enough because
Windows' `usbxhci.inf` drives the core directly and skips the Qualcomm wrapper.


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
