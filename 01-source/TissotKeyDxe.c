/** @file
  Input driver for Xiaomi Mi A1 (tissot):
    VOL_UP  (TLMM GPIO85)       -> SCAN_VOLUME_UP   (previous item)
    VOL_DOWN(PM8953 RESIN)      -> SCAN_VOLUME_DOWN (next item)
    POWER   (PM8953 KPDPWR)     -> CHAR_CARRIAGE_RETURN (Enter)
    touch   (FT5435 @ i2c3/0x38) -> EFI_ABSOLUTE_POINTER_PROTOCOL

  PMIC keys are read over SPMI from the PON peripheral (sid 0, periph 0x08),
  RT_STS register 0x10: BIT0 = KPDPWR, BIT1 = RESIN (both active high).
  MSM8953 SPMI arbiter (msm8953.dtsi): core 0x0200f000, chnls 0x02400000,
  obsrvr 0x02c00000, cnfg 0x0200a000, EE 0, v2/v3 register layout.

  Mainline msm8953-xiaomi-tissot.dts describes:
    key-volume-up { gpios = <&tlmm 85 GPIO_ACTIVE_LOW>; linux,code = KEY_VOLUMEUP; };

  MSM8953 TLMM (verified against msm8953-mainline/linux pinctrl-msm8953.c):
    GPIO_CFG(n)     = TLMM_BASE + 0x1000 * n          (mux_bit 2, pull_bit 0, oe_bit 9)
    GPIO_IN_OUT(n)  = TLMM_BASE + 0x4 + 0x1000 * n    (in_bit 0)

  SimpleInit's uefi_keyboard.c consumes EFI_SIMPLE_TEXT_INPUT_PROTOCOL and
  translates SCAN_VOLUME_UP/DOWN to LV_KEY_PREV/NEXT, and CHAR_CARRIAGE_RETURN
  to LV_KEY_ENTER, so the LVGL boot menu is fully usable without USB.
**/

#include <Uefi.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/IoLib.h>
#include <Library/DebugLib.h>
#include <Protocol/SimpleTextIn.h>
#include <Protocol/SimpleTextInEx.h>
#include <Protocol/AbsolutePointer.h>
#include <Protocol/GraphicsOutput.h>

#define TLMM_BASE             0x01000000UL
#define VOL_UP_GPIO           85
#define GPIO_CFG_ADDR         (TLMM_BASE + 0x1000 * VOL_UP_GPIO)      // 0x01055000
#define GPIO_IN_OUT_ADDR      (GPIO_CFG_ADDR + 0x4)                   // 0x01055004

// FocalTech FT5435 / edt-ft5406 on i2c-3 (78b7000), pins BLSP1 QUP3
// GPIO10 = SDA, GPIO11 = SCL; reset = GPIO64 (active low), irq = GPIO65.
#define I2C_SDA_GPIO          10
#define I2C_SCL_GPIO          11
#define TOUCH_RST_GPIO        64
// DTB contains two candidate FocalTech nodes on i2c-3:
//   focaltech@38  compatible = "focaltech,5435"
//   focaltech@40  compatible = "focaltech,fts"
// Only one is physically populated, so probe both at runtime.
#define FT5435_I2C_ADDR       0x38
#define FTS_I2C_ADDR          0x40
#define TLMM_CFG_OE           (1U << 9)
#define TLMM_CFG_FUNC0        0U
#define TLMM_CFG_PULL_UP      3U

// TLMM_CFG: mux_bit=2, pull_bit=0, oe_bit=9 (pinctrl-msm8953.c).
// function 0 = GPIO, pull 11b = pull-up, OE=0 => 0x3 (NOT 0x1 = pull-down).
#define GPIO_CFG_GPIO_PULLUP  0x00000003U
#define POLL_PERIOD_100NS     200000ULL   // 20 ms

// SPMI PMIC arbiter (v2/v3 layout, EE=0)
#define SPMI_CORE_BASE        0x0200F000UL
#define SPMI_OBSRVR_BASE      0x02C00000UL
#define SPMI_CNFG_BASE        0x0200A000UL
#define SPMI_MAP_REG(n)       (SPMI_CORE_BASE + 0x800 + 4 * (n))
#define SPMI_OWNER_REG(n)     (SPMI_CNFG_BASE + 0x700 + 4 * (n))
#define PON_PERIPH            0x08
#define PON_RT_STS            0x10
#define PON_KPDPWR_BIT        BIT0
#define PON_RESIN_BIT         BIT1
#define PMIC_ARB_OP_READ      15
#define PMIC_ARB_CMD(Op,Addr,Bc) \
  (((UINT32)(Op) << 27) | (((UINT32)(Addr) & 0xFF) << 4) | ((UINT32)(Bc) & 0x7))
