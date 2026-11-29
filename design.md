# TISSOT USB OTG — design (2026-11-28)

## Goal
Keyboard/mass storage over USB OTG inside the already-working WinPE flow.
Base: `boot-tissot-debug-keyfix52-venhw.img` (5,994,496 B, SHA256
`78266d34a2fe213b68ac069dfff0fce9db0807aa8353ad623e681e489ddc555f`).
That image reaches `X:\windows\system32>`; do not change BCD, eMMC, or partitions.

## Confirmed facts
- keyfix52-usb-v2 crashed in `TissotUsbDxe.dll` at RVA `0x3628`
  (`str x19,[x20]`, x20 = x25+0x88 = 0x8A), FAR `0x8A`.
- ELF at that site: `adr x20, gST` (0x10015334) with
  `R_AARCH64_ADR_GOT_PAGE gST` on the preceding NOP and
  `R_AARCH64_LD64_GOT_LO12_NC` on the ADR.
- GenFw's GOT relaxation assumed plain ADRP+LDR; lld's Cortex-A53 #843419
  fix turned ADRP into ADR and inserted a NOP. Result: `adrp xzr` +
  `add x20,x25,#0x88` — invalid code in every module built with `-fPIC`.
- `WOA-Drivers` (edk2-porting) has AnySoC/MSM8998/SDM845 only; no tissot
  / MSM8953 USB driver, and it ships Windows .sys files, not UEFI drivers.
  Nothing usable to copy; build our own.

## Approach
1. Remove `-fPIC` from `CLANG38_AARCH64_CC_FLAGS` in both `tools/tools_def.txt`
   and `workspace/Conf/tools_def.txt`. `GCC_AARCH64_CC_FLAGS` already supplies
   `-fno-pic -fno-pie`, so ADRP+ADD absolute relocations are used and GenFw's
   existing handling is correct.
2. Clean build (RELEASE, CLANG38, `-n 0`, `--skip-rootfs-gen`) and confirm the
   constructor is `adr x20,gST` / `add x20,x20,#0x88`, with `.reloc` present.
3. Inject only the four USB FFS into keyfix52-venhw:
   TissotUsbDxe, NonDiscoverablePciDeviceDxe, XhciDxe, UsbKbDxe.
   Keep the 56 original FFS byte-identical, including `TissotEmmcDxe`,
   `startup.nsh`, Apriori, LogoDxe, SimpleInitMain and all GUI stack modules.
4. Verify structure (FV checksums, LZMA budget, PE hash/`.reloc`, FFS count,
   apriori) and hand one `fastboot boot` command to the user.

## Internet research (what was actually checked)
- `https://github.com/edk2-porting/WOA-Drivers/tree/main` — Windows .sys
  binaries for AnySoC / MSM8998 / SDM845 only. No MSM8953/tissot component,
  no UEFI DXE driver. Nothing to reuse for this boot-stage problem.
- `https://blog.csdn.net/jlgcumt/article/details/103780220` — MSM8953 kernel
  flow: `dwc3-msm` owns clocks/GDSC/regulator/phy; `dwc3_host_init()` adds the
  xHCI platform device; OTG state machine driven by ID + VBUS. Confirms our
  approach (register xHCI MMIO + force host) is structurally right.
- `https://www.cnblogs.com/pypyn/p/16635766.html` — SD625/450 OTG bring-up:
  ID low = host (PMIC GPIO8 → TLMM GPIO1), VBUS via PMIC GPIO7 + OTG switch
  (TLMM GPIO3), QSCRATCH/PMIC work needed when ID/VBUS is not already set up.
  No usable register table; do not guess QSCRATCH values.
- `https://wenku.csdn.net/answer/883y0vtr7ktn` — `dwc3_qcom_vbus_override_enable`
  sets QSCRATCH SS_PHY_CTRL / HS_PHY_CTRL bits; exact offsets not published,
  so no blind writes.
- Conclusion: no ready-made UEFI OTG driver exists for this SoC; the custom
  `TissotUsbDxe` remains the right path. VBUS/ID are left as-is (LK state)
  until device evidence says otherwise.

## Out of scope / assumptions
- No fastboot command will be run by the assistant.
- VBUS/ID handling from LK is assumed still active; if no device appears, next
  probe is QSCRATCH/PMIC ID and VBUS override, not another rebuild of xHCI.
- Device test result for the new image is unknown until user reports it.

---

# Round 2 — no VBUS at all (keyfix54)

## New evidence from the device
> "aku pakai usb otg doang lngsung colok ke keyboard/mouse lampunya ga nyala"

A plain OTG adapter with a directly attached keyboard/mouse shows **no LED**.
That is not an enumeration failure: there is no 5 V on VBUS. Every check in
round 1 (core id, host mode, xHCI version, PHY lock) can be green while the
port is still dead, because the DWC3 core on MSM8953 has **no VBUS switch**.

