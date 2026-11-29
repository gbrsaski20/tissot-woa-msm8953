/** @file
  TissotUsbDxe -- bring the MSM8953 DWC3 controller up as an xHCI HOST.

  The image already contains UsbBusDxe / UsbMouseDxe / UsbMassStorageDxe, but
  no host controller driver and no keyboard driver.  This driver:

    1. enables the 5 V VBUS rail by asking PMI8940's SMB charger boost for
       OTG mode over SPMI (the DWC3 core has no VBUS switch of its own, so
       without this step a peripheral stays completely unpowered),
    2. initialises the QUSB2 HS PHY (0x00079000) using the init sequence from
       the device tree (qcom,qusb-phy-init-seq),
    3. resets the DWC3 core and forces GCTL.PrtCapDir = HOST,
    4. registers the xHCI MMIO window as a NON_DISCOVERABLE xHCI device so
       NonDiscoverablePciDeviceDxe exposes a PCI-like device and XhciDxe binds.

  There is no serial console on this device.  All results are painted on the
  frame buffer with GOP->Blt(), following TissotDiagDraw() in TissotKeyDxe.c.

  SPDX-License-Identifier: BSD-2-Clause-Patent
**/

#include <Uefi.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiLib.h>
#include <Library/IoLib.h>
#include <Library/DebugLib.h>
#include <Library/NonDiscoverableDeviceRegistrationLib.h>
#include <Protocol/GraphicsOutput.h>
#include <Protocol/UsbIo.h>

//
// DTB: /soc/ssusb@7000000/dwc3@7000000
//   reg = <0x07000000 0xC8D0>
// DTB: /soc/qusb@79000
//   reg = <0x00079000 0x180 ...>
//
#define DWC3_BASE                 0x07000000UL
#define DWC3_SIZE                 0x0000C8D0UL
#define QUSB2_BASE                0x00079000UL

//
// DWC3 global registers (Linux drivers/usb/dwc3/core.h)
//
#define DWC3_GCTL                 0xC110
#define DWC3_GCTL_PRTCAP_OTG      0
#define DWC3_GCTL_PRTCAP_HOST     1
#define DWC3_GCTL_PRTCAPDIR(n)    ((n) << 12)
#define DWC3_GCTL_CORESOFTRESET   BIT11
#define DWC3_GSNPSID              0xC120
#define DWC3_GUSB2PHYCFG0         0xC200
#define DWC3_GUSB2PHYCFG_SUSPHY   BIT6
#define DWC3_GUSB2PHYCFG_PHYSRST  BIT31
#define DWC3_GUSB3PIPECTL0        0xC2C0

//
// xHCI view of the same BAR0 after PRTCAPDIR = HOST
//
#define XHCI_CAPLENGTH            0x00
#define XHCI_HCIVERSION           0x02
#define XHCI_USBSTS_HALTED        BIT0

//
// QUSB2 PHY registers (msm8996 layout, which matches the tissot DTB
// qcom,qusb-phy-init-seq exactly).  Linux phy-qcom-qusb2.c:
//   PLL_STATUS = 0x38, PLL_LOCKED = BIT(5)
//   PORT_POWERDOWN = 0xB4, POWER_DOWN = BIT(0), FREEZIO_N = BIT(1),
//                           CLAMP_N_EN = BIT(5)
//   PLL_TEST = 0x04, CLK_REF_SEL = BIT(7)
//
#define QUSB_PLL_TEST             0x04
#define QUSB_PLL_TEST_CLK_REF_SEL BIT7
#define QUSB_PLL_STATUS           0x38
#define QUSB_PLL_LOCKED           BIT5
#define QUSB_PORT_POWERDOWN       0xB4
#define QUSB_PWR_CLAMP_N_EN       BIT5
#define QUSB_PWR_FREEZIO_N        BIT1
#define QUSB_PWR_POWER_DOWN       BIT0

//
// qcom,qusb-phy-init-seq from full/tissot.dtb -- pairs are {value, offset}.
// Verified independently with 02-scripts/fdt_props.py.
//
STATIC CONST UINT32 mQusbInit[][2] = {
  { 0xF8, 0x80 },
  { 0xB3, 0x84 },
  { 0x83, 0x88 },
  { 0xC0, 0x8C },
  { 0x14, 0x9C },
  { 0x30, 0x08 },
  { 0x79, 0x0C },
  { 0x21, 0x10 },
  { 0x00, 0x90 },
  { 0x9F, 0x1C },
  { 0x00, 0x18 }
};

