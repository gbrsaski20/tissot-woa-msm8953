/** @file
 * MSM8953 has no pre-built Renegade DXE stack in this tree. Keep the
 * platform hook empty for the first serial-only boot instead of loading
 * msm8998 binaries that would poke the wrong hardware.
 **/

#include <Uefi.h>
#include <Library/MsPlatformDevicesLib.h>

VOID
EFIAPI
PlatformSetup(VOID)
{
}
