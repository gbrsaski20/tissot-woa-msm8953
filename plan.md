# TISSOT USB OTG — implementation plan

1. **Toolchain fix** (done): drop `-fPIC` from CLANG38 AARCH64 CC flags in
   `full/work/edk2-msm/tools/tools_def.txt` and
   `full/work/edk2-msm/workspace/Conf/tools_def.txt`.
   Exit: both files show `-mcmodel=small DEF(CLANG38_WARNING_OVERRIDES)`.

2. **Clean rebuild**: move old `workspace/Build/tissot` aside, run
   `bash ./build.sh --device tissot --skip-rootfs-gen` with
   `SKIP_BASETOOLS=1 BUILD_JOBS=1`, `PYTHONPATH=.../BaseTools/Source/Python`,
   `PATH` containing `/05-logs/bin`, `workspace/Conf/BaseToolsCBinaries`,
   `Common/edk2/BaseTools/Source/C/bin`, `/c/Program Files/LLVM/bin`.
   Exit: `BUILD_EXIT=0` and new `TissotUsbDxe.dll` contains `.text .data .reloc`.

3. **Code verification**: disassemble RVA `0x35d8..0x36a0`; require
   `adr x20, gST` / `adr x19, gBS`, no `adrp xzr`, no `add xN,x25`.
   Exit: confirmed by llvm-objdump.

4. **Image assembly**: script `02-scripts/inject_usb_v3.py` — decompress
   keyfix52-venhw payload, decompress GUIDED LZMA, append four FFS from the
   build, extend Apriori by the TissotUsbDxe GUID, fix inner+outer FV checksums,
   recompress (growing the FV_IMAGE FFS section/FFS size if needed), gzip FD
   with the 0x90 BootShim, reattach DTB.
   Exit: new image `boot-tissot-debug-keyfix53-usb-nofpic.img`.

5. **Verification**: `verify_image_generic.py ... 60 ...`, FFS names, PE hash
   for the four drivers, `.reloc` section, Apriori count, checksum zero.
   Exit: ALL CHECKS PASSED; sha256 recorded in MEMORY.md and daily log.

6. **Handoff**: give user exactly one `fastboot boot <image>` command plus the
   expected observation (USB keyboard/mass storage in WinPE). No flash.

---

# Round 3 — Windows-side USB OTG implementation plan

1. **Evidence pack** (done): download USB Mode Control V9.4, verify sha256,
   decompile to `11-usb/decompiled/`, extract exact `RoleSwitchMode`
   semantics and device IDs. Exit: `11-usb/decompiled/...cs` exists.
2. **AML builder** `11-usb/patch_dsdt_usb.py`: read base image
   `boot-tissot-debug-keyfix55-dsdt-qcom24bf.img`, extract DSDT, append
   `Scope(\_SB_){Device(USB0){_HID/_CID PNP0D10, _UID 0, _CCA 0, _CRS
   Memory32Fixed(0x7000000,0xC8D0)+IRQ 140, _STA 15}}`. Exit: DSDT header
   length and checksum valid, `PNP0D10` present, CPU/SDC1 bytes unchanged.
3. **Image rebuild**: grow ACPI FFS + GUIDED LZMA FFS, recompute FV/FFS
   checksums, recompress with the same LZMA filter set, rebuild gzip FD with
   0x90 BootShim, reattach DTB. Exit: `boot-tissot-debug-keyfix57-usb-acpi.img`
   created, `verify_image_generic.py` ALL CHECKS PASSED.
4. **Driver pack** `11-usb/driverpack/`: copy only USB .inf/.sys/.cat from
   beryllium; write `definitions/Desktop/ARM64/{Internal,PE}/tissot-usb.xml`
   and `OfflineUpdater.cmd` targeting volume `WINTISSOT`. Exit: every INF
   referenced by the XML exists; no SDM845-only components included.
5. **Device handoff**: user connects fastboot; give ONE `fastboot boot` command.
   Expected: Windows Device Manager shows "USB xHCI Compliant Host Controller"
   and a USB keyboard works. If not, collect `pnputil /enum-devices /class USB`.
6. **Next round only if needed**: add `RoleSwitchMode=1` offline under the
   enumerated `Enum\ACPI\<id>\...\Device Parameters`; add QcXhciFilter850;
   then touchscreen driver.