//
// SPMI PMIC arbiter v2.  DTB: /soc/qcom,spmi@200f000
//   reg-names = core, chnls, obsrvr, intr, cnfg
//   qcom,pmic-arb-ee = 0, qcom,pmic-arb-max-peripherals = 0x100
//
// Access path reproduced from drivers/spmi/spmi-pmic-arb.c (v2 ops):
//   APID map table   core  + 0x800 + 4*apid   -> bits [19:8] = PPID
//   ownership table  cnfg  + 0x700 + 4*apid   -> bits [2:0]  = owner EE
//   channel window   0x8000*apid + 0x1000*ee
//   write cmd/data   chnls + window, status polled on chnls
//   read  cmd        obsrvr + window, data in RDATA0 on obsrvr
//   cmd word         (opc << 27) | ((addr & 0xFF) << 4) | (bc & 7)
//   PPID             (sid << 8) | (addr >> 8)
//
#define SPMI_CORE_BASE            0x0200F000UL
#define SPMI_CHNLS_BASE           0x02400000UL
#define SPMI_OBSRVR_BASE          0x02C00000UL
#define SPMI_CNFG_BASE            0x0200A000UL
#define SPMI_EE                   0
#define SPMI_MAX_APID             512

#define SPMI_ARB_CMD              0x00
#define SPMI_ARB_STATUS           0x08
#define SPMI_ARB_WDATA0           0x10
#define SPMI_ARB_RDATA0           0x18

#define SPMI_ARB_STATUS_DONE      BIT0
#define SPMI_ARB_STATUS_FAILURE   BIT1
#define SPMI_ARB_STATUS_DENIED    BIT2
#define SPMI_ARB_STATUS_DROPPED   BIT3

#define SPMI_ARB_OP_READ          15
#define SPMI_ARB_OP_WRITE         14

#define SPMI_CHAN_MAP_OFF(n)      (0x800 + 4 * (n))
#define SPMI_CHAN_WINDOW(apid)    (0x8000 * (apid) + 0x1000 * SPMI_EE)
#define SPMI_PPID(sid, addr)      ((UINT16) (((UINT16) (sid) << 8) | ((UINT16) (addr) >> 8)))

//
// PMI8940 SMB charger.  DTB: /soc/qcom,spmi@200f000/qcom,pmi8940@2
//   qcom,otg@1100 -> otg_base, qcom,bat-if@1200 -> bat_if_base
// qpnp-smbcharger.c enables the 5 V OTG boost with exactly two writes:
//   otg_base + OTG_TRIM6 (0xF6)  |= TR_ENB_SKIP_BIT (secure, unlock 0xA5 @0xD0)
//   bat_if_base + CMD_CHG_REG (0x42) |= OTG_EN_BIT
//
#define PMI8940_SID               2
#define PMI_OTG_BASE              0x1100
#define PMI_BAT_IF_BASE           0x1200
#define PMI_SEC_ACCESS_OFF        0xD0
#define PMI_SEC_ACCESS_UNLOCK     0xA5
#define PMI_OTG_TRIM6             0xF6
#define PMI_OTG_TR_ENB_SKIP_BIT   BIT2
#define PMI_CMD_CHG_REG           0x42
#define PMI_OTG_EN_BIT            BIT0

STATIC EFI_GRAPHICS_OUTPUT_PROTOCOL *mGop = NULL;
STATIC EFI_EVENT                     mDiagTimer = NULL;
STATIC UINTN                         mDiagTicks = 0;

STATIC UINT32 mGsnpsid   = 0;
STATIC UINT32 mGctl      = 0;
STATIC UINT8  mCapLength = 0;
STATIC UINT16 mHciVersion = 0;
STATIC UINT32 mUsbSts    = 0;
STATIC UINT8  mPhyStatus = 0;
STATIC UINT8  mPhyPower  = 0;
STATIC UINTN  mUsbIoCount = 0;
STATIC BOOLEAN mPhyLock   = FALSE;
STATIC BOOLEAN mCoreResetDone = FALSE;

