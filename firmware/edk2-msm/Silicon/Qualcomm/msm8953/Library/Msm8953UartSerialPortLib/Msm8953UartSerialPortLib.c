/** @file
  Polling UARTDM 1.4 SerialPortLib for Qualcomm MSM8953.

  Register offsets and command values are taken from msm8953-mainline/linux:
    drivers/tty/serial/msm_serial.c
      MR1/MR2/CSR/CR/IMR/ISR/IPR/TFWR/RFWR    lines 33-128
      SR bits                                 lines 115-123
      UARTDM_TF / UARTDM_RF / UARTDM_DMEN     lines 58-59, 126, 135-143
      msm_reset()                             lines 1007-1026
      msm_wait_for_xmitr()                    lines 409-421
      msm_handle_tx_pio()                     lines 848-879
      baud table                              lines 1066-1083
    arch/arm64/boot/dts/qcom/msm8953.dtsi
      uart_0 serial@78af000, UARTDM 1.4, SPI 107   lines 1673-1677

  No GENI/QUPv3 assumptions. No DMA. No clock programming: LK has already
  brought the UART up (stock cmdline: earlycon=msm_hsl_uart,0x78af000).
**/

#include <Base.h>
#include <Library/BaseLib.h>
#include <Library/IoLib.h>
#include <Library/PcdLib.h>
#include <Library/SerialPortLib.h>

#define MSM_UART_MR1      0x00
#define MSM_UART_MR2      0x04
#define MSM_UART_CSR      0x08
#define MSM_UART_SR       0x08
#define MSM_UART_CR       0x10
#define MSM_UART_IMR      0x14
#define MSM_UART_ISR      0x14
#define MSM_UART_IPR      0x18
#define MSM_UART_TFWR     0x1C
#define MSM_UART_RFWR     0x20

#define UARTDM_DMRX       0x34
#define UARTDM_DMEN       0x3C
#define UARTDM_NCF_TX     0x40
#define UARTDM_TF         0x70
#define UARTDM_RF         0x70

#define MSM_UART_MR1_RX_RDY_CTL        BIT7

#define MSM_UART_CR_RESET_RX           (1U << 4)
#define MSM_UART_CR_RESET_TX           (2U << 4)
#define MSM_UART_CR_RESET_ERR          (3U << 4)
#define MSM_UART_CR_RESET_BREAK_INT    (4U << 4)
#define MSM_UART_CR_RESET_CTS          (7U << 4)
#define MSM_UART_CR_RESET_STALE_INT    (8U << 4)
#define MSM_UART_CR_RESET_RFR          (14U << 4)
#define MSM_UART_CR_PROTECTION_EN      (16U << 4)
#define MSM_UART_CR_STALE_EVENT_EN     (80U << 4)
#define MSM_UART_CR_RESET_TX_READY     (3U << 8)
#define MSM_UART_CR_TX_ENABLE          BIT2
#define MSM_UART_CR_RX_ENABLE          BIT0

#define MSM_UART_SR_TX_READY           BIT2
#define MSM_UART_SR_RX_READY           BIT0
#define MSM_UART_ISR_TX_READY          BIT7

/* MR2: 8 data bits (0x3 << 4), 1 stop bit (0x1 << 2), no parity. */
#define MSM_UART_MR2_8N1               0x34
#define MSM_UART_TX_WAIT_COUNT         500000U

STATIC UINTN  mUartBase = 0;

STATIC VOID
MsmUartWrite (
  IN UINTN  Offset,
  IN UINT32 Value
  )
{
  MmioWrite32 (mUartBase + Offset, Value);
}

STATIC UINT32
MsmUartRead (
  IN UINTN  Offset
  )
{
  return MmioRead32 (mUartBase + Offset);
}

STATIC VOID
MsmUartReset (
  VOID
  )
{
  /* Mirrors msm_reset() in msm_serial.c:1007-1026. */
  MsmUartWrite (MSM_UART_CR, MSM_UART_CR_RESET_RX);
  MsmUartWrite (MSM_UART_CR, MSM_UART_CR_RESET_TX);
  MsmUartWrite (MSM_UART_CR, MSM_UART_CR_RESET_ERR);
  MsmUartWrite (MSM_UART_CR, MSM_UART_CR_RESET_BREAK_INT);
  MsmUartWrite (MSM_UART_CR, MSM_UART_CR_RESET_CTS);
  MsmUartWrite (MSM_UART_CR, MSM_UART_CR_RESET_RFR);
  MsmUartWrite (MSM_UART_MR1, MsmUartRead (MSM_UART_MR1) & ~MSM_UART_MR1_RX_RDY_CTL);

  /* Disable all UARTDM DMA/stale modes. */
  MsmUartWrite (UARTDM_DMEN, 0);
}

