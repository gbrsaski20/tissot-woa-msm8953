/** @file
  ResetSystemLib implementation using PSCI calls

  Copyright (c) 2017 - 2018, Linaro Ltd. All rights reserved.<BR>
  Copyright (c) 2019, Intel Corporation. All rights reserved.<BR>
  Copyright (c) 2022, Arm Limited. All rights reserved.<BR>

  SPDX-License-Identifier: BSD-2-Clause-Patent

**/

#include <PiDxe.h>

#include <Library/ArmSmcLib.h>
#include <Library/BaseLib.h>
#include <Library/DebugLib.h>
#include <Library/IoLib.h>
#include <Library/ResetSystemLib.h>
#include <Library/UefiBootServicesTableLib.h>

#include <IndustryStandard/ArmStdSmc.h>

// Set to 1 to emit the reboot-reason trace on the UEFI console and pause
// before resetting, so the values can be photographed.
#define TISSOT_RESET_DIAG  1

// MSM8953 / Xiaomi tissot exposes the SoC PS_HOLD register at this physical
// address.  The stock device tree describes it as:
//   restart@4ab000 { compatible = "qcom,pshold"; reg = <0x4ab000 0x4>; }
// Downstream Linux reboots by writing zero to this MMIO register.  The LK
// PSCI SYSTEM_RESET SMC does not take effect in this fastboot-booted UEFI
// environment, so use the hardware reset first and keep PSCI as a fallback.
#define MSM8953_PS_HOLD_BASE  0x4AB000U

// IMEM restart_reason@65c in msm8953.dts: /soc/qcom,msm-imem@8600000.
// Downstream Android writes these magic values before dropping PS_HOLD so
// that LK enters recovery or fastboot after the reboot.
#define MSM8953_IMEM_RESTART_REASON  0x0860065CU
#define MSM8953_IMEM_RECOVERY        0x77665502U
#define MSM8953_IMEM_FASTBOOT        0x77665500U

// PMIC PON soft reboot reason. enum pon_restart_reason from downstream:
//   REBOOT=0, RECOVERY=1, BOOTLOADER=2, ...
// LK (platform/msm_shared/reboot.c, USE_PON_REBOOT_REG) stores the reason as
//   REG_WRITE(PON_SOFT_RB_SPARE, value | (reason << 2));
// and reads it back as
//   (hard_restart_reason & 0xFC) >> 2
// then scrubs bits 7:2 by writing (reason & 0x03).
#define PON_PERIPH                   0x08U
#define PON_REVISION2                0x01U
#define PON_PERPH_SUBTYPE            0x05U
#define PON_RT_STS                   0x10U
#define PON_PS_HOLD_RST_CTL          0x5AU
#define PON_PS_HOLD_RST_CTL2         0x5BU
#define PON_SOFT_RB_SPARE            0x8FU
#define PON_RESET_EN                 BIT7
#define PON_POWER_OFF_MASK           0x0FU
#define PON_POWER_OFF_HARD_RESET     0x02U
#define PON_REASON_RECOVERY          1U
#define PON_REASON_BOOTLOADER        2U

// MSM8953 SPMI arbiter (v2/v3 layout, EE=0).
#define SPMI_CORE_BASE               0x0200F000UL
#define SPMI_CHNLS_BASE              0x02400000UL
#define SPMI_OBSRVR_BASE             0x02C00000UL
#define SPMI_CNFG_BASE               0x0200A000UL
#define SPMI_MAP_REG(n)              (SPMI_CORE_BASE + 0x800 + 4 * (n))
#define SPMI_OWNER_REG(n)            (SPMI_CNFG_BASE + 0x700 + 4 * (n))
#define PMIC_ARB_OP_READ             15U
#define PMIC_ARB_OP_WRITE            14U
#define PMIC_ARB_CMD(Op,Addr,Bc) \
  (((UINT32)(Op) << 27) | (((UINT32)(Addr) & 0xFF) << 4) | ((UINT32)(Bc) & 0x7))
#define PMIC_ARB_CMD_OFFSET          0x00U
#define PMIC_ARB_STATUS              0x08U
#define PMIC_ARB_WDATA0              0x10U
#define PMIC_ARB_RDATA0              0x18U
#define PMIC_ARB_DONE                BIT0
#define PMIC_ARB_FAILURE             BIT1
#define PMIC_ARB_DENIED              BIT2
#define PMIC_ARB_DROPPED             BIT3
#define PMIC_ARB_TIMEOUT             200000U