STATIC UINT16  mSpmiApid     = 0xFFFF;
STATIC BOOLEAN mSpmiApidOk   = FALSE;
STATIC UINT32  mSpmiStatus   = 0;
STATIC BOOLEAN mOtgWriteOk   = FALSE;
STATIC BOOLEAN mCmdChgValid  = FALSE;
STATIC UINT8   mCmdChgReg    = 0;
STATIC UINT8   mOtgTrim6     = 0;

STATIC
VOID
FillRect (
  IN EFI_GRAPHICS_OUTPUT_PROTOCOL  *Gop,
  IN UINTN                          X,
  IN UINTN                          Y,
  IN UINTN                          W,
  IN UINTN                          H,
  IN UINT8                          R,
  IN UINT8                          G,
  IN UINT8                          B
  )
{
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL Pixel;

  Pixel.Red     = R;
  Pixel.Green   = G;
  Pixel.Blue    = B;
  Pixel.Reserved = 0;
  Gop->Blt (Gop, &Pixel, EfiBltVideoFill, 0, 0, X, Y, W, H, 0);
}

STATIC
VOID
Indicator (
  IN EFI_GRAPHICS_OUTPUT_PROTOCOL  *Gop,
  IN UINTN                          X,
  IN UINTN                          Y,
  IN BOOLEAN                        Pass
  )
{
  if (Pass) {
    FillRect (Gop, X, Y, 28, 28, 0xFF, 0xFF, 0xFF);
  } else {
    FillRect (Gop, X, Y, 28, 28, 0x20, 0x20, 0x20);
  }
}

STATIC
VOID
BitRow (
  IN EFI_GRAPHICS_OUTPUT_PROTOCOL  *Gop,
  IN UINTN                          Y,
  IN UINT8                          Value
  )
{
  UINTN i;

  // MSB on the left, matching the handoff convention.
  for (i = 0; i < 8; i++) {
    if ((Value >> (7 - i)) & 1) {
      FillRect (Gop, i * 10, Y, 8, 8, 0xFF, 0xFF, 0xFF);
    } else {
      FillRect (Gop, i * 10, Y, 8, 8, 0x20, 0x20, 0x20);
    }
  }
}