EFI_STATUS
EFIAPI
SerialPortInitialize (
  VOID
  )
{
  mUartBase = (UINTN) PcdGet64 (PcdDebugUartPortBase);
  if (mUartBase == 0) {
    return EFI_UNSUPPORTED;
  }

  /*
   * Deliberately do NOT touch GCC clock registers or MSM_UART_CSR.
   * LK left the port running at the debug baud rate. Programming an
   * unverified RCG sequence here would be a guess.
   */
  MsmUartReset ();

  MsmUartWrite (MSM_UART_MR2, MSM_UART_MR2_8N1);
  MsmUartWrite (MSM_UART_TFWR, 10);
  MsmUartWrite (MSM_UART_IPR, 8);
  MsmUartWrite (MSM_UART_CR, MSM_UART_CR_PROTECTION_EN);

  MsmUartReset ();

  MsmUartWrite (MSM_UART_CR, MSM_UART_CR_TX_ENABLE | MSM_UART_CR_RX_ENABLE);
  MsmUartWrite (MSM_UART_IMR, 0);

  MsmUartWrite (MSM_UART_CR, MSM_UART_CR_RESET_STALE_INT);
  MsmUartWrite (UARTDM_DMRX, 0xFFFFFF);
  MsmUartWrite (MSM_UART_CR, MSM_UART_CR_STALE_EVENT_EN);

  return EFI_SUCCESS;
}

UINTN
EFIAPI
SerialPortWrite (
  IN UINT8  *Buffer,
  IN UINTN  NumberOfBytes
  )
{
  UINTN  Index;
  UINTN  Sent;
  UINT32 Word;
  UINT32 Status;
  UINT32 Timeout;

  if (mUartBase == 0 || Buffer == NULL) {
    return 0;
  }

  Sent = 0;
  while (Sent < NumberOfBytes) {
    Timeout = MSM_UART_TX_WAIT_COUNT;
    do {
      Status = MsmUartRead (MSM_UART_SR);
      if ((Status & MSM_UART_SR_TX_READY) != 0) {
        break;
      }
    } while (--Timeout != 0);

    if (Timeout == 0) {
      break;
    }

    Word = 0;
    for (Index = 0; Index < 4 && Sent < NumberOfBytes; Index++) {
      Word |= ((UINT32) Buffer[Sent]) << (Index * 8);
      Sent++;
    }

    /* UARTDM consumes up to four bytes per 32-bit TF write. */
    MsmUartWrite (UARTDM_TF, Word);
  }

  return Sent;
}

UINTN
EFIAPI
SerialPortRead (
  OUT UINT8  *Buffer,
  IN  UINTN  NumberOfBytes
  )
{
  UINTN  Index;
  UINT32 Word;

  if (mUartBase == 0 || Buffer == NULL) {
    return 0;
  }

  if ((MsmUartRead (MSM_UART_SR) & MSM_UART_SR_RX_READY) == 0) {
    return 0;
  }

  Word = MsmUartRead (UARTDM_RF);
  for (Index = 0; Index < 4 && Index < NumberOfBytes; Index++) {
    Buffer[Index] = (UINT8) (Word >> (Index * 8));
  }

  return Index;
}

BOOLEAN
EFIAPI
SerialPortPoll (
  VOID
  )
{
  if (mUartBase == 0) {
    return FALSE;
  }

  return (MsmUartRead (MSM_UART_SR) & MSM_UART_SR_RX_READY) != 0;
}

EFI_STATUS
EFIAPI
SerialPortSetAttributes (
  IN OUT UINT64              *BaudRate,
  IN OUT UINT32              *ReceiveFifoDepth,
  IN OUT UINT32              *Timeout,
  IN OUT EFI_PARITY_TYPE     *Parity,
  IN OUT UINT8               *DataBits,
  IN OUT EFI_STOP_BITS_TYPE  *StopBits
  )
{
  if ((BaudRate != NULL) && (*BaudRate != 115200)) {
    return EFI_UNSUPPORTED;
  }
  if ((DataBits != NULL) && (*DataBits != 8)) {
    return EFI_UNSUPPORTED;
  }
  if ((Parity != NULL) && (*Parity != NoParity)) {
    return EFI_UNSUPPORTED;
  }
  return EFI_SUCCESS;
}

EFI_STATUS
EFIAPI
SerialPortSetControl (
  IN UINT32  Control
  )
{
  return EFI_UNSUPPORTED;
}

EFI_STATUS
EFIAPI
SerialPortGetControl (
  OUT UINT32  *Control
  )
{
  if (Control != NULL) {
    *Control = 0;
  }
  return EFI_SUCCESS;
}
