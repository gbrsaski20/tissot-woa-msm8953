# Msm8953UartSerialPortLib

Polling `SerialPortLib` for the UARTDM 1.4 block at `0x078af000` on MSM8953.

## Why this exists

Renegade's default `SerialPortLib` is `QcomGeniSerialPortLib`, which drives
GENI/QUPv3 hardware. `msm8953.dtsi:1673-1677` declares the console as
`qcom,msm-uartdm-v1.4`, and the measured stock cmdline contains
`earlycon=msm_hsl_uart,0x78af000`. Those are different IP blocks. Pointing
the GENI library at `0x78af000` would be wrong.

## Evidence used

All values come from `msm8953-mainline/linux` (fetched 2026-11-25):

| Item | Source |
|---|---|
| MR1/MR2/CSR/CR/IMR/ISR/IPR/TFWR/RFWR offsets | `drivers/tty/serial/msm_serial.c:33-128` |
| SR/ISR bits | `drivers/tty/serial/msm_serial.c:115-129` |
| `UARTDM_TF`, `UARTDM_RF`, `UARTDM_DMEN` | `drivers/tty/serial/msm_serial.c:58-59,126,135-143` |
| Reset order | `msm_serial.c:1007-1026` (`msm_reset`) |
| TX wait + `RESET_TX_READY` | `msm_serial.c:409-421` (`msm_wait_for_xmitr`) |
| 4-byte PIO writes to TF | `msm_serial.c:848-879` (`msm_handle_tx_pio`) |
| UART base / version / IRQ | `arch/arm64/boot/dts/qcom/msm8953.dtsi:1673-1677` |
| Runtime confirmation | `evidence/tissot-cmdline.txt` and `evidence/tissot-iomem.txt` |

CSR and SR deliberately share offset `0x08`, matching the Linux defines.

## Design decisions

- **No clock programming.** LK has already initialised the port — that is why
  `earlycon` works from the very first kernel message. Writing GCC RCG values
  without verifying halt polarity and M/N/D sequencing would be a guess.
  If the debug output is garbled, revisit `gcc-msm8953.c` and the baud table
  at `msm_serial.c:1066-1083` before touching anything.
- **No DMA.** `UARTDM_DMEN` is cleared; TX uses four-byte PIO writes.
- **PCD-driven base address.** Set
  `gQcomTokenSpaceGuid.PcdDebugUartPortBase|0x78af000` in the future
  `Platform/Xiaomi/msm8953` DSC. The PCD already exists in `QcomPkg.dec`.
- **`SerialPortSetAttributes`** accepts only 115200 8N1, which is what the
  stock cmdline and normal Qualcomm debug setup use.

## Integration (not done yet — needs the MSM8953 DSC/FDF)

1. Create `Platform/Xiaomi/msm8953/tissot.dsc` and `.fdf`.
2. Override `SerialPortLib` in the `[LibraryClasses]` section:
   `SerialPortLib|Silicon/Qualcomm/msm8953/Library/Msm8953UartSerialPortLib/Msm8953UartSerialPortLib.inf`
3. Set the PCD to `0x78af000`.
4. Build DEBUG and connect a 115200 8N1 USB-UART adapter to the console pins
   (gpio4/gpio5 per `msm8953.dtsi:548-552`).
5. Gate: readable characters on the host before any other driver is added.

Until that gate passes, this library is source-reviewed but **unvalidated on hardware**.
