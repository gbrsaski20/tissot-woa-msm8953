## MSM8953 SoC platform description for the first UEFI boot.
## Hardware values are from evidence/msm8953*.dts and evidence/tissot-iomem.txt.
## No SDM845/MSM8998 register addresses are copied.

DEFINE SERIAL_PORT_LIB = Silicon/Qualcomm/msm8953/Library/Msm8953UartSerialPortLib/Msm8953UartSerialPortLib.inf
# First boot is serial-only. SimpleInit is still needed for its DEC (DTB/PCD
# declarations used by PrePi), but its GUI/libs are not built here.
DEFINE USE_SIMPLEINIT = 0

[Defines]
  SOC_PLATFORM            = MSM8953
  USE_PHYSICAL_TIMER      = TRUE

!include Silicon/Qualcomm/QcomPkg/QcomCommonDsc.inc

[PcdsFixedAtBuild.common]
  # Measured system RAM: 0x10000000-0x849fffff, 0x86800000-0x86bfffff,
  # 0x8ef00000-0xffffffff. The explicit map lives in PlatformMemoryMapLib.
  gArmTokenSpaceGuid.PcdSystemMemoryBase|0x10000000
  gArmTokenSpaceGuid.PcdSystemMemorySize|0xF0000000

  # Keep vectors, stack and DXE heap above ramoops (0x9ff00000) and below FD.
  gArmTokenSpaceGuid.PcdCpuVectorBaseAddress|0xBFF00000
  gEmbeddedTokenSpaceGuid.PcdPrePiStackBase|0xBFF10000
  gEmbeddedTokenSpaceGuid.PcdPrePiStackSize|0x00040000
  gQcomTokenSpaceGuid.PcdUefiMemPoolBase|0xA0000000
  gQcomTokenSpaceGuid.PcdUefiMemPoolSize|0x10000000

  # UARTDM 1.4, measured from both mainline DTS and /proc/cmdline.
  gQcomTokenSpaceGuid.PcdDebugUartPortBase|0x78af000

  # qcom,msm-qgic2: distributor at 0x0b000000, CPU interface at 0x0b002000.
  gArmTokenSpaceGuid.PcdGicDistributorBase|0x0B000000
  gArmTokenSpaceGuid.PcdGicInterruptInterfaceBase|0x0B002000
  gArmTokenSpaceGuid.PcdGicRedistributorsBase|0x00000000

  gArmTokenSpaceGuid.PcdArmArchTimerFreqInHz|19200000
  gArmTokenSpaceGuid.PcdArmArchTimerSecIntrNum|17
  gArmTokenSpaceGuid.PcdArmArchTimerIntrNum|18
  gEmbeddedTokenSpaceGuid.PcdPrePiCpuIoSize|44
  gArmPlatformTokenSpaceGuid.PcdCoreCount|8
  gArmPlatformTokenSpaceGuid.PcdClusterCount|1

  gEfiMdeModulePkgTokenSpaceGuid.PcdAcpiDefaultOemRevision|0x00008953

  # No framebuffer driver is installed in the first boot. These satisfy INF
  # references only; the panel is qcom,mdss_dsi_otm1911_fhd_video (1080x1920).
  gQcomTokenSpaceGuid.PcdMipiFrameBufferAddress|0x90001000
  gQcomTokenSpaceGuid.PcdMipiFrameBufferWidth|1080
  gQcomTokenSpaceGuid.PcdMipiFrameBufferHeight|1920
  gQcomTokenSpaceGuid.PcdMipiFrameBufferPixelBpp|24

  # PrePi stores the DTB pointer passed by LK here.
  gSimpleInitTokenSpaceGuid.PcdDeviceTreeStore|0x83300000
  gSimpleInitTokenSpaceGuid.PcdLoggerdUseConsole|FALSE

[LibraryClasses.common]
  PlatformMemoryMapLib|Platform/$(VENDOR_NAME)/msm8953/Library/$(PLATFORM_NAME)/PlatformMemoryMapLib/PlatformMemoryMapLib.inf
  PlatformPeiLib|Silicon/Qualcomm/msm8953/Library/PlatformPeiLib/PlatformPeiLib.inf
  PlatformPrePiLib|Silicon/Qualcomm/msm8953/Library/PlatformPrePiLib/PlatformPrePiLib.inf
  AslUpdateLib|Silicon/Qualcomm/QcomPkg/Library/DxeAslUpdateLib/DxeAslUpdateLib.inf
  MsPlatformDevicesLib|Silicon/Qualcomm/msm8953/Library/MsPlatformDevicesLib/MsPlatformDevicesLib.inf
  SOCSmbiosInfoLib|Silicon/Qualcomm/msm8953/Library/SOCSmbiosInfoLib/SOCSmbiosInfoLib.inf
  SerialPortLib|$(SERIAL_PORT_LIB)
  # PrePi and the DT loader need UFDT; keep this small lib without pulling in
  # the whole SimpleInit GUI stack.
  UfdtLib|GPLDrivers/Library/SimpleInit/libs/libufdt/UfdtLib.inf
  SimpleInitLib|GPLDrivers/Library/SimpleInit/src/lib/SimpleInitLib.inf
  SimpleInitCompatible|GPLDrivers/Library/SimpleInit/libs/compatible/SimpleInitCompatible.inf