#define PMIC_ARB_CMD_OFFSET   0x00
#define PMIC_ARB_STATUS       0x08
#define PMIC_ARB_RDATA0       0x18
#define PMIC_ARB_DONE         BIT0

#define TISSOT_KEY_PRIVATE_SIGNATURE  SIGNATURE_32 ('T', 'K', 'P', 'D')

typedef struct {
  UINTN                       Signature;
  EFI_SIMPLE_TEXT_INPUT_PROTOCOL SimpleIn;
  EFI_EVENT                   WaitForKey;
  EFI_EVENT                   PollTimer;
  EFI_INPUT_KEY               Key;
  BOOLEAN                     HasKey;
  BOOLEAN                     WasDown;
  UINT32                      PressTicks;
  BOOLEAN                     WasPwrDown;
  BOOLEAN                     WasVolDownDown;
  INT32                       PonApid;

  EFI_ABSOLUTE_POINTER_PROTOCOL AbsolutePointer;
  EFI_ABSOLUTE_POINTER_MODE     AbsMode;
  EFI_EVENT                     TouchWait;
  EFI_ABSOLUTE_POINTER_STATE    TouchState;
  BOOLEAN                       TouchReady;
  UINT8                         TouchAddr;
  UINT8                         ProbeResult;   // 0=none, 1=0x38 ACK, 2=0x40 ACK
  UINT8                         TouchStatus;   // raw TD_STATUS register
  UINT8                         TouchEvent;    // P1 event flag (Buf[1]>>6)
  UINT8                         TouchChipId;   // reg 0xA3
  UINT8                         AckMap[16];    // 128 bits: I2C 0x08..0x77
  BOOLEAN                       GridDrawn;
  UINT32                        PollTicks;
  BOOLEAN                       TouchPressed;
  BOOLEAN                       WasTouchPressed;
  EFI_GRAPHICS_OUTPUT_PROTOCOL  *Gop;
  UINT32                        SavedCfgSda;
  UINT32                        SavedCfgScl;
} TISSOT_KEY_PRIVATE;

// SimpleIn sits at offset 0, but AbsolutePointer does NOT. Casting the
// AbsolutePointer protocol pointer directly to TISSOT_KEY_PRIVATE* reads
// the wrong fields and makes GetState return garbage. Always use CR().
#define TISSOT_KEY_FROM_TEXT_IN(This)  \
  CR ((This), TISSOT_KEY_PRIVATE, SimpleIn, TISSOT_KEY_PRIVATE_SIGNATURE)
#define TISSOT_KEY_FROM_ABSOLUTE(This) \
  CR ((This), TISSOT_KEY_PRIVATE, AbsolutePointer, TISSOT_KEY_PRIVATE_SIGNATURE)

#define SDA_CFG   (TLMM_BASE + 0x1000 * I2C_SDA_GPIO)
#define SDA_IN    (SDA_CFG + 0x4)
#define SCL_CFG   (TLMM_BASE + 0x1000 * I2C_SCL_GPIO)
#define SCL_IN    (SCL_CFG + 0x4)
#define RST_CFG   (TLMM_BASE + 0x1000 * TOUCH_RST_GPIO)
#define RST_IN    (RST_CFG + 0x4)

STATIC
VOID
TissotI2cDelay (
  VOID
  )
{
  gBS->Stall (20);  // ~25 kHz, conservative for long/weak I2C lines
}

STATIC
VOID
TissotSdaHigh (
  VOID
  )
{
  MmioAnd32 (SDA_CFG, ~TLMM_CFG_OE);   // release; board has pull-ups
  TissotI2cDelay ();
}

STATIC
VOID
TissotSdaLow (
  VOID
  )
{
  MmioOr32 (SDA_CFG, TLMM_CFG_OE);
  MmioAnd32 (SDA_IN, ~(UINT32) 2);
  TissotI2cDelay ();
}

STATIC
VOID
TissotSclHigh (
  VOID
  )
{
  MmioAnd32 (SCL_CFG, ~TLMM_CFG_OE);
  TissotI2cDelay ();
}

STATIC
VOID
TissotSclLow (
  VOID
  )
{
  MmioOr32 (SCL_CFG, TLMM_CFG_OE);
  MmioAnd32 (SCL_IN, ~(UINT32) 2);
  TissotI2cDelay ();
}

