#include <Library/PcdLib.h>
#include <Library/DebugLib.h>
#include <Library/SerialPortLib.h>
#include <Library/PrintLib.h>
#include <Library/BaseLib.h>
#include <Library/PlatformPrePiLib.h>

/*
 * Do not touch the MSM8953 watchdog here. LK has already initialised UARTDM
 * 1.4 at 0x78af000, so the first boot only needs to announce itself.
 */
VOID
EFIAPI
PlatformInitialize(VOID)
{
  SerialPortInitialize();

  DEBUG((EFI_D_INFO, "\nRenegade Project edk2-msm (AArch64, MSM8953)\n"));
  DEBUG(
      (EFI_D_INFO, "Firmware version %s\n\n",
       (CHAR16 *)PcdGetPtr(PcdFirmwareVersionString)));
}