## Confirmed facts
- DTB `full/tissot.dtb`: `/cpus/soc/ssusb@7000000 | vbus_dwc3-supply` =
  phandle `0x137` = `qcom,smbcharger-boost-otg` under
  `/soc/qcom,spmi@200f000/qcom,pmi8940@2/qcom,qpnp-smbcharger`.
  So VBUS is the **PMI8940 SMB charger boost converter**, not a GPIO load
  switch. (`regulator-name` = `smbcharger_charger_otg`.)
- DTB PMI8940 children: `qcom,otg@1100` → `otg_base`,
  `qcom,bat-if@1200` → `bat_if_base`, on SPMI sid 2.
- `qpnp-smbcharger.c` `smbchg_otg_regulator_enable()` is the whole story:
  1. `smbchg_otg_pulse_skip_disable()` →
     secure RMW of `otg_base + OTG_TRIM6 (0xF6)`, set `TR_ENB_SKIP_BIT (BIT2)`
     (SEC_ACCESS at peripheral + `0xD0`, unlock value `0xA5`),
  2. `msleep(20)`,
  3. RMW `bat_if_base + CMD_CHG_REG (0x42)`, set `OTG_EN_BIT (BIT0)`.
  No `qcom,otg-pinctrl` in the tissot DTB, so the register path is the one used.
- `spmi-pmic-arb.c` v2 access path (DTB `reg-names` core/chnls/obsrvr/intr/cnfg,
  `qcom,pmic-arb-ee = 0`):
  - APID map table at `core + 0x800 + 4*apid`, PPID in bits [19:8],
    valid when the word is non-zero; `max_periph = (0x1000-0x800)/4 = 512`.
  - `PPID = (sid << 8) | (addr >> 8)` → for bat_if/CMD_CHG that is
    `(2<<8) | (0x1242>>8)` = **0x212**.
  - channel window `0x8000*apid + 0x1000*ee`.
  - writes: `WDATA0` + `CMD` on **chnls**, status polled on chnls.
  - reads: `CMD` on **obsrvr**, result in `RDATA0` on obsrvr.
  - `cmd = (opc << 27) | ((addr & 0xFF) << 4) | (bc & 7)`;
    `WRITE = 14`, `READ = 15`.
  - `STATUS`: DONE=BIT0, FAILURE=BIT1, DENIED=BIT2, DROPPED=BIT3.
- `PlatformMemoryMapLib` for tissot had **no** SPMI window, so
  `0x0200F000 / 0x02400000 / 0x02C00000` were unmapped in the MMU. Accessing
  them would have been a translation fault, not a graceful error.

## Approach (round 2)
1. Add one MMIO descriptor `{"PMIC ARB SPMI", 0x02000000, 0x01400000, AddDev,
   MMAP_IO, UNCACHEABLE, MmIO, NS_DEVICE}` to
   `Platform/Xiaomi/msm8953/Library/tissot/PlatformMemoryMapLib`. Base and
   length are 2 MB aligned, so the page tables keep using 2 MB blocks and need
   no extra L3 tables (the 16 KB `MMU PageTables` reservation stays valid).
   Same shape as the `PMIC ARB SPMI` entry on the msm8998 map.
2. Add a minimal SPMI arbiter v2 client to `TissotUsbDxe`: APID lookup,
   single-byte read, single-byte write, masked write.
3. `EnableVbusOtgBoost()` reproduces `smbchg_otg_regulator_enable()` exactly
   (TRIM6 secure RMW → 20 ms → CMD_CHG RMW), then reads both registers back.
4. Run it **before** PHY/core init and stall 50 ms, so 5 V is present before
   XhciDxe resets the root hub ports.
5. Extend the on-screen diagnostics with a second indicator row so the result
   is readable without a serial console:
   `[8]` APID found, `[9]` write DONE without FAILURE/DENIED,
   `[10]` CMD_CHG readback has OTG_EN, `[11]` TRIM6 readback has skip disabled.
   Bit rows now also show the raw SPMI status byte and CMD_CHG value.

## Assumptions (must be stated, not treated as fact)
- The SPMI arbiter is left clocked and owned by EE0 by LK. Nothing in the tree
  re-programs arbiter ownership, so this is unverified until the device boots.
- The PMI8940 boost needs no further configuration (USBIN path, current limit)
  because `qpnp-smbcharger.c` does not touch any for this enable path.
- `PMIC_ARB_VERSION` at `core+0` is ≥ `0x20010000` (v2). msm8953 uses the
  pmic-arb v2 driver, but the value itself is read only at runtime.

---

# Round 3 — Windows-side USB host (user: "tiru beryllium-drivers")

## Goal
Make USB OTG usable once Windows has reached the desktop. Priority: keyboard,
then mass storage. Touchscreen comes afterwards.