STATIC
VOID
TissotI2cStart (
  VOID
  )
{
  TissotSdaHigh ();
  TissotSclHigh ();
  TissotSdaLow ();
  TissotSclLow ();
}

STATIC
VOID
TissotI2cStop (
  VOID
  )
{
  TissotSdaLow ();
  TissotSclHigh ();
  TissotSdaHigh ();
}

STATIC
BOOLEAN
TissotI2cWriteByte (
  IN UINT8  Value
  )
{
  UINTN  i;
  BOOLEAN Ack;

  for (i = 0; i < 8; i++) {
    if ((Value & 0x80) != 0) {
      TissotSdaHigh ();
    } else {
      TissotSdaLow ();
    }
    TissotSclHigh ();
    TissotSclLow ();
    Value <<= 1;
  }

  TissotSdaHigh ();
  TissotSclHigh ();
  Ack = ((MmioRead32 (SDA_IN) & 1U) == 0);
  TissotSclLow ();
  return Ack;
}

STATIC
UINT8
TissotI2cReadByte (
  IN BOOLEAN  SendAck
  )
{
  UINT8   Value = 0;
  UINTN   i;

  TissotSdaHigh ();
  for (i = 0; i < 8; i++) {
    TissotSclHigh ();
    Value = (UINT8) ((Value << 1) | (MmioRead32 (SDA_IN) & 1U));
    TissotSclLow ();
  }
  if (SendAck) {
    TissotSdaLow ();
  } else {
    TissotSdaHigh ();
  }
  TissotSclHigh ();
  TissotSclLow ();
  TissotSdaHigh ();
  return Value;
}

STATIC
BOOLEAN
TissotI2cReadReg8 (
  IN  UINT8   Address,
  IN  UINT8   Reg,
  OUT UINT8  *Value
  )
{
  TissotI2cStart ();
  if (!TissotI2cWriteByte ((UINT8) (Address << 1))) {
    TissotI2cStop ();
    return FALSE;
  }
  TissotI2cWriteByte (Reg);
  TissotI2cStart ();                    // repeated start
  if (!TissotI2cWriteByte ((UINT8) ((Address << 1) | 1))) {
    TissotI2cStop ();
    return FALSE;
  }
  *Value = TissotI2cReadByte (FALSE);   // NACK last byte
  TissotI2cStop ();
  return TRUE;
}

STATIC
BOOLEAN
TissotI2cWriteReg8 (
  IN UINT8  Address,
  IN UINT8  Reg,
  IN UINT8  Value
  )
{
  BOOLEAN Ack;

  TissotI2cStart ();
  Ack = TissotI2cWriteByte ((UINT8) (Address << 1));
  if (Ack) {
    Ack = TissotI2cWriteByte (Reg);
  }
  if (Ack) {
    Ack = TissotI2cWriteByte (Value);
  }
  TissotI2cStop ();
  return Ack;
}

STATIC
BOOLEAN
TissotTouchRead (
  IN  TISSOT_KEY_PRIVATE  *Priv,
  OUT UINT64              *X,
  OUT UINT64              *Y,
  OUT BOOLEAN             *Pressed
  )
{
  UINT8  Buf[7];
  UINT8  Event;
  UINTN  i;

  // FT5435 register map starting at 0x02:
  //   Buf[0] = TD_STATUS (number of active touches)
  //   Buf[1] = P1_XH  (bits 7:6 = event flag, bits 3:0 = X[11:8])
  //   Buf[2] = P1_XL  (X[7:0])
  //   Buf[3] = P1_YH  (bits 3:0 = Y[11:8])
  //   Buf[4] = P1_YL  (Y[7:0])
  // The old code used Buf[2..5], i.e. it shifted every coordinate by one
  // register, so the reported point was garbage even when I2C worked.
  *X       = 0;
  *Y       = 0;
  *Pressed = FALSE;
  Priv->TouchStatus = 0;
  Priv->TouchEvent  = 0;

  TissotI2cStart ();
  if (!TissotI2cWriteByte ((UINT8) (Priv->TouchAddr << 1))) {
    TissotI2cStop ();
    return FALSE;
  }
  TissotI2cWriteByte (0x02);            // TD_STATUS
  TissotI2cStart ();                    // repeated start
  TissotI2cWriteByte ((UINT8) ((Priv->TouchAddr << 1) | 1));
  for (i = 0; i < 7; i++) {
    Buf[i] = TissotI2cReadByte (i < 6);
  }
  TissotI2cStop ();

  Priv->TouchStatus = Buf[0];
  if (Buf[0] == 0 || Buf[0] > 5) {
    return TRUE;
  }

  Event = Buf[1] >> 6;                  // 0=DOWN 1=UP 2=CONTACT 3=NONE
  Priv->TouchEvent = Event;
  // This firmware reports a non-zero TD_STATUS while the finger is down,
  // but its event bits do not match the FT5x06 table (0=DOWN/1=UP/...).
  // Trust TD_STATUS instead; it is the reliable press indicator here.
  *Pressed = (BOOLEAN) (Buf[0] > 0);
  *X       = ((UINT32) (Buf[1] & 0x0F) << 8) | Buf[2];
  *Y       = ((UINT32) (Buf[3] & 0x0F) << 8) | Buf[4];
  if (*X > 1080) {
    *X = 1080;
  }
  if (*Y > 1920) {
    *Y = 1920;
  }
  return TRUE;
}