STATIC
VOID
DrawDiagnostics (
  VOID
  )
{
  EFI_STATUS  Status;
  EFI_HANDLE *Handles = NULL;
  UINTN       Count = 0;
  UINTN       i;
  UINT32      OpBase;
  BOOLEAN     Pass[12];

  if (mGop == NULL) {
    return;
  }

  Status = gBS->LocateHandleBuffer (
                  ByProtocol,
                  &gEfiUsbIoProtocolGuid,
                  NULL,
                  &Count,
                  &Handles
                  );
  if (!EFI_ERROR (Status)) {
    mUsbIoCount = Count;
    if (Handles != NULL) {
      gBS->FreePool (Handles);
    }
  }

  mGsnpsid   = MmioRead32 (DWC3_BASE + DWC3_GSNPSID);
  mGctl      = MmioRead32 (DWC3_BASE + DWC3_GCTL);
  mCapLength = MmioRead8  (DWC3_BASE + XHCI_CAPLENGTH);
  mHciVersion = MmioRead16 (DWC3_BASE + XHCI_HCIVERSION);
  OpBase = (mCapLength < 0x20) ? mCapLength : 0x20;
  mUsbSts    = MmioRead32 (DWC3_BASE + OpBase + 0x04);
  mPhyStatus = MmioRead8  (QUSB2_BASE + QUSB_PLL_STATUS);
  mPhyPower  = MmioRead8  (QUSB2_BASE + QUSB_PORT_POWERDOWN);

  Pass[0] = ((mGsnpsid >> 16) == 0x5533);
  Pass[1] = mCoreResetDone && ((mGctl & DWC3_GCTL_CORESOFTRESET) == 0);
  Pass[2] = ((mGctl >> 12) & 3) == DWC3_GCTL_PRTCAP_HOST;
  Pass[3] = (mHciVersion >= 0x0090) && (mHciVersion <= 0x0120);
  Pass[4] = (mUsbSts & XHCI_USBSTS_HALTED) == 0;
  Pass[5] = (mUsbIoCount >= 1);
  Pass[6] = (mUsbIoCount >= 2);
  Pass[7] = mPhyLock;

  // VBUS / OTG-boost chain.
  Pass[8]  = mSpmiApidOk;
  Pass[9]  = mOtgWriteOk &&
             ((mSpmiStatus & (SPMI_ARB_STATUS_FAILURE | SPMI_ARB_STATUS_DENIED)) == 0);
  Pass[10] = mCmdChgValid && ((mCmdChgReg & PMI_OTG_EN_BIT) != 0);
  Pass[11] = (mOtgTrim6 & PMI_OTG_TR_ENB_SKIP_BIT) != 0;

  // Row y=130: eight 28x28 indicators, pitch 36.
  for (i = 0; i < 8; i++) {
    Indicator (mGop, i * 36, 130, Pass[i]);
  }

  // Row y=170: VBUS / SPMI chain.
  for (i = 8; i < 12; i++) {
    Indicator (mGop, (i - 8) * 36, 170, Pass[i]);
  }

  // Raw bit rows, 8x8 cells, MSB left.
  BitRow (mGop, 210, (UINT8) (mGsnpsid >> 24));
  BitRow (mGop, 222, (UINT8) (mGctl >> 24));
  BitRow (mGop, 234, (UINT8) (mHciVersion & 0xFF));
  BitRow (mGop, 246, (UINT8) (mUsbSts >> 24));
  BitRow (mGop, 258, (UINT8) (((mPhyPower & QUSB_PWR_POWER_DOWN) == 0) ? BIT7 : 0) |
                        (mPhyLock ? BIT6 : 0) | (mPhyStatus & 0x3F));
  BitRow (mGop, 270, (UINT8) (mSpmiStatus & 0xFF));
  BitRow (mGop, 282, mCmdChgReg);
}

STATIC
VOID
EFIAPI
DiagTimerNotify (
  IN EFI_EVENT  Event,
  IN VOID      *Context
  )
{
  // Paint for ~60 seconds, then stop so we do not fight the GUI forever.
  if (mDiagTicks++ > 60) {
    return;
  }
  DrawDiagnostics ();
}

/**
  Initialise the QUSB2 HS PHY using the DTB init sequence.

  This mirrors qusb2_phy_init() from Linux v5.15 for the msm8996 layout:
    disable PHY -> program table -> clear POWER_DOWN -> wait -> check PLL lock.
  Clock and regulator programming is deliberately omitted: LK leaves them on
  (fastboot itself uses USB).  TCSR 0x0193F044 is not in PlatformMemoryMapLib,
  so we assume the single-ended clock scheme (CLK_REF_SEL) as in the DTB.
**/
STATIC
VOID
InitQusb2Phy (
  VOID
  )
{
  UINT32 Reg;
  UINTN  i;

  // Disable the PHY first: CLAMP_N_EN | FREEZIO_N | POWER_DOWN.
  Reg = MmioRead32 (QUSB2_BASE + QUSB_PORT_POWERDOWN);
  Reg |= (QUSB_PWR_CLAMP_N_EN | QUSB_PWR_FREEZIO_N | QUSB_PWR_POWER_DOWN);
  MmioWrite32 (QUSB2_BASE + QUSB_PORT_POWERDOWN, Reg);

  // Program the init table from the device tree.
  for (i = 0; i < sizeof (mQusbInit) / sizeof (mQusbInit[0]); i++) {
    MmioWrite32 (QUSB2_BASE + mQusbInit[i][1], mQusbInit[i][0]);
  }

  // Single-ended reference clock (msm8996 config default).
  Reg = MmioRead32 (QUSB2_BASE + QUSB_PLL_TEST);
  Reg |= QUSB_PLL_TEST_CLK_REF_SEL;
  MmioWrite32 (QUSB2_BASE + QUSB_PLL_TEST, Reg);

  // Enable the PHY: clear POWER_DOWN only, keep CLAMP_N_EN/FREEZIO_N.
  Reg = MmioRead32 (QUSB2_BASE + QUSB_PORT_POWERDOWN);
  Reg &= ~QUSB_PWR_POWER_DOWN;
  MmioWrite32 (QUSB2_BASE + QUSB_PORT_POWERDOWN, Reg);

  gBS->Stall (160);
  gBS->Stall (110);

  mPhyLock = (MmioRead8 (QUSB2_BASE + QUSB_PLL_STATUS) & QUSB_PLL_LOCKED) != 0;
  DEBUG ((DEBUG_INFO,
          "TissotUsbDxe: QUSB2 PLL status 0x%x lock=%d\n",
          MmioRead8 (QUSB2_BASE + QUSB_PLL_STATUS), mPhyLock));
}

