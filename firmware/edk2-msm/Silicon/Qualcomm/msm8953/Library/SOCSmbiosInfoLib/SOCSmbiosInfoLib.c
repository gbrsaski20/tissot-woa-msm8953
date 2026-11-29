/** @file
 * Minimal SOCSmbiosInfoLib. SMBIOS strings are not needed to reach the
 * first UEFI prompt; returning without logging keeps the first boot honest.
 **/

#include <Library/SOCSmbiosInfoLib.h>

VOID
RegisterSOCSmbiosInfo(
  SMBIOS_LOG_SMBIOS_DATA LogSmbiosData,
  EFI_SMBIOS_HANDLE      Type16
  )
{
}