// Scan the whole 7-bit I2C space and record every ACK. The result is drawn
// as a 16x8 grid of cells on screen so the device can report what is alive
// without a serial console. Cell (col,row) = address 0x08 + row*16 + col.
STATIC
VOID
TissotI2cScanAll (
  IN TISSOT_KEY_PRIVATE  *Priv
  )
{
  UINTN   Index;
  UINT8   Address;
  BOOLEAN Ack;

  for (Index = 0; Index < 128; Index++) {
    Address = (UINT8) (Index + 0x08);
    TissotI2cStart ();
    Ack = TissotI2cWriteByte ((UINT8) (Address << 1));
    TissotI2cStop ();
    if (Ack) {
      Priv->AckMap[Index >> 3] |= (UINT8) (1U << (Index & 7));
    }
    gBS->Stall (50);
  }
}

// Probe the two FocalTech addresses from the DTB. Caller must have already
// de-asserted reset with the correct polarity.
STATIC
BOOLEAN
TissotTouchProbeAddresses (
  IN TISSOT_KEY_PRIVATE  *Priv
  )
{
  UINTN   i;
  UINT8   Addr;
  BOOLEAN Ack;

  Priv->ProbeResult = 0;
  for (i = 0; i < 2; i++) {
    Addr = (i == 0) ? FT5435_I2C_ADDR : FTS_I2C_ADDR;
    TissotI2cStart ();
    Ack = TissotI2cWriteByte ((UINT8) (Addr << 1));
    TissotI2cStop ();
    gBS->Stall (200);
    if (Ack) {
      Priv->TouchAddr   = Addr;
      Priv->ProbeResult = (UINT8) (i + 1);
      return TRUE;
    }
  }
  return FALSE;
}

