# keyfix58 stuck — diagnosis and next tests

## CONFIRMED findings

- `keyfix55` boots to Windows desktop. `keyfix58` stops with:
  - `ASSERT [DxeCore] DefaultExceptionHandler.c(335): ((BOOLEAN)(0==1))`
  - `Reset Arch Protocol not present!!`
  - `Real Time Clock Arch Protocol not present!!`
  - `ASSERT_EFI_ERROR ... DxeMain.c(552)`
  - Debug path `/home/claude/edk2-msm/out/workspace/Build/tissot/DEBUG_CLANG38/...`
- Per-FFS hash comparison between the two images: **59 of 59 modules are
  byte-identical except `AcpiTables`**. `DxeCore`, `PcdDxe`,
  `ResetSystemRuntimeDxe`, `RealTimeClock`, `TissotUsbDxe`, `XhciDxe` are all
  unchanged. The failure is caused by the DSDT change alone, not by Claude's
  rebuild or toolchain.
- `AcpiTables` FFS: `0x64a -> 0x6aa`; only the DSDT section changed
  (`0x1dc -> 0x238`). FACS/FACP/GTDT/APIC hashes are identical.
- The original `keyfix57` DSDT had a **malformed AML PkgLength**:
  `10 81 5c 16 ...`. Correct 2-byte encoding for length 93 is `4d 05`, not
  `81 5c 16`. `keyfix58` fixed this (`10 4d 05 ...`) and also changed the GICC
  IRQ from `0x8c` (raw DTB SPI 140) to `0xac` (GICC ID = SPI + 32), which is
  the correct ACPI value.
- `keyfix58` DSDT now has valid scope/device term lengths, checksum 0, and
  `verify_image_generic.py` → **ALL CHECKS PASSED**. So the remaining crash is
  a semantic/device-activation problem, not a byte-level FV or checksum error.

## INFERRED

- `PNP0D10` as `_HID` on the only xHCI device may be triggering an early
  exception during DXE dispatch. Known-good Qualcomm ASL in this tree
  (`Platform/Google/msm8998/AcpiTables/usb.asl`) uses:
  `_HID = "QCOM2430"`, `_CID = "ACPI\\PNP0D15"`, `_ADR = 0`, `_S0W = 3`,
  `_UID = 1`. Windows inbox `usbxhci.inf` matches both `ACPI\PNP0D10` and
  `ACPI\PNP0D15`, so `PNP0D15` should still bind on the Windows side.
- Alternative cause is the interrupt descriptor; `0xAC` is architecturally
  correct but the platform GIC wiring may still expect something else.

## Correction: the first four test images were malformed

`keyfix59`–`keyfix62` all produced the same ASSERT because my first
`patch_dsdt_usb_v2.py` still had an off-by-two PkgLength bug: it encoded the
payload length, but ACPI PkgLength **includes its own bytes**. Every scope
and device term in those images declared 2 bytes fewer than the real term.
Keyfix58 from Claude was already structurally correct; those four images
should be discarded.

The helper now uses `pkg_total(payload_len)`, which searches for the encoding
whose byte count equals the extra bytes it adds:

```python
for extra in (1, 2, 3):
    enc = pkglen(payload_len + extra)
    if len(enc) == extra:
        return enc
```

Validated declared vs actual term ends: `keyfix58` scope 93/93, device 85/85;
all rebuilt images below also match exactly. `keyfix63` differs from
`keyfix58` in only the DSDT checksum byte and the two `PNP0D10`→`PNP0D15`
HID/CID characters.

## Next hypothesis: IRQ descriptor flags

The copied `_CRS` template used `Interrupt` flags `0x01`
(consumer, active-low, exclusive). Known-good Qualcomm ASL uses
`Interrupt(ResourceConsumer, Level, ActiveHigh, Shared)` → flags `0x19`.
An active-low/exclusive GIC interrupt can plausibly abort DXE dispatch.
Two further images fix only that (and, for the second, use `_STA` as a
Method like the known-good ASL):

| Image | Change | sha256 |
|---|---|---|
| `boot-tissot-debug-keyfix67-usb-irqflags.img` | keyfix63 + IRQ flags `0x19` | `9bb7efda00af9f042a7af79a25e5fc208415ad0378b0864a72f3934a25e0c53d` |
| `boot-tissot-debug-keyfix68-usb-qcom-sta-method.img` | QCOM2430 pattern + IRQ flags `0x19` + `_STA` Method | `02e37208a422a002d7b226c3c7694538e1cf279f740aa47bdc3ad267c65bd89a` |

