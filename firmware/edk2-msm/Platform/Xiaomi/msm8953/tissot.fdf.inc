// Mainline/tissot device tree captured from the running device.
// DtPlatformDxe installs this blob; MemoryInitPeiLib also uses the DTB passed
// by LK through PcdDeviceTreeStore.
FILE FREEFORM = 25462CDA-221F-47DF-AC1D-259CFAA4E326 {
  SECTION RAW = Platform/Xiaomi/msm8953/FdtBlob_compat/tissot.dtb
}

# Volume-up (TLMM GPIO 85, active low) as ConIn for the shell / UiApp menu.
INF Platform/Xiaomi/msm8953/TissotKeyDxe/TissotKeyDxe.inf

# eMMC on SDCC1: describe the SDHCI controller, wrap it as PCI, then produce
# SD_MMC_PASS_THRU and finally BlockIo for PartitionDxe/Fat.
INF Platform/Xiaomi/msm8953/TissotSdccDxe/TissotSdccDxe.inf
INF MdeModulePkg/Bus/Pci/NonDiscoverablePciDeviceDxe/NonDiscoverablePciDeviceDxe.inf
INF MdeModulePkg/Bus/Pci/SdMmcPciHcDxe/SdMmcPciHcDxe.inf
INF MdeModulePkg/Bus/Sd/EmmcDxe/EmmcDxe.inf

# On-screen eMMC status: draws the three bring-up facts on the panel and
# halts, because there is no working input to type "drivers" / "map -r".
INF Platform/Xiaomi/msm8953/TissotEmmcDiagDxe/TissotEmmcDiagDxe.inf

# USB host.  TissotUsbDxe initialises the QUSB2 PHY and forces the DWC3 core
# into host mode, then registers the xHCI MMIO window as a non-discoverable
# PCI device so the generic XhciDxe binds to it.  UsbKbDxe then publishes a
# SimpleTextIn handle for a USB keyboard.
INF Platform/Xiaomi/msm8953/TissotUsbDxe/TissotUsbDxe.inf
INF MdeModulePkg/Bus/Pci/XhciDxe/XhciDxe.inf
INF MdeModulePkg/Bus/Usb/UsbBusDxe/UsbBusDxe.inf
INF MdeModulePkg/Bus/Usb/UsbKbDxe/UsbKbDxe.inf
INF MdeModulePkg/Bus/Usb/UsbMouseDxe/UsbMouseDxe.inf
INF MdeModulePkg/Bus/Usb/UsbMassStorageDxe/UsbMassStorageDxe.inf
