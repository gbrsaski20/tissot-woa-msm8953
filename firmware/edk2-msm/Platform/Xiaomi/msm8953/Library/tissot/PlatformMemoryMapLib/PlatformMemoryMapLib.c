#include <Library/BaseLib.h>
#include <Library/PlatformMemoryMapLib.h>

/*
 * tissot memory map, derived from:
 *   - /proc/iomem captured in evidence/tissot-iomem.txt
 *   - mainline msm8953.dtsi / msm8953-xiaomi-tissot.dts reserved-memory nodes
 *
 * Regions are deliberately explicit: no SDM845 addresses are copied, and
 * ramoops at 0x9ff00000 is excluded.
 */
static ARM_MEMORY_REGION_DESCRIPTOR_EX gDeviceMemoryDescriptorEx[] = {
    /* Name               Address     Length      HobOption        ResourceAttribute    ArmAttributes
                                                          ResourceType          MemoryType */

    /* Measured System RAM: 0x10000000-0x849fffff */
    {"RAM Partition",     0x10000000, 0x74A00000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"FDT Store",         0x83300000, 0x00001000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    /* qseecom@84a00000, no-map in mainline DTS */
    {"QSEECOM",           0x84A00000, 0x01900000, NoHob,  SYS_MEM, SYS_MEM_CAP, Reserv, UNCACHED_UNBUFFERED_XN},
    /* Measured System RAM island: 0x86800000-0x86bfffff */
    {"RAM Island",        0x86800000, 0x00400000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    /* mpss/adsp/wcnss no-map regions from mainline DTS */
    {"MPSS",              0x86C00000, 0x06A00000, NoHob,  SYS_MEM, SYS_MEM_CAP, Reserv, UNCACHED_UNBUFFERED_XN},
    {"ADSP FW",           0x8D600000, 0x01200000, NoHob,  SYS_MEM, SYS_MEM_CAP, Reserv, UNCACHED_UNBUFFERED_XN},
    {"WCNSS FW",          0x8E800000, 0x00700000, NoHob,  SYS_MEM, SYS_MEM_CAP, Reserv, UNCACHED_UNBUFFERED_XN},

    /* Measured System RAM: 0x8ef00000-0xffffffff, carved around no-map regions */
    {"RAM HLOS 3",        0x8EF00000, 0x01100000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"DFPS Data",         0x90000000, 0x00001000, NoHob,  SYS_MEM, SYS_MEM_CAP, Reserv, UNCACHED_UNBUFFERED_XN},
    {"Continuity Splash", 0x90001000, 0x013FF000, NoHob,  SYS_MEM, SYS_MEM_CAP, Reserv, WRITE_THROUGH_XN},
    {"Venus",             0x91400000, 0x00700000, NoHob,  SYS_MEM, SYS_MEM_CAP, Reserv, UNCACHED_UNBUFFERED_XN},
    {"MBA",               0x92000000, 0x00100000, NoHob,  SYS_MEM, SYS_MEM_CAP, Reserv, UNCACHED_UNBUFFERED_XN},
    {"RAM HLOS 4",        0x92100000, 0x0DE00000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    /* ramoops@9ff00000 from device DTS: never hand this to UEFI */
    {"Ramoops",           0x9FF00000, 0x00100000, NoHob,  MEM_RES, INITIALIZED, Reserv, UNCACHED_UNBUFFERED_XN},

    /* UEFI heap, stack, vectors and FD all sit above ramoops */
    {"DXE Heap",          0xA0000000, 0x10000000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN},
    {"CPU Vectors",       0xBFF00000, 0x00001000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},
    {"MMU PageTables",    0xBFF01000, 0x00004000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"UEFI Stack",        0xBFF10000, 0x00040000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK_XN},
    {"UEFI FD",           0xC0000000, 0x00800000, AddMem, SYS_MEM, SYS_MEM_CAP, BsData, WRITE_BACK},

    /* MMIO from captured /proc/iomem and mainline DTS */
    {"Boot Config",       0x00070000, 0x00010000, AddDev, MMAP_IO, UNCACHEABLE, MmIO,   NS_DEVICE},
    {"TLMM",              0x01000000, 0x00300000, AddDev, MMAP_IO, UNCACHEABLE, MmIO,   NS_DEVICE},
    {"GCC",               0x01800000, 0x00100000, AddDev, MMAP_IO, UNCACHEABLE, MmIO,   NS_DEVICE},
    {"MDSS",              0x01A00000, 0x00100000, AddDev, MMAP_IO, UNCACHEABLE, MmIO,   NS_DEVICE},
    {"USB",               0x07000000, 0x00020000, AddDev, MMAP_IO, UNCACHEABLE, MmIO,   NS_DEVICE},
    {"SDHC1",             0x07824000, 0x00002000, AddDev, MMAP_IO, UNCACHEABLE, MmIO,   NS_DEVICE},
    {"UARTDM",            0x078AF000, 0x00001000, AddDev, MMAP_IO, UNCACHEABLE, MmIO,   NS_DEVICE},
    {"GICD",              0x0B000000, 0x00001000, AddDev, MMAP_IO, UNCACHEABLE, MmIO,   NS_DEVICE},
    {"GICC",              0x0B002000, 0x00001000, AddDev, MMAP_IO, UNCACHEABLE, MmIO,   NS_DEVICE},
    {"Watchdog",          0x0B017000, 0x00001000, AddDev, MMAP_IO, UNCACHEABLE, MmIO,   NS_DEVICE},
    /*
     * SPMI PMIC arbiter v2.  DTB /soc/qcom,spmi@200f000:
     *   core 0x0200F000/0x1000, cnfg 0x0200A000/0x2100,
     *   chnls 0x02400000/0x800000, obsrvr 0x02C00000/0x800000.
     * One 2 MB-aligned window covers all four (same shape as the
     * "PMIC ARB SPMI" entry on the msm8998 map), so the page tables keep
     * using 2 MB block descriptors and need no extra L3 tables.
     * TissotUsbDxe needs it to turn on PMI8940's OTG boost for VBUS.
     */
    {"PMIC ARB SPMI",     0x02000000, 0x01400000, AddDev, MMAP_IO, UNCACHEABLE, MmIO,   NS_DEVICE},

    /* Terminator for MMU */
    {"Terminator", 0, 0, 0, 0, 0, 0, 0}};

ARM_MEMORY_REGION_DESCRIPTOR_EX *GetPlatformMemoryMap(VOID)
{
  return gDeviceMemoryDescriptorEx;
}