Both passed the term-length check and `verify_image_generic.py ... 60`.

## New approach: hide USB0 from UEFI, expose only to Windows

Since every enabled `USB0` declaration killed DXE, the device is now gated by
`_STA`:

```asl
If (CondRefOf (\_OSI))
{
    If (\_OSI ("Windows 2022")) { Return (0x0F) }
    If (\_OSI ("Windows 2015")) { Return (0x0F) }
}
Return (Zero)
```

UEFI has no `_OSI`, so `_STA` returns 0 and the device stays hidden during DXE.
Windows provides `_OSI`, so `USB0` should become visible to Windows only.
The DSDT was produced from ASL with Intel iasl 20260408 (0 errors, 0 warnings),
not hand-assembled:

- `dsdt-usb-osi-safe.dsl` / `dsdt-usb-osi-safe.aml`
- `boot-tissot-debug-keyfix70-usb-osi-safe.img`
  sha256 `a23ca9c1925a080cac6af4425f11228c288174b6b7e149a8f42cb5167c6b121d`
  (`verify_image_generic.py ... 60` → ALL CHECKS PASSED)

`keyfix69` is the unguarded `_OSI` version; prefer `keyfix70`.

## Test images to use (all built from the known-good keyfix55 base)

| Order | Image | Change | sha256 |
|---|---|---|---|
| 1 | `boot-tissot-debug-keyfix63-usb-pnp0d15.img` | `_HID/_CID = PNP0D15`, IRQ `0xAC`, `_STA 15` | `24873bcd450658748132c3754c1aa135e5a18cbc790ef7585450a7226651d243` |
| 2 | `boot-tissot-debug-keyfix64-usb-qcom2430.img` | known-good msm8998 pattern: `_HID QCOM2430`, `_CID ACPI\PNP0D15`, `_UID 1`, `_ADR 0`, `_S0W 3`, IRQ `0xAC` | `e979d8b4c115b86ac78f8eb64a43987ff0b729c14d70a764e6949f76a827b284` |
| 3 (control) | `boot-tissot-debug-keyfix65-usb-sta0.img` | exactly keyfix58 semantics but `_STA = 0` (device hidden) | `1010a45e92ac5748a70cdc86203041af0ce35321b28c4e6b68b1b768c90707a6` |
| 4 (control) | `boot-tissot-debug-keyfix66-usb-irq8c.img` | keyfix58 with raw DTB IRQ `0x8C` | `31cc9bd843a2596815718152c7159f6d662081d3112ee9ae8c523cf1fc832325` |

All four passed `verify_image_generic.py ... 60` and the declared-vs-actual
AML term-length check. Discard `keyfix59`–`keyfix62`.

## Test procedure

1. `fastboot boot` image 1. Plain OTG + keyboard.
   - Boots AND keyboard works → done; report it.
   - Boots but keyboard dead → DSDT is safe, proceed to Windows-side
     `RoleSwitchMode` / driver work.
   - Same ASSERT → go to image 2.
2. Image 2 with the same setup.
   - If image 2 boots, the `PNP0D10` HID was the trigger.
   - If image 2 also fails, boot image 3.
3. Image 3 (`_STA 0`) is the control:
   - Boots → the namespace parse is safe; the crash is from an enabled
     device's resources/driver binding. Then try image 4.
   - Still fails → merely declaring `USB0` collides with something;
     do not pursue ACPI-device-in-DSDT; switch to SSDT or a Windows-only
     injection approach.
4. Image 4 tests the IRQ hypothesis.

**Do not flash.** Rollback is always `boot-tissot-debug-keyfix55-dsdt-qcom24bf.img`.

## Tooling note

`11-usb/patch_dsdt_usb_v2.py` fixes two PkgLength bugs:

1. The old `0x81, n` encoding was wrong (`keyfix57`). Correct base encoding:

```python
if n < 0x40:   return bytes([n])
if n < 0x1000: return bytes([0x40 | (n & 0xF), (n >> 4) & 0xFF])
```

2. PkgLength counts itself, so the payload length must be extended by the
   length of the encoding itself. `pkg_total()` handles this; without it the
   term is 2 bytes short (`keyfix59`–`keyfix62`, all discarded).