// SimpleInit's RESET_DATA_TYPE is CHAR16 DataBuffer[12] followed by UINT8
// Bdata, so the reason byte is at offset 24.
#define SIMPLEINIT_RESET_REASON_OFFSET  24U

#if TISSOT_RESET_DIAG
STATIC
CHAR16 *
MsmResetAppendHex (
  IN CHAR16  *Out,
  IN UINT32  Value
  )
{
  INT32    Shift;
  UINT32   Digit;
  BOOLEAN  Started;

  *Out++ = L'0';
  *Out++ = L'x';
  Started = FALSE;
  for (Shift = 28; Shift >= 0; Shift -= 4) {
    Digit = (Value >> Shift) & 0xFU;
    if ((Digit == 0) && !Started && (Shift != 0)) {
      continue;
    }

    Started = TRUE;
    *Out++  = (CHAR16) ((Digit < 10) ? (L'0' + Digit) : (L'a' + Digit - 10));
  }

  return Out;
}

STATIC
VOID
MsmResetPrint (
  IN CONST CHAR16  *Label,
  IN CONST UINT32  *Values,
  IN UINTN          Count
  )
{
  CHAR16  Buf[192];
  CHAR16  *Out;
  UINTN   Index;

  Out = Buf;
  while ((*Label != L'\0') && ((UINTN)(Out - Buf) < 96)) {
    *Out++ = *Label++;
  }

  for (Index = 0; Index < Count; Index++) {
    *Out++ = L' ';
    Out    = MsmResetAppendHex (Out, Values[Index]);
  }

  *Out++ = L'\r';
  *Out++ = L'\n';
  *Out   = L'\0';

  if ((gST != NULL) && (gST->ConOut != NULL)) {
    gST->ConOut->OutputString (gST->ConOut, Buf);
  }
}

STATIC
VOID
MsmResetDelay (
  IN UINTN  Microseconds
  )
{
  if ((gBS != NULL) && (gBS->Stall != NULL)) {
    gBS->Stall ((UINTN) Microseconds);
  } else {
    UINTN  Index;
    for (Index = 0; Index < Microseconds * 10; Index++) {
      CpuPause ();
    }
  }
}

#endif

STATIC
INT32
MsmFindPonApid (
  VOID
  )
{
  UINT32  Reg;
  UINTN   Apid;

  for (Apid = 0; Apid < 512; Apid++) {
    Reg = MmioRead32 (SPMI_MAP_REG (Apid));
    if (Reg == 0) {
      continue;
    }
    if (((Reg >> 8) & 0xFFF) == PON_PERIPH) {
      if ((MmioRead32 (SPMI_OWNER_REG (Apid)) & 0x7) == 0) {
        return (INT32) Apid;
      }
    }
  }
  return -1;
}

STATIC
EFI_STATUS
MsmSpmiRead8 (
  IN  INT32   Apid,
  IN  UINT8   Reg,
  OUT UINT8  *Value
  )
{
  UINTN   Base;
  UINTN   Timeout;
  UINT32  Status;

  if (Apid < 0) {
    return EFI_DEVICE_ERROR;
  }

  // Read through the observer channel, same as the proven key driver.
  Base = SPMI_OBSRVR_BASE + 0x8000U * (UINTN) Apid;
  MmioWrite32 (Base + PMIC_ARB_CMD_OFFSET,
               PMIC_ARB_CMD (PMIC_ARB_OP_READ, Reg, 0));
  for (Timeout = 0; Timeout < PMIC_ARB_TIMEOUT; Timeout++) {
    Status = MmioRead32 (Base + PMIC_ARB_STATUS);
    if ((Status & PMIC_ARB_DONE) != 0) {
      if ((Status & (PMIC_ARB_FAILURE | PMIC_ARB_DENIED | PMIC_ARB_DROPPED)) != 0) {
        return EFI_DEVICE_ERROR;
      }
      *Value = (UINT8) MmioRead32 (Base + PMIC_ARB_RDATA0);
      return EFI_SUCCESS;
    }
    CpuPause ();
  }
  return EFI_TIMEOUT;
}