/**
  Reset the DWC3 core, clear SUSPHY, and force host mode.

  Linux dwc3_set_mode()/dwc3_core_soft_reset(): for DRD host/device switches
  assert GCTL.CORESOFTRESET for ~100ms, clear it, then set PRTCAPDIR.  The
  device-side DCTL.CSFTRST is intentionally NOT touched here -- in host mode
  the xHCI driver resets the host block itself.
**/
STATIC
VOID
InitDwc3Host (
  VOID
  )
{
  UINT32 Reg;

  mGsnpsid = MmioRead32 (DWC3_BASE + DWC3_GSNPSID);
  DEBUG ((DEBUG_INFO, "TissotUsbDxe: GSNPSID 0x%x\n", mGsnpsid));

  // Core soft reset.
  Reg = MmioRead32 (DWC3_BASE + DWC3_GCTL);
  Reg |= DWC3_GCTL_CORESOFTRESET;
  MmioWrite32 (DWC3_BASE + DWC3_GCTL, Reg);
  gBS->Stall (100000);                       // 100 ms
  Reg &= ~DWC3_GCTL_CORESOFTRESET;
  MmioWrite32 (DWC3_BASE + DWC3_GCTL, Reg);
  gBS->Stall (20000);
  mCoreResetDone = TRUE;

  // Do not leave the USB2 PHY suspended, and clear PHY soft reset.
  Reg = MmioRead32 (DWC3_BASE + DWC3_GUSB2PHYCFG0);
  Reg &= ~(DWC3_GUSB2PHYCFG_SUSPHY | DWC3_GUSB2PHYCFG_PHYSRST);
  MmioWrite32 (DWC3_BASE + DWC3_GUSB2PHYCFG0, Reg);

  // Force host mode.
  Reg = MmioRead32 (DWC3_BASE + DWC3_GCTL);
  Reg &= ~DWC3_GCTL_PRTCAPDIR (3);
  Reg |= DWC3_GCTL_PRTCAPDIR (DWC3_GCTL_PRTCAP_HOST);
  MmioWrite32 (DWC3_BASE + DWC3_GCTL, Reg);
  gBS->Stall (20000);

  mGctl = MmioRead32 (DWC3_BASE + DWC3_GCTL);
}

/**
  Resolve (sid, peripheral address) to the arbiter channel id.

  pmic_arb_find_apid(): the APID map table lives in the "core" window and
  stores the PPID of every channel at bits [19:8].  An all-zero entry means
  the channel is not implemented on this PMIC.
**/
STATIC
BOOLEAN
SpmiFindApid (
  IN  UINT8   Sid,
  IN  UINT16  Addr
  )
{
  UINT16 Ppid;
  UINT16 Apid;
  UINT32 Val;

  Ppid = SPMI_PPID (Sid, Addr);

  for (Apid = 0; Apid < SPMI_MAX_APID; Apid++) {
    Val = MmioRead32 (SPMI_CORE_BASE + SPMI_CHAN_MAP_OFF (Apid));
    if (Val == 0) {
      continue;
    }
    if (((Val >> 8) & 0xFFF) == Ppid) {
      mSpmiApid = Apid;
      return TRUE;
    }
  }

  return FALSE;
}