STATIC
VOID
TissotTouchInit (
  IN TISSOT_KEY_PRIVATE  *Priv
  )
{
  Priv->ProbeResult = 0;

  Priv->SavedCfgSda = MmioRead32 (SDA_CFG);
  Priv->SavedCfgScl = MmioRead32 (SCL_CFG);

  // TLMM function 0 (GPIO), pull-up; I2C pins become bit-banged open-drain.
  MmioWrite32 (SDA_CFG, (TLMM_CFG_FUNC0 << 2) | TLMM_CFG_PULL_UP);
  MmioWrite32 (SCL_CFG, (TLMM_CFG_FUNC0 << 2) | TLMM_CFG_PULL_UP);
  gBS->Stall (200);

  // GPIO64 configures the FT5435 reset. DTB says
  //   focaltech,reset-gpio = <&tlmm 64 0>   (flags 0 = GPIO_ACTIVE_HIGH)
  // so assert = drive HIGH, de-assert = drive LOW. The old code left the
  // line HIGH forever, i.e. the IC was held in reset and never answered I2C.
  // Try the DTB polarity first, then the opposite one as a fallback.
  MmioWrite32 (RST_CFG, (TLMM_CFG_FUNC0 << 2) | TLMM_CFG_OE);
  TissotSdaHigh ();
  TissotSclHigh ();

  // Polarity A: active HIGH (DTB flags = 0).
  MmioOr32 (RST_IN, 2);
  gBS->Stall (20000);
  MmioAnd32 (RST_IN, ~(UINT32) 2);
  gBS->Stall (100000);
  if (!TissotTouchProbeAddresses (Priv)) {
    // Polarity B: active LOW (in case the board uses an inverter).
    MmioAnd32 (RST_IN, ~(UINT32) 2);
    gBS->Stall (20000);
    MmioOr32 (RST_IN, 2);
    gBS->Stall (100000);
    TissotTouchProbeAddresses (Priv);
  }

  // Full bus scan; visible as a grid at boot for diagnostic purposes.
  TissotI2cScanAll (Priv);

  if (Priv->ProbeResult == 0) {
    MmioWrite32 (SDA_CFG, Priv->SavedCfgSda);
    MmioWrite32 (SCL_CFG, Priv->SavedCfgScl);
    DEBUG ((EFI_D_INFO, "TissotTouchDxe: no touch at 0x38/0x40, disabled\n"));
    return;
  }

  // FT5435: chip ID lives in reg 0xA3 (DTB family-id = 0x54). Force the
  // controller into normal working mode (reg 0x00 = 0x00) and give it time
  // to start reporting touch data.
  Priv->TouchChipId = 0;
  if (TissotI2cReadReg8 (Priv->TouchAddr, 0xA3, &Priv->TouchChipId)) {
    TissotI2cWriteReg8 (Priv->TouchAddr, 0x00, 0x00);
    gBS->Stall (100000);
  }

  Priv->AbsMode.AbsoluteMinX   = 0;
  Priv->AbsMode.AbsoluteMinY   = 0;
  Priv->AbsMode.AbsoluteMinZ   = 0;
  Priv->AbsMode.AbsoluteMaxX   = 1080;
  Priv->AbsMode.AbsoluteMaxY   = 1920;
  Priv->AbsMode.AbsoluteMaxZ   = 0;
  Priv->AbsMode.Attributes     = 0;
  Priv->TouchReady = TRUE;
  DEBUG ((EFI_D_INFO, "TissotTouchDxe: touch at 0x%x ready\n", Priv->TouchAddr));
}

STATIC
INT32
TissotFindPonApid (
  VOID
  )
{
  UINT32  Reg;
  UINTN   Apid;

  // cnfg OWNERSHIP must mark this APID as owned by EE0 before use.
  for (Apid = 0; Apid < 512; Apid++) {
    Reg = MmioRead32 (SPMI_MAP_REG (Apid));
    if (Reg == 0) {
      continue;
    }
    if (((Reg >> 8) & 0xFFF) == PON_PERIPH) {
      if ((MmioRead32 (SPMI_OWNER_REG (Apid)) & 0x7) == 0) {
        return (INT32) Apid;
      }
    }
  }
  return -1;
}

STATIC
EFI_STATUS
TissotSpmiRead8 (
  IN  INT32   Apid,
  IN  UINT8   Reg,
  OUT UINT8  *Value
  )
{
  UINTN   Base;
  UINTN   Timeout;

  if (Apid < 0) {
    return EFI_DEVICE_ERROR;
  }
  Base = SPMI_OBSRVR_BASE + 0x8000 * (UINTN) Apid;
  MmioWrite32 (Base + PMIC_ARB_CMD_OFFSET,
               PMIC_ARB_CMD (PMIC_ARB_OP_READ, Reg, 0));
  for (Timeout = 0; Timeout < 1000; Timeout++) {
    if ((MmioRead32 (Base + PMIC_ARB_STATUS) & PMIC_ARB_DONE) != 0) {
      *Value = (UINT8) MmioRead32 (Base + PMIC_ARB_RDATA0);
      return EFI_SUCCESS;
    }
    gBS->Stall (10);
  }
  return EFI_TIMEOUT;
}