STATIC
EFI_STATUS
MsmSpmiWrite8 (
  IN  INT32   Apid,
  IN  UINT8   Reg,
  IN  UINT8   Value,
  OUT UINT32  *StatusOut OPTIONAL
  )
{
  UINTN   Base;
  UINTN   Timeout;
  UINT32  Status;

  if (Apid < 0) {
    return EFI_DEVICE_ERROR;
  }

  // Writes must go through the RW channel (DT "chnls"), not the observer.
  // v2 offset: 0x1000 * ee + 0x8000 * apid, with EE = 0.
  Base = SPMI_CHNLS_BASE + 0x8000U * (UINTN) Apid;
  MmioWrite32 (Base + PMIC_ARB_WDATA0, Value);
  MmioWrite32 (Base + PMIC_ARB_CMD_OFFSET,
               PMIC_ARB_CMD (PMIC_ARB_OP_WRITE, Reg, 0));

  Status = 0xFFFFFFFFU;
  for (Timeout = 0; Timeout < PMIC_ARB_TIMEOUT; Timeout++) {
    Status = MmioRead32 (Base + PMIC_ARB_STATUS);
    if ((Status & PMIC_ARB_DONE) != 0) {
      break;
    }
    CpuPause ();
  }

  if (StatusOut != NULL) {
    *StatusOut = Status;
  }

  if (Timeout == PMIC_ARB_TIMEOUT) {
    return EFI_TIMEOUT;
  }
  if ((Status & (PMIC_ARB_FAILURE | PMIC_ARB_DENIED | PMIC_ARB_DROPPED)) != 0) {
    return EFI_DEVICE_ERROR;
  }
  return EFI_SUCCESS;
}

/**
  Program the PMIC PON so that dropping PS_HOLD performs a hard reset, the
  same sequence LK uses in reboot_device() -> pmic_reset_configure():
    1. clear RESET_EN in PS_HOLD_RST_CTL2
    2. wait ~500us
    3. set the power-off type in PS_HOLD_RST_CTL bits 3:0
    4. set RESET_EN in PS_HOLD_RST_CTL2
**/
STATIC
VOID
MsmConfigurePsHoldReset (
  IN INT32  Apid
  )
{
  UINT8  Ctl;
  UINT8  Ctl2;

  if (Apid < 0) {
    return;
  }

  if (EFI_ERROR (MsmSpmiRead8 (Apid, PON_PS_HOLD_RST_CTL2, &Ctl2))) {
    return;
  }
  MsmSpmiWrite8 (Apid, PON_PS_HOLD_RST_CTL2, (UINT8) (Ctl2 & ~PON_RESET_EN), NULL);

  MsmResetDelay (500);

  if (!EFI_ERROR (MsmSpmiRead8 (Apid, PON_PS_HOLD_RST_CTL, &Ctl))) {
    Ctl = (UINT8) ((Ctl & ~PON_POWER_OFF_MASK) | PON_POWER_OFF_HARD_RESET);
    MsmSpmiWrite8 (Apid, PON_PS_HOLD_RST_CTL, Ctl, NULL);
  }

  MsmSpmiWrite8 (Apid, PON_PS_HOLD_RST_CTL2, (UINT8) (Ctl2 | PON_RESET_EN), NULL);
}

