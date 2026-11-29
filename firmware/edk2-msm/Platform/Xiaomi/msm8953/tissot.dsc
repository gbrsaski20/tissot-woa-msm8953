[Defines]
  VENDOR_NAME                    = Xiaomi
  PLATFORM_NAME                  = tissot
  PLATFORM_GUID                  = 6e4b1a90-2f7d-4c83-9a15-8d0c6f3b7e21
  PLATFORM_VERSION               = 0.1
  DSC_SPECIFICATION              = 0x00010019
  OUTPUT_DIRECTORY               = Build/$(PLATFORM_NAME)
  SUPPORTED_ARCHITECTURES        = AARCH64
  BUILD_TARGETS                  = DEBUG|RELEASE|NOOPT
  SKUID_IDENTIFIER               = DEFAULT
  FLASH_DEFINITION               = Platform/Qualcomm/msm8953/msm8953.fdf
  DEVICE_DXE_FV_COMPONENTS       = Platform/Xiaomi/msm8953/tissot.fdf.inc

!include Platform/Qualcomm/msm8953/msm8953.dsc

[BuildOptions.common]
  # Zig's clang enables -Wdate-time by default, and EDK2 promotes warnings to
  # errors with -Werror. PlatformSmbiosDxe embeds __DATE__ as the SMBIOS BIOS
  # release date, which is legal C but trips that warning. Firmware builds are
  # not reproducible anyway, so keep the behaviour and silence the diagnostic.
  GCC:*_*_AARCH64_CC_FLAGS = -Wno-date-time

[PcdsFixedAtBuild.common]
  gSimpleInitTokenSpaceGuid.PcdGuiDefaultDPI|300

  gRenegadePkgTokenSpaceGuid.PcdDeviceVendor|"Xiaomi"
  gRenegadePkgTokenSpaceGuid.PcdDeviceProduct|"Mi A1"
  gRenegadePkgTokenSpaceGuid.PcdDeviceCodeName|"tissot"

[Components.common]
  Platform/Xiaomi/msm8953/TissotSdccDxe/TissotSdccDxe.inf
  MdeModulePkg/Bus/Pci/NonDiscoverablePciDeviceDxe/NonDiscoverablePciDeviceDxe.inf
  MdeModulePkg/Bus/Pci/SdMmcPciHcDxe/SdMmcPciHcDxe.inf
  MdeModulePkg/Bus/Sd/EmmcDxe/EmmcDxe.inf
  Platform/Xiaomi/msm8953/TissotEmmcDiagDxe/TissotEmmcDiagDxe.inf

  Platform/Xiaomi/msm8953/TissotUsbDxe/TissotUsbDxe.inf
  MdeModulePkg/Bus/Pci/XhciDxe/XhciDxe.inf
  MdeModulePkg/Bus/Usb/UsbBusDxe/UsbBusDxe.inf
  MdeModulePkg/Bus/Usb/UsbKbDxe/UsbKbDxe.inf
  MdeModulePkg/Bus/Usb/UsbMouseDxe/UsbMouseDxe.inf
  MdeModulePkg/Bus/Usb/UsbMassStorageDxe/UsbMassStorageDxe.inf