// Temporary on-screen diagnostics (first ~1 second only, before LVGL starts
// rendering — continuous Blt makes LVGL log "modifying dirty areas in render"):
//   grid 16x8 at (0,0)  : cell(col,row) = I2C addr 0x08 + row*16 + col
//                         WHITE = ACK, dark grey = no ACK
//   block at (0,80)     : RED = 0x38 ACK, GREEN = 0x40 ACK, BLUE = no ACK
//   block at (36,80)    : WHITE while touch is reported pressed, BLACK otherwise
//   block at (72,80)    : WHITE while TD_STATUS reports touch points
//   block at (108,80)   : WHITE when chip ID reg 0xA3 == 0x54
STATIC
VOID
TissotDiagDraw (
  IN TISSOT_KEY_PRIVATE  *Priv
  )
{
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Color;
  UINTN                          Row;
  UINTN                          Col;
  UINTN                          Index;
  BOOLEAN                        Ack;

  if (Priv->PollTicks >= 50) {
    return;
  }
  if (Priv->Gop == NULL) {
    if (EFI_ERROR (gBS->LocateProtocol (&gEfiGraphicsOutputProtocolGuid,
                                        NULL, (VOID **) &Priv->Gop))) {
      return;
    }
  }

  if (!Priv->GridDrawn) {
    for (Row = 0; Row < 8; Row++) {
      for (Col = 0; Col < 16; Col++) {
        Index = Row * 16 + Col;
        Ack = (BOOLEAN) ((Priv->AckMap[Index >> 3] &
                          (1U << (Index & 7))) != 0);
        if (Ack) {
          Color.Blue = 0xFF;
          Color.Green = 0xFF;
          Color.Red = 0xFF;
        } else {
          Color.Blue = 0x20;
          Color.Green = 0x20;
          Color.Red = 0x20;
        }
        Color.Reserved = 0;
        Priv->Gop->Blt (Priv->Gop, &Color, EfiBltVideoFill, 0, 0,
                        (UINTN) (Col * 9), (UINTN) (Row * 9), 8, 8, 0);
      }
    }
    Priv->GridDrawn = TRUE;
  }

  Color.Blue = 0;
  Color.Green = 0;
  Color.Red = 0;
  Color.Reserved = 0;
  switch (Priv->ProbeResult) {
  case 1:
    Color.Red = 0xFF;
    break;
  case 2:
    Color.Green = 0xFF;
    break;
  default:
    Color.Blue = 0xFF;
    break;
  }
  Priv->Gop->Blt (Priv->Gop, &Color, EfiBltVideoFill, 0, 0, 0, 80, 28, 28, 0);

  // (36,80): state that is actually published to LVGL (ActiveButtons).
  if (Priv->TouchState.ActiveButtons != 0) {
    Color.Blue = 0xFF;
    Color.Green = 0xFF;
    Color.Red = 0xFF;
  } else {
    Color.Blue = 0;
    Color.Green = 0;
    Color.Red = 0;
  }
  Priv->Gop->Blt (Priv->Gop, &Color, EfiBltVideoFill, 0, 0, 36, 80, 28, 28, 0);

  // (72,80): WHITE while TD_STATUS reports touch points.
  if (Priv->TouchStatus > 0) {
    Color.Blue = 0xFF;
    Color.Green = 0xFF;
    Color.Red = 0xFF;
  } else {
    Color.Blue = 0;
    Color.Green = 0;
    Color.Red = 0;
  }
  Priv->Gop->Blt (Priv->Gop, &Color, EfiBltVideoFill, 0, 0, 72, 80, 28, 28, 0);

  // (108,80): WHITE when chip ID register 0xA3 reads 0x54 (FT5435).
  if (Priv->TouchChipId == 0x54) {
    Color.Blue = 0xFF;
    Color.Green = 0xFF;
    Color.Red = 0xFF;
  } else {
    Color.Blue = 0;
    Color.Green = 0;
    Color.Red = 0;
  }
  Priv->Gop->Blt (Priv->Gop, &Color, EfiBltVideoFill, 0, 0, 108, 80, 28, 28, 0);
}