/**
  Capture SimpleInit's reboot reason before the hardware reset.

  SimpleInit passes RESET_DATA_TYPE with EfiResetCold, but EDK2's standard
  ResetSystemRuntimeDxe does not forward ResetData to ResetCold().  This
  helper is called from that dispatcher so the cold-reset path can still
  program LK-compatible PON/IMEM reboot reasons.
**/
VOID
EFIAPI
ResetSystemSetRebootReason (
  IN UINTN  DataSize,
  IN VOID   *ResetData OPTIONAL
  )
{
  UINT8   Reason;
  UINT8   Old;
  UINT8   New;
  UINT8   Back;
  UINT8   Subtype;
  UINT8   Rev2;
  UINT8   RtSts;
  UINT8   Ctl;
  UINT8   Ctl2;
  UINT32  Imem;
  UINT32  ImemBefore;
  UINT32  ImemAfter;
  UINT32  Status;
  UINT32  Values[4];
  INT32   Apid;
  EFI_STATUS  WrStatus;

  if ((ResetData == NULL) || (DataSize <= SIMPLEINIT_RESET_REASON_OFFSET)) {
    return;
  }

  Reason = ((UINT8 *) ResetData)[SIMPLEINIT_RESET_REASON_OFFSET];
  if ((Reason != PON_REASON_RECOVERY) && (Reason != PON_REASON_BOOTLOADER)) {
    return;
  }

  Imem  = (Reason == PON_REASON_RECOVERY) ? MSM8953_IMEM_RECOVERY
                                          : MSM8953_IMEM_FASTBOOT;
  Apid  = MsmFindPonApid ();

#if TISSOT_RESET_DIAG
  Values[0] = Reason;
  Values[1] = (UINT32) Apid;
  Values[2] = DataSize;
  MsmResetPrint (L"[reset] reason apid datasize", Values, 3);

  Subtype = 0xFF;
  Rev2    = 0xFF;
  RtSts   = 0xFF;
  Old     = 0xFF;
  MsmSpmiRead8 (Apid, PON_PERPH_SUBTYPE, &Subtype);
  MsmSpmiRead8 (Apid, PON_REVISION2, &Rev2);
  MsmSpmiRead8 (Apid, PON_RT_STS, &RtSts);
  MsmSpmiRead8 (Apid, PON_SOFT_RB_SPARE, &Old);
  Values[0] = Subtype;
  Values[1] = Rev2;
  Values[2] = RtSts;
  Values[3] = Old;
  MsmResetPrint (L"[reset] subtype rev2 rsts spare", Values, 4);

  ImemBefore = MmioRead32 (MSM8953_IMEM_RESTART_REASON);
  Values[0]  = ImemBefore;
  MsmResetPrint (L"[reset] imem_before", Values, 1);
#endif

  MmioWrite32 (MSM8953_IMEM_RESTART_REASON, Imem);

  if (Apid >= 0) {
    Old = 0;
    if (!EFI_ERROR (MsmSpmiRead8 (Apid, PON_SOFT_RB_SPARE, &Old))) {
      New      = (UINT8) ((Old & 0x03U) | (Reason << 2));
      WrStatus = MsmSpmiWrite8 (Apid, PON_SOFT_RB_SPARE, New, &Status);

#if TISSOT_RESET_DIAG
      Back = 0xFF;
      MsmSpmiRead8 (Apid, PON_SOFT_RB_SPARE, &Back);
      Values[0] = New;
      Values[1] = Status;
      Values[2] = (UINT32) WrStatus;
      Values[3] = Back;
      MsmResetPrint (L"[reset] spare_new arb_status efistatus spare_readback", Values, 4);

      ImemAfter = MmioRead32 (MSM8953_IMEM_RESTART_REASON);
      Values[0] = ImemAfter;
      Values[1] = Imem;
      MsmResetPrint (L"[reset] imem_after expected", Values, 2);
#endif
    }
  }

#if TISSOT_RESET_DIAG
  Ctl  = 0xFF;
  Ctl2 = 0xFF;
  MsmSpmiRead8 (Apid, PON_PS_HOLD_RST_CTL, &Ctl);
  MsmSpmiRead8 (Apid, PON_PS_HOLD_RST_CTL2, &Ctl2);
  Values[0] = Ctl;
  Values[1] = Ctl2;
  MsmResetPrint (L"[reset] pshold_ctl_before ctl2_before", Values, 2);
#endif

  MsmConfigurePsHoldReset (Apid);

#if TISSOT_RESET_DIAG
  Ctl  = 0xFF;
  Ctl2 = 0xFF;
  MsmSpmiRead8 (Apid, PON_PS_HOLD_RST_CTL, &Ctl);
  MsmSpmiRead8 (Apid, PON_PS_HOLD_RST_CTL2, &Ctl2);
  Values[0] = Ctl;
  Values[1] = Ctl2;
  MsmResetPrint (L"[reset] pshold_ctl_after ctl2_after", Values, 2);
  MsmResetPrint (L"[reset] stalling 30s - photograph this screen", Values, 0);
  MsmResetDelay (30 * 1000 * 1000);
#endif

  DEBUG ((DEBUG_INFO, "MSM8953 reset reason %d (IMEM %08x)\n", Reason, Imem));
}