## CONFIRMED (new evidence)
- `C:\Users\Administrator\Downloads\beryllium-drivers` is a DriverUpdater pack
  for **Pocophone F1 / SDM845**, not for tissot/MSM8953. USB-relevant files:
  - `components/QC845/Platform/PLATFORM.SOC_QC845.BASE/Source/Drivers/USB/qcusbc850.inf|sys|cat`
  - `.../USBHost/QcXhciFilter850.inf|sys|cat`
  - `.../USBFn/usbdefaults.inf|cat`
  - `.../UsbNcmFn/usbncmfn.*`
  Touch: `components/QC845/Device/DEVICE.SOC_QC845.BERYLLIUM/Drivers/Touch/`
  `FocalTechTouch.*` (`ACPI\FTTS8719`), `nt36xxx.*` (`ACPI\NTTS3667`).
- `QcXhciFilter850.inf` binds `URS\QCOM0304&HOST`, `URS\QCOM0305&HOST`,
  `ACPI\QCOM2430`, and is a **LowerFilter** on the generic xHCI stack.
- Inbox ARM64 `usbxhci.inf` binds `ACPI\PNP0D10` and `ACPI\PNP0D15` with
  `USBXHCI.SYS` — no Qualcomm driver required for the bare controller.
- USB Mode Control V9.4 (Misha803/WOA-Tools, decompiled from the signed
  release, sha256 `ac1de2c732e5cf3a1fd1e4ddf44f939d25745285c45d8aaf48a2e75926ab4425`):
  - scans `Win32_PnPEntity` for `ACPI\QCOM0597\0`, `ACPI\QCOM0304\0`,
    `ACPI\QCOM1A8B\0`, `ACPI\QCOM0497\0`, `ACPI\QCOM0897\0`;
  - reads/writes `HKLM\SYSTEM\CurrentControlSet\Enum\<DeviceID>\Device Parameters`
    value `RoleSwitchMode` REG_DWORD: **1 = HOST, 2 = DEVICE**;
  - then `pnputil.exe /restart-device "<DeviceID>"`.
  Beryllium guide confirms: host mode OFF by default; do not use a powered
  hub together with host mode.
- Offline `SYSTEM-clean` hive has **no** `RoleSwitchMode` value and only
  `Enum\ACPI\QCOM24BF` (storage) — Windows never enumerated a USB controller.
- Current DSDT (keyfix55) has only CPU0..7 + SDC1/EMMC. No USB device at all.
- tissot DTB `/soc/ssusb@7000000`: DWC3 MMIO `0x07000000/0xC8D0`,
  dwc3 IRQ `0x8C` (140), core region `0x07000000/0xFC000`.
- Firmware already maps `0x07000000..0x07020000` as MMIO and `TissotUsbDxe`
  forces DWC3 host mode + PMI8940 VBUS boost before Windows boots.

## Approach (smallest correct change)
1. Add one ACPI `Device(USB0)` to the DSDT with `_HID = "PNP0D10"`,
   `_CRS = Memory32Fixed(0x07000000, 0xC8D0) + GICC IRQ 140`.
   Use a second top-level `Scope(\_SB_)` term, so the existing CPU/SDC1
   scope is untouched byte-for-byte. Inbox `usbxhci.inf` should bind it.
2. Ship a minimal DriverUpdater pack mirroring beryllium's layout but with
   only USB components, so the Qualcomm filter/Type-C stack can be installed
   later if the inbox driver is insufficient.
3. Keep `RoleSwitchMode` OUT of the first trial: our ACPI device declares
   HOST mode directly. If Windows still comes up as DEVICE, add the registry
   value after the device key exists (never round-trip SYSTEM through winreg).
4. Verify image structure locally (FFS count, DSDT checksum, LZMA budget,
   sha256). Device test only after user connects fastboot.

## Assumptions / NOT confirmed
- Whether `USBXHCI.SYS` on ARM64 22000.318 needs clocks/GDSC that LK/UEFI
  happened to leave on. No register values guessed here.
- Whether `QCOM0597` is the right HID for MSM8953. It is proven on Xiaomi
  Pad 5, not on tissot. `PNP0D10` avoids that dependency in round 3.
- No device connected at build time: no fastboot command will be run.

---

# Round 4 target — beryllium feature parity (later, not now)

User pointed to `https://github.com/n00b69/woa-beryllium/blob/main/guide/status.md`
as the eventual target. Full matrix and gap analysis: `11-usb/beryllium-target.md`.

Beryllium ✅: speakers, battery, Bluetooth, brightness, LTE, charging,
display, flashlight, GPU, SD card, touchscreen, UFS, USB, Wi-Fi,
accelerometer, GPS, gyroscope, magnetometer.
Beryllium ❌ even there: 3.5 mm audio, camera, SMS, fingerprint, light and
proximity sensors.

Tissot today ✅: display, eMMC/UFS. 🟡 USB round 3 awaiting device test.
Everything else ❌. Order after USB: touch → battery/charging → Wi-Fi/BT →
sensors/audio/LTE.

Structural caveat: WOA-Drivers has AnySoC / MSM8998 / SDM845 components only.
Beryllium's `850` INF files bind SDM845-specific ACPI IDs. Reuse the **pack
structure and HID pattern**, not the SoC binaries. Do not touch modem
partitions.

Nothing in Round 4 is implemented in this turn.

