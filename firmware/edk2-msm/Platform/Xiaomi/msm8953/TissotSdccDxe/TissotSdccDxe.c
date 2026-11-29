/** @file
  Register the MSM8953 SDCC1 (eMMC) host controller as a non-discoverable
  SDHCI device so that MdeModulePkg's SdMmcPciHcDxe can bind to it.

  Evidence for the register window (Platform/Xiaomi/msm8953/FdtBlob_compat/
  tissot.dtb, node /soc/sdhci@7824900):

      reg = <0x07824900 0x500>,   // hc_mem   -> the SDHCI register block
            <0x07824000 0x800>,   // core_mem -> vendor DLL/core, not used here
            <0x07824e00 0x200>,   // cmdq_mem -> command queue, not used here
            <0x0119d000 0x004>;   // ice_mem  -> inline crypto, not used here

  Only hc_mem is exposed.  It is exactly 0x500 bytes: the command-queue block
  starts immediately after it, so advertising a larger window would let the
  SDHCI driver touch registers that belong to another function.

  Everything else the controller needs (GCC iface/core clocks, TLMM pinmux,
  VDD/VCCQ regulators at 1.8 V) is left exactly as the bootloader programmed
  it.  This driver deliberately performs no vendor-specific bring-up.

  Copyright (c) 2026, Tissot UEFI project.

  SPDX-License-Identifier: BSD-2-Clause-Patent

**/

#include <Uefi.h>

#include <Library/DebugLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/NonDiscoverableDeviceRegistrationLib.h>

//
// /soc/sdhci@7824900 -> "hc_mem", size 0x500
//
#define TISSOT_SDCC1_HC_BASE  0x07824900U
#define TISSOT_SDCC1_HC_SIZE  0x00000500U

/**
  Entry point: publish SDCC1 as a non-discoverable SDHCI controller.

  @param[in]  ImageHandle  The firmware allocated handle for the EFI image.
  @param[in]  SystemTable  A pointer to the EFI System Table.

  @retval EFI_SUCCESS      The device was registered.
  @retval Others           Registration failed; SdMmcPciHcDxe will not bind.

**/
EFI_STATUS
EFIAPI
TissotSdccDxeEntryPoint (
  IN EFI_HANDLE        ImageHandle,
  IN EFI_SYSTEM_TABLE  *SystemTable
  )
{
  EFI_STATUS  Status;

  DEBUG ((
    DEBUG_INFO,
    "TissotSdccDxe: SDCC1 hc_mem 0x%08x (0x%x bytes) -> non-discoverable SDHCI\n",
    TISSOT_SDCC1_HC_BASE,
    TISSOT_SDCC1_HC_SIZE
    ));

  Status = RegisterNonDiscoverableMmioDevice (
             NonDiscoverableDeviceTypeSdhci,
             NonDiscoverableDeviceDmaTypeNonCoherent,
             NULL,
             NULL,
             1,
             (UINTN)TISSOT_SDCC1_HC_BASE,
             (UINTN)TISSOT_SDCC1_HC_SIZE
             );

  DEBUG ((DEBUG_INFO, "TissotSdccDxe: RegisterNonDiscoverableMmioDevice -> %r\n", Status));

  //
  // Returning an error here is not fatal for the rest of the firmware, but it
  // does mean no eMMC BlockIo will ever appear.  Keep the status so it shows
  // up in the dispatch log.
  //
  return Status;
}