/**
  This function causes a system-wide reset (cold reset), in which
  all circuitry within the system returns to its initial state. This type of reset
  is asynchronous to system operation and operates without regard to
  cycle boundaries.

  If this function returns, it means that the system does not support cold reset.
**/
VOID
EFIAPI
ResetCold (
  VOID
  )
{
  // MSM8953 hardware reset: assert PS_HOLD low.  This should never return.
  MmioWrite32 (MSM8953_PS_HOLD_BASE, 0);

  // Fallback for platforms where the PS_HOLD write is not effective.
  ArmCallSmc0 (ARM_SMC_ID_PSCI_SYSTEM_RESET, NULL, NULL, NULL);

  // Neither mechanism reset the machine.  Do not pretend ResetSystem()
  // succeeded -- halting here is safer than continuing with stale runtime
  // services and dropping back into the firmware UI.
  CpuDeadLoop ();
}

/**
  This function causes a system-wide initialization (warm reset), in which all processors
  are set to their initial state. Pending cycles are not corrupted.

  If this function returns, it means that the system does not support warm reset.
**/
VOID
EFIAPI
ResetWarm (
  VOID
  )
{
  UINTN  Arg1;
  UINTN  Ret;

  Arg1 = ARM_SMC_ID_PSCI_SYSTEM_RESET2_AARCH64;

  // Is SYSTEM_RESET2 supported?
  Ret = ArmCallSmc0 (ARM_SMC_ID_PSCI_FEATURES, &Arg1, NULL, NULL);
  if (Ret == ARM_SMC_PSCI_RET_SUCCESS) {
    // Send PSCI SYSTEM_RESET2 command
    ArmCallSmc0 (Arg1, NULL, NULL, NULL);
  } else {
    // Map a warm reset into a cold reset
    DEBUG ((
      DEBUG_INFO,
      "Warm reboot not supported by platform, issuing cold reboot\n"
      ));
    ResetCold ();
  }
}

/**
  This function causes the system to enter a power state equivalent
  to the ACPI G2/S5 or G3 states.

  If this function returns, it means that the system does not support shutdown reset.
**/
VOID
EFIAPI
ResetShutdown (
  VOID
  )
{
  // Send a PSCI 0.2 SYSTEM_OFF command
  ArmCallSmc0 (ARM_SMC_ID_PSCI_SYSTEM_OFF, NULL, NULL, NULL);
}

/**
  This function causes a systemwide reset. The exact type of the reset is
  defined by the EFI_GUID that follows the Null-terminated Unicode string passed
  into ResetData. If the platform does not recognize the EFI_GUID in ResetData
  the platform must pick a supported reset type to perform.The platform may
  optionally log the parameters from any non-normal reset that occurs.

  @param[in]  DataSize   The size, in bytes, of ResetData.
  @param[in]  ResetData  The data buffer starts with a Null-terminated string,
                         followed by the EFI_GUID.
**/
VOID
EFIAPI
ResetPlatformSpecific (
  IN UINTN  DataSize,
  IN VOID   *ResetData
  )
{
  // Map the platform specific reset as reboot
  ResetCold ();
}

/**
  The ResetSystem function resets the entire platform.

  @param[in] ResetType      The type of reset to perform.
  @param[in] ResetStatus    The status code for the reset.
  @param[in] DataSize       The size, in bytes, of ResetData.
  @param[in] ResetData      For a ResetType of EfiResetCold, EfiResetWarm, or EfiResetShutdown
                            the data buffer starts with a Null-terminated string, optionally
                            followed by additional binary data. The string is a description
                            that the caller may use to further indicate the reason for the
                            system reset.
**/
VOID
EFIAPI
ResetSystem (
  IN EFI_RESET_TYPE  ResetType,
  IN EFI_STATUS      ResetStatus,
  IN UINTN           DataSize,
  IN VOID            *ResetData OPTIONAL
  )
{
  ResetSystemSetRebootReason (DataSize, ResetData);

  switch (ResetType) {
    case EfiResetWarm:
      ResetWarm ();
      break;

    case EfiResetCold:
      ResetCold ();
      break;

    case EfiResetShutdown:
      ResetShutdown ();
      return;

    case EfiResetPlatformSpecific:
      ResetPlatformSpecific (DataSize, ResetData);
      return;

    default:
      return;
  }
}