STATIC
VOID
EFIAPI
TissotKeyPoll (
  IN EFI_EVENT        Event,
  IN VOID            *Context
  )
{
  TISSOT_KEY_PRIVATE  *Priv = Context;
  BOOLEAN              Down;
  UINT8                PonStatus = 0;
  BOOLEAN              PwrDown, VolDownDown;
  EFI_STATUS           Status;

  // ---- TLMM GPIO85: volume up (active low) ----
  Down = ((MmioRead32 (GPIO_IN_OUT_ADDR) & 0x1) == 0);
  if (Down && !Priv->WasDown) {
    Priv->Key.UnicodeChar = 0;
    Priv->Key.ScanCode    = SCAN_VOLUME_UP;
    Priv->HasKey = TRUE;
    gBS->SignalEvent (Priv->WaitForKey);
  }
  Priv->WasDown = Down;

  // ---- PMIC PON: power (Enter) and volume down (next) ----
  Status = TissotSpmiRead8 (Priv->PonApid, PON_RT_STS, &PonStatus);
  if (!EFI_ERROR (Status)) {
    PwrDown     = (PonStatus & PON_KPDPWR_BIT) != 0;
    VolDownDown = (PonStatus & PON_RESIN_BIT) != 0;

    if (PwrDown && !Priv->WasPwrDown) {
      Priv->Key.UnicodeChar = CHAR_CARRIAGE_RETURN;
      Priv->Key.ScanCode    = 0;
      Priv->HasKey = TRUE;
      gBS->SignalEvent (Priv->WaitForKey);
    }
    Priv->WasPwrDown = PwrDown;

    if (VolDownDown && !Priv->WasVolDownDown) {
      Priv->Key.UnicodeChar = 0;
      Priv->Key.ScanCode    = SCAN_VOLUME_DOWN;
      Priv->HasKey = TRUE;
      gBS->SignalEvent (Priv->WaitForKey);
    }
    Priv->WasVolDownDown = VolDownDown;
  }

  if (Priv->TouchReady) {
    EFI_ABSOLUTE_POINTER_STATE  State;
    BOOLEAN                     Pressed;

    State.CurrentZ     = 0;
    State.ActiveButtons = 0;
    if (TissotTouchRead (Priv, &State.CurrentX,
                         &State.CurrentY, &Pressed)) {
      Priv->TouchPressed = Pressed;
      if (Pressed) {
        State.ActiveButtons = 1;
      } else {
        // SimpleInit's uefi_touch backend only updates on coordinate changes.
        // LVGL zeroes the data buffer before each read, so an unchanged point
        // becomes a REL at the last pressed position -> a proper click there.
        // Resetting to (0,0) here made every tap click the top-left corner.
        State.CurrentX = Priv->TouchState.CurrentX;
        State.CurrentY = Priv->TouchState.CurrentY;
      }
      if (State.CurrentX != Priv->TouchState.CurrentX ||
          State.CurrentY != Priv->TouchState.CurrentY ||
          State.ActiveButtons != Priv->TouchState.ActiveButtons) {
        Priv->TouchState = State;
        gBS->SignalEvent (Priv->TouchWait);
      }

      // Fallback: a tap acts like Enter. The LVGL pointer consumer path is
      // still being debugged, but this makes the boot menu usable now.
      if (Pressed && !Priv->WasTouchPressed) {
        Priv->Key.UnicodeChar = CHAR_CARRIAGE_RETURN;
        Priv->Key.ScanCode    = 0;
        Priv->HasKey = TRUE;
        gBS->SignalEvent (Priv->WaitForKey);
      }
      Priv->WasTouchPressed = Pressed;
    }
  }

  Priv->PollTicks++;
  TissotDiagDraw (Priv);
}

STATIC
VOID
EFIAPI
TissotKeyWaitForKey (
  IN EFI_EVENT        Event,
  IN VOID            *Context
  )
{
  TISSOT_KEY_PRIVATE  *Priv = Context;

  if (Priv->HasKey) {
    gBS->SignalEvent (Event);
  }
}

STATIC
EFI_STATUS
EFIAPI
TissotKeyReset (
  IN EFI_SIMPLE_TEXT_INPUT_PROTOCOL  *This,
  IN BOOLEAN                      ExtendedVerification
  )
{
  TISSOT_KEY_PRIVATE  *Priv = TISSOT_KEY_FROM_TEXT_IN (This);

  Priv->HasKey         = FALSE;
  Priv->WasDown        = FALSE;
  Priv->WasPwrDown     = FALSE;
  Priv->WasVolDownDown = FALSE;
  return EFI_SUCCESS;
}

STATIC
EFI_STATUS
EFIAPI
TissotKeyRead (
  IN EFI_SIMPLE_TEXT_INPUT_PROTOCOL  *This,
  OUT EFI_INPUT_KEY                  *Key
  )
{
  TISSOT_KEY_PRIVATE  *Priv = TISSOT_KEY_FROM_TEXT_IN (This);

  if (!Priv->HasKey) {
    return EFI_NOT_READY;
  }
  *Key         = Priv->Key;
  Priv->HasKey = FALSE;
  return EFI_SUCCESS;
}

STATIC
EFI_STATUS
EFIAPI
TissotAbsReset (
  IN EFI_ABSOLUTE_POINTER_PROTOCOL  *This,
  IN BOOLEAN                       ExtendedVerification
  )
{
  TISSOT_KEY_PRIVATE  *Priv = TISSOT_KEY_FROM_ABSOLUTE (This);

  Priv->TouchState.CurrentX     = 0;
  Priv->TouchState.CurrentY     = 0;
  Priv->TouchState.CurrentZ     = 0;
  Priv->TouchState.ActiveButtons = 0;
  return EFI_SUCCESS;
}

