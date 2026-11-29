# TISSOT keyfix46 -- eMMC / BlockIo diagnostic.
#
# Embedded twice: once in FvMain, once in FVMAIN_COMPACT.  The UEFI Shell
# looks for startup.nsh in the directory Shell.efi was loaded from
# (Shell.c: LocateStartupScript -> GetMapFromDevicePath(ImageDevPath)), so
# a copy in each firmware volume covers fs0: and fs1:.
#
# The phone only exposes VOL_UP / VOL_DOWN / POWER(Enter) as ConIn and no
# command here supports paging, so the whole report has to fit one screen.
#
# Two deliberate choices:
#  * "dh -p" gets a raw GUID, not a protocol name.  Names go through
#    GetGuidFromStringName(), which needs the HII name table; a GUID is
#    parsed directly by ConvertStrToGuid() and cannot miss.
#      BlockIo  964E5B21-6459-11D2-8E39-00A0C969723B
#      DiskIo   CE345171-BA0B-11D2-8E4F-00A0C969723B
#  * MMIO is read with "dmem", not "mm -mmio".  "mm -mmio" needs
#    EFI_CPU_IO2_PROTOCOL, and this firmware volume has no
#    ArmPciCpuIo2Dxe, so that protocol does not exist.  "dmem" without
#    -mmio is a plain load from the identity-mapped address, which works.

echo
echo ==TISSOT-DIAG-46==
echo
echo [1] BlockIo handles -- empty means no eMMC disk at all
dh -p 964E5B21-6459-11D2-8E39-00A0C969723B
echo
echo [2] DiskIo handles -- 1 = whole disk only, 2+ = partitions found
dh -p CE345171-BA0B-11D2-8E4F-00A0C969723B
echo
echo [3] SDHCI1 registers at 0x07824900
echo   24: PRESENT_STATE(4) HOSTCTL(1) POWER(1) GAP(1) WAKE(1)
echo       CLOCK(2) TIMEOUT(1) SWRST(1) NORINT(2) ERRINT(2)
dmem 0x07824924 0x10
echo   40: CAPABILITIES low(4) high(4)
dmem 0x07824940 0x08
echo   FC: SLOTINT(2) VERSION(2)
dmem 0x078249FC 0x04
echo
echo ==END-DIAG-46==