/**
  Single-byte SPMI register write through the arbiter "chnls" window.

  PMIC_ARB_OP_WRITE (0x0E) carries the byte offset inside the peripheral in
  bits [11:4]; the peripheral itself is implied by the APID.  Completion is
  signalled by STATUS.DONE, failures by STATUS.FAILURE/DENIED/DROPPED.
**/
STATIC
EFI_STATUS
SpmiWriteByte (
  IN UINT16  Addr,
  IN UINT8   Value
  )
{
  UINT32 Offset;
  UINT32 Cmd;
  UINTN  i;

  if (!mSpmiApidOk) {
    return EFI_NOT_FOUND;
  }

  Offset = SPMI_CHAN_WINDOW (mSpmiApid);
  Cmd    = ((UINT32) SPMI_ARB_OP_WRITE << 27) | ((UINT32) (Addr & 0xFF) << 4);

  MmioWrite32 (SPMI_CHNLS_BASE + Offset + SPMI_ARB_WDATA0, (UINT32) Value);
  MmioWrite32 (SPMI_CHNLS_BASE + Offset + SPMI_ARB_CMD, Cmd);

  for (i = 0; i < 200; i++) {
    mSpmiStatus = MmioRead32 (SPMI_CHNLS_BASE + Offset + SPMI_ARB_STATUS);
    if ((mSpmiStatus & SPMI_ARB_STATUS_DONE) != 0) {
      return EFI_SUCCESS;
    }
    gBS->Stall (50);
  }

  return EFI_TIMEOUT;
}

/**
  Single-byte SPMI register read through the arbiter "obsrvr" window.

  Reads are issued on a separate window from writes; the result lands in
  RDATA0 of that same window.
**/
STATIC
EFI_STATUS
SpmiReadByte (
  OUT UINT8   *Value,
  IN  UINT16  Addr
  )
{
  UINT32 Offset;
  UINT32 Cmd;
  UINTN  i;

  if (!mSpmiApidOk) {
    return EFI_NOT_FOUND;
  }

  Offset = SPMI_CHAN_WINDOW (mSpmiApid);
  Cmd    = ((UINT32) SPMI_ARB_OP_READ << 27) | ((UINT32) (Addr & 0xFF) << 4);

  MmioWrite32 (SPMI_OBSRVR_BASE + Offset + SPMI_ARB_CMD, Cmd);

  for (i = 0; i < 200; i++) {
    mSpmiStatus = MmioRead32 (SPMI_OBSRVR_BASE + Offset + SPMI_ARB_STATUS);
    if ((mSpmiStatus & SPMI_ARB_STATUS_DONE) != 0) {
      *Value = (UINT8) MmioRead32 (SPMI_OBSRVR_BASE + Offset + SPMI_ARB_RDATA0);
      return EFI_SUCCESS;
    }
    gBS->Stall (50);
  }

  return EFI_TIMEOUT;
}

/**
  Read-modify-write a single SPMI register byte, mirroring
  smbchg_masked_write(): new = (old & ~Mask) | (Value & Mask).
**/
STATIC
EFI_STATUS
SpmiMaskedWrite (
  IN UINT16  Addr,
  IN UINT8   Mask,
  IN UINT8   Value
  )
{
  EFI_STATUS Status;
  UINT8      Old;

  Status = SpmiReadByte (&Old, Addr);
  if (EFI_ERROR (Status)) {
    return Status;
  }

  return SpmiWriteByte (Addr, (UINT8) ((Old & ~Mask) | (Value & Mask)));
}