STATIC
EFI_STATUS
EFIAPI
TissotAbsGetState (
  IN  EFI_ABSOLUTE_POINTER_PROTOCOL  *This,
  OUT EFI_ABSOLUTE_POINTER_STATE     *State
  )
{
  TISSOT_KEY_PRIVATE  *Priv = TISSOT_KEY_FROM_ABSOLUTE (This);

  if (!Priv->TouchReady) {
    return EFI_DEVICE_ERROR;
  }
  *State = Priv->TouchState;
  return EFI_SUCCESS;
}

STATIC
VOID
EFIAPI
TissotAbsWaitForInput (
  IN EFI_EVENT  Event,
  IN VOID      *Context
  )
{
  // Polling driver: the timer callback signals TouchWait on state changes.
}

EFI_STATUS
EFIAPI
TissotKeyDxeEntryPoint (
  IN EFI_HANDLE        ImageHandle,
  IN EFI_SYSTEM_TABLE  *SystemTable
  )
{
  EFI_STATUS           Status;
  TISSOT_KEY_PRIVATE  *Priv;

  Priv = AllocateZeroPool (sizeof (*Priv));
  if (Priv == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }
  Priv->Signature = TISSOT_KEY_PRIVATE_SIGNATURE;

  Priv->SimpleIn.Reset        = TissotKeyReset;
  Priv->SimpleIn.ReadKeyStroke = TissotKeyRead;

  Status = gBS->CreateEvent (EVT_NOTIFY_WAIT, TPL_NOTIFY,
                             TissotKeyWaitForKey, Priv, &Priv->WaitForKey);
  if (EFI_ERROR (Status)) {
    goto Fail;
  }
  Priv->SimpleIn.WaitForKey = Priv->WaitForKey;

  Status = gBS->CreateEvent (EVT_NOTIFY_WAIT, TPL_NOTIFY,
                             TissotAbsWaitForInput, Priv, &Priv->TouchWait);
  if (EFI_ERROR (Status)) {
    goto Fail;
  }

  Status = gBS->CreateEvent (EVT_TIMER | EVT_NOTIFY_SIGNAL, TPL_CALLBACK,
                             TissotKeyPoll, Priv, &Priv->PollTimer);
  if (EFI_ERROR (Status)) {
    goto Fail;
  }

  Priv->AbsolutePointer.Reset        = TissotAbsReset;
  Priv->AbsolutePointer.GetState     = TissotAbsGetState;
  Priv->AbsolutePointer.WaitForInput = Priv->TouchWait;
  Priv->AbsolutePointer.Mode         = &Priv->AbsMode;

  // Configure TLMM GPIO 85 as an input with pull-up. LK leaves it untouched.
  MmioWrite32 (GPIO_CFG_ADDR, GPIO_CFG_GPIO_PULLUP);

  // Locate the PMIC PON peripheral in the SPMI arbiter mapping table.
  Priv->PonApid = TissotFindPonApid ();

  // Bring up the FT5435 on i2c-3; failure is non-fatal for the key path.
  TissotTouchInit (Priv);

  Status = gBS->SetTimer (Priv->PollTimer, TimerPeriodic, POLL_PERIOD_100NS);
  if (EFI_ERROR (Status)) {
    goto Fail;
  }

  Status = gBS->InstallProtocolInterface (&ImageHandle,
                                          &gEfiSimpleTextInProtocolGuid,
                                          EFI_NATIVE_INTERFACE,
                                          &Priv->SimpleIn);
  if (EFI_ERROR (Status)) {
    goto Fail;
  }

  if (Priv->TouchReady) {
    Status = gBS->InstallProtocolInterface (&ImageHandle,
                                            &gEfiAbsolutePointerProtocolGuid,
                                            EFI_NATIVE_INTERFACE,
                                            &Priv->AbsolutePointer);
    if (EFI_ERROR (Status)) {
      Priv->TouchReady = FALSE;
    }
  }

  DEBUG ((EFI_D_INFO, "TissotInputDxe: PON apid=%d keys%s installed\n",
          Priv->PonApid,
          Priv->TouchReady ? L" + touch" : L""));
  return EFI_SUCCESS;

Fail:
  if (Priv->PollTimer != NULL) {
    gBS->CloseEvent (Priv->PollTimer);
  }
  if (Priv->WaitForKey != NULL) {
    gBS->CloseEvent (Priv->WaitForKey);
  }
  if (Priv->TouchWait != NULL) {
    gBS->CloseEvent (Priv->TouchWait);
  }
  FreePool (Priv);
  return Status;
}
