DefinitionBlock ("", "DSDT", 2, "QCOMM ", "MSM8953", 0x00000001)
{
    Method (WINA, 0, NotSerialized)
    {
        If (_OSI ("Windows 2022"))
        {
            Return (0x0F)
        }

        If (_OSI ("Windows 2015"))
        {
            Return (0x0F)
        }

        Return (Zero)
    }

    Scope (_SB)
    {
        Device (CPU0)
        {
            Name (_HID, "ACPI0007" /* Processor Device */)  // _HID: Hardware ID
            Name (_UID, Zero)  // _UID: Unique ID
        }

        Device (CPU1)
        {
            Name (_HID, "ACPI0007" /* Processor Device */)  // _HID: Hardware ID
            Name (_UID, One)  // _UID: Unique ID
        }

        Device (CPU2)
        {
            Name (_HID, "ACPI0007" /* Processor Device */)  // _HID: Hardware ID
            Name (_UID, 0x02)  // _UID: Unique ID
        }

        Device (CPU3)
        {
            Name (_HID, "ACPI0007" /* Processor Device */)  // _HID: Hardware ID
            Name (_UID, 0x03)  // _UID: Unique ID
        }

        Device (CPU4)
        {
            Name (_HID, "ACPI0007" /* Processor Device */)  // _HID: Hardware ID
            Name (_UID, 0x04)  // _UID: Unique ID
        }

        Device (CPU5)
        {
            Name (_HID, "ACPI0007" /* Processor Device */)  // _HID: Hardware ID
            Name (_UID, 0x05)  // _UID: Unique ID
        }

        Device (CPU6)
        {
            Name (_HID, "ACPI0007" /* Processor Device */)  // _HID: Hardware ID
            Name (_UID, 0x06)  // _UID: Unique ID
        }

        Device (CPU7)
        {
            Name (_HID, "ACPI0007" /* Processor Device */)  // _HID: Hardware ID
            Name (_UID, 0x07)  // _UID: Unique ID
        }

        // USB host controller (DWC3 in host mode), dipetakan lewat
        // NonDiscoverablePciDeviceDxe -> xHCI.
        //
        // _CRS diambil dari DTB, bukan tebakan:
        //   dwc3@7000000  reg        = 0x07000000, 0xC8D0
        //   dwc3@7000000  interrupts = <0x0 0x8C 0x0>   -> SPI 140
        //
        // SPI 140 (0x8C) adalah interupsi inti DWC3, dan itu yang dipakai
        // xHCI di host mode. keyfix104 memakai 136 (0x88 = hs_phy_irq) yang
        // bukan jalur interupsi host, jadi controller tidak pernah memberi
        // event ke driver.
        Device (USB0)
        {
            Name (_HID, "QCOM2430")   // V3: butuh driver qcusb*
            Name (_CID, "PNP0D15")
            Name (_UID, Zero)
            Name (_CCA, Zero)        // bus master non-coherent
            Name (_CRS, ResourceTemplate ()
            {
                Memory32Fixed (ReadWrite, 0x07000000, 0x0000C8D0)
                Interrupt (ResourceConsumer, Level, ActiveHigh, Shared) { 140 }
            })
            Name (_STA, 0x0F)        // present, enabled, functional
        }

        Device (SDC1)
        {
            Name (_HID, "QCOM24BF")  // _HID: Hardware ID
            Name (_CID, "PNP0D40" /* SDA Standard Compliant SD Host Controller */)  // _CID: Compatible ID
            Name (_UID, Zero)  // _UID: Unique ID
            Name (_CCA, Zero)  // _CCA: Cache Coherency Attribute
            Method (_CRS, 0, NotSerialized)  // _CRS: Current Resource Settings
            {
                Name (RBUF, Buffer (0x17)
                {
                    /* 0000 */  0x86, 0x09, 0x00, 0x01, 0x00, 0x49, 0x82, 0x07,  // .....I..
                    /* 0008 */  0x00, 0x05, 0x00, 0x00, 0x89, 0x06, 0x00, 0x01,  // ........
                    /* 0010 */  0x01, 0x9B, 0x00, 0x00, 0x00, 0x79, 0x00         // .....y.
                })
                Return (RBUF) /* \_SB_.SDC1._CRS.RBUF */
            }

            Device (EMMC)
            {
                Method (_ADR, 0, NotSerialized)  // _ADR: Address
                {
                    Return (0x08)
                }

                Method (_RMV, 0, NotSerialized)  // _RMV: Removal Status
                {
                    Return (Zero)
                    Noop
                    Noop
                    Noop
                }
            }

            Method (_STA, 0, NotSerialized)  // _STA: Status
            {
                Return (0x0F)
            }
        }

        Device (GIO0)
        {
            Name (_HID, "QCOM0217")  // _HID: Hardware ID
            Name (_UID, Zero)  // _UID: Unique ID
            Name (_CCA, Zero)  // _CCA: Cache Coherency Attribute
            Method (_CRS, 0, NotSerialized)  // _CRS: Current Resource Settings
            {
                Name (RBUF, Buffer (0x02)
                {
                     0x79, 0x00                                       // y.
                })
                Return (RBUF) /* \_SB_.GIO0._CRS.RBUF */
            }

            Method (_STA, 0, NotSerialized)  // _STA: Status
            {
                Return (Zero)
            }
        }

        Device (IC13)
        {
            Name (_HID, "QCOM0220")  // _HID: Hardware ID
            Name (_UID, 0x03)  // _UID: Unique ID
            Name (_CCA, Zero)  // _CCA: Cache Coherency Attribute
            Method (_CRS, 0, NotSerialized)  // _CRS: Current Resource Settings
            {
                Name (RBUF, Buffer (0x17)
                {
                    /* 0000 */  0x86, 0x09, 0x00, 0x01, 0x00, 0x70, 0x8B, 0x07,  // .....p..
                    /* 0008 */  0x00, 0x06, 0x00, 0x00, 0x89, 0x06, 0x00, 0x01,  // ........
                    /* 0010 */  0x01, 0x81, 0x00, 0x00, 0x00, 0x79, 0x00         // .....y.
                })
                Return (RBUF) /* \_SB_.IC13._CRS.RBUF */
            }

            Method (_STA, 0, NotSerialized)  // _STA: Status
            {
                Return (Zero)
            }
        }
    }
}