/**
  Bring up the 5 V VBUS rail so a plain OTG adapter can power a keyboard.

  The tissot device tree wires vbus_dwc3-supply to <&smbcharger_boost_otg>,
  i.e. the boost converter inside PMI8940 -- not a GPIO load switch.  The
  DWC3 core has no VBUS switch of its own, which is exactly why a peripheral
  stays dark even though the controller is in host mode.

  qpnp-smbcharger.c enables it with two writes:
    1. otg_base + OTG_TRIM6 |= TR_ENB_SKIP_BIT   (secure register, unlock 0xA5)
       -- disabling pulse skipping first, otherwise the boost trips its
       over-current comparator on a cold plug,
    2. sleep 20 ms,
    3. bat_if_base + CMD_CHG_REG |= OTG_EN_BIT.
**/
STATIC
VOID
EnableVbusOtgBoost (
  VOID
  )
{
  EFI_STATUS Status;

  mSpmiApidOk = SpmiFindApid (PMI8940_SID, PMI_BAT_IF_BASE + PMI_CMD_CHG_REG);
  DEBUG ((DEBUG_INFO,
          "TissotUsbDxe: SPMI ppid 0x%x -> apid %d (ok=%d)\n",
          SPMI_PPID (PMI8940_SID, PMI_BAT_IF_BASE + PMI_CMD_CHG_REG),
          mSpmiApid, mSpmiApidOk));

  if (!mSpmiApidOk) {
    return;
  }

  // 1. Unlock the secured OTG block and stop pulse skipping.
  SpmiWriteByte (PMI_OTG_BASE + PMI_SEC_ACCESS_OFF, PMI_SEC_ACCESS_UNLOCK);
  Status = SpmiMaskedWrite (PMI_OTG_BASE + PMI_OTG_TRIM6,
                            PMI_OTG_TR_ENB_SKIP_BIT,
                            PMI_OTG_TR_ENB_SKIP_BIT);
  DEBUG ((DEBUG_INFO, "TissotUsbDxe: OTG_TRIM6 write -> %r\n", Status));

  // 2. Let the pulse-skip change settle before asking for the boost.
  gBS->Stall (20000);

  // 3. Turn the boost on.
  Status = SpmiMaskedWrite (PMI_BAT_IF_BASE + PMI_CMD_CHG_REG,
                            PMI_OTG_EN_BIT,
                            PMI_OTG_EN_BIT);
  mOtgWriteOk = !EFI_ERROR (Status);
  DEBUG ((DEBUG_INFO, "TissotUsbDxe: CMD_CHG OTG_EN write -> %r\n", Status));

  // Read both registers back so the on-screen diagnostics show what stuck.
  mCmdChgValid = !EFI_ERROR (SpmiReadByte (&mCmdChgReg,
                                           PMI_BAT_IF_BASE + PMI_CMD_CHG_REG));
  SpmiReadByte (&mOtgTrim6, PMI_OTG_BASE + PMI_OTG_TRIM6);

  DEBUG ((DEBUG_INFO,
          "TissotUsbDxe: CMD_CHG=0x%02x TRIM6=0x%02x status=0x%x\n",
          mCmdChgReg, mOtgTrim6, mSpmiStatus));
}

EFI_STATUS
EFIAPI
TissotUsbDxeEntryPoint (
  IN EFI_HANDLE        ImageHandle,
  IN EFI_SYSTEM_TABLE  *SystemTable
  )
{
  EFI_STATUS  Status;

  DEBUG ((DEBUG_INFO, "TissotUsbDxe: DWC3 %08x/%x QUSB2 %08x\n",
          DWC3_BASE, DWC3_SIZE, QUSB2_BASE));

  Status = gBS->LocateProtocol (&gEfiGraphicsOutputProtocolGuid, NULL,
                                (VOID **) &mGop);
  if (EFI_ERROR (Status)) {
    DEBUG ((DEBUG_WARN, "TissotUsbDxe: no GOP, diagnostics disabled\n"));
    mGop = NULL;
  }

  EnableVbusOtgBoost ();
  gBS->Stall (50000);                        // let the 5 V rail settle
  InitQusb2Phy ();
  InitDwc3Host ();

  Status = RegisterNonDiscoverableMmioDevice (
             NonDiscoverableDeviceTypeXhci,
             NonDiscoverableDeviceDmaTypeNonCoherent,
             NULL,
             NULL,
             1,
             (UINTN) DWC3_BASE,
             (UINTN) DWC3_SIZE
             );
  DEBUG ((DEBUG_INFO,
          "TissotUsbDxe: RegisterNonDiscoverableMmioDevice(Xhci) -> %r\n",
          Status));

  if (mGop != NULL) {
    DrawDiagnostics ();
    Status = gBS->CreateEvent (
                    EVT_TIMER | EVT_NOTIFY_SIGNAL,
                    TPL_CALLBACK,
                    DiagTimerNotify,
                    NULL,
                    &mDiagTimer
                    );
    if (!EFI_ERROR (Status)) {
      gBS->SetTimer (mDiagTimer, TimerPeriodic, 10000000);  // 1 s
    }
  }

  return EFI_SUCCESS;
}
