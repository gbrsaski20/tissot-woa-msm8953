/** @file
  Draws the eMMC bring-up status straight onto the framebuffer.

  Tissot has no working input device in UEFI, so the Shell cannot be used to
  run `drivers` or `map -r`. This module waits for the SD/MMC stack to settle,
  paints the three facts that actually matter for the Windows bring-up, and
  then halts. The result is readable on the panel with no interaction at all.

    Box A  (0,0)     green : at least one BlockIo handle exists -> eMMC readable
                     red   : no BlockIo handle at all
    Box B  (130,0)   green : EFI_SD_MMC_PASS_THRU present -> SdMmcPciHcDxe bound
                     red   : absent
    Box C  (260,0)   green : NON_DISCOVERABLE_DEVICE present -> TissotSdccDxe ran
                     red   : absent
    Row    (0,140)   one white 24x24 square per BlockIo handle (capped at 10)

  On dispatch the panel first flashes solid magenta. That proves this DXE
  driver was reached at all; a completely dark panel means the failure is
  earlier (BootShim / FD placement).

  Halting on purpose: while CpuDeadLoop() spins the SimpleInit LVGL timers stop
  running, so nothing repaints over the result.

  SPDX-License-Identifier: BSD-2-Clause-Patent
**/

#include <Uefi.h>
#include <Library/BaseLib.h>
#include <Library/DebugLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiLib.h>
#include <Protocol/BlockIo.h>
#include <Protocol/GraphicsOutput.h>
#include <Protocol/NonDiscoverableDevice.h>
#include <Protocol/SdMmcPassThru.h>

//
// Long enough for NonDiscoverablePciDeviceDxe -> SdMmcPciHcDxe -> EmmcDxe to
// finish binding, but shorter than SimpleInit's 10 second boot menu timeout so
// the panel still shows this instead of the menu.
//
#define DIAG_DELAY_SECONDS  1

#define BOX_SIZE            120
#define BOX_GAP             10
#define COUNT_BOX           64
#define COUNT_GAP           12
#define COUNT_MAX           10

STATIC
VOID
DiagFill (
  IN EFI_GRAPHICS_OUTPUT_PROTOCOL  *Gop,
  IN UINTN                          X,
  IN UINTN                          Y,
  IN UINTN                          Width,
  IN UINTN                          Height,
  IN UINT8                          Red,
  IN UINT8                          Green,
  IN UINT8                          Blue
  )
{
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL  Color;

  Color.Red      = Red;
  Color.Green    = Green;
  Color.Blue     = Blue;
  Color.Reserved = 0;
  Gop->Blt (Gop, &Color, EfiBltVideoFill, 0, 0, X, Y, Width, Height, 0);
}

STATIC
VOID
DiagBox (
  IN EFI_GRAPHICS_OUTPUT_PROTOCOL  *Gop,
  IN UINTN                          Column,
  IN BOOLEAN                        Good
  )
{
  UINTN  X;

  X = Column * (BOX_SIZE + BOX_GAP);
  if (Good) {
    DiagFill (Gop, X, 0, BOX_SIZE, BOX_SIZE, 0x00, 0xFF, 0x00);
  } else {
    DiagFill (Gop, X, 0, BOX_SIZE, BOX_SIZE, 0xFF, 0x00, 0x00);
  }
}

STATIC
VOID
EFIAPI
TissotEmmcDiagNotify (
  IN EFI_EVENT  Event,
  IN VOID      *Context
  )
{
  EFI_GRAPHICS_OUTPUT_PROTOCOL  *Gop;
  EFI_HANDLE                    *Handles;
  VOID                          *Interface;
  UINTN                          Count;
  UINTN                          Index;
  BOOLEAN                        HasPassThru;
  BOOLEAN                        HasNonDiscoverable;

  gBS->CloseEvent (Event);

  Gop = NULL;
  if (EFI_ERROR (gBS->LocateProtocol (&gEfiGraphicsOutputProtocolGuid,
                                      NULL, (VOID **) &Gop))) {
    CpuDeadLoop ();
  }

  Handles = NULL;
  Count   = 0;
  if (EFI_ERROR (gBS->LocateHandleBuffer (ByProtocol, &gEfiBlockIoProtocolGuid,
                                          NULL, &Count, &Handles))) {
    Count = 0;
  }

  Interface = NULL;
  HasPassThru = (BOOLEAN) !EFI_ERROR (
                              gBS->LocateProtocol (
                                     &gEfiSdMmcPassThruProtocolGuid,
                                     NULL,
                                     &Interface
                                     )
                              );

  Interface = NULL;
  HasNonDiscoverable = (BOOLEAN) !EFI_ERROR (
                                    gBS->LocateProtocol (
                                           &gEdkiiNonDiscoverableDeviceProtocolGuid,
                                           NULL,
                                           &Interface
                                           )
                                    );

  //
  // Clear the panel first so the boot menu underneath cannot be mistaken for
  // part of the result.
  //
  DiagFill (Gop, 0, 0,
            Gop->Mode->Info->HorizontalResolution,
            Gop->Mode->Info->VerticalResolution,
            0x00, 0x00, 0x00);

  // Freeze UEFI timers before painting anything, otherwise SimpleInit
  // repaints the menu over the result within a fraction of a second.
  gBS->RaiseTPL (TPL_HIGH_LEVEL);

  DiagBox (Gop, 0, (BOOLEAN) (Count > 0));
  DiagBox (Gop, 1, HasPassThru);
  DiagBox (Gop, 2, HasNonDiscoverable);

  //
  // One LARGE square per BlockIo handle.  Raise TPL first: CpuDeadLoop() alone
  // still lets SimpleInit's timers fire and repaint over the result.
  //
  for (Index = 0; Index < Count && Index < COUNT_MAX; Index++) {
    DiagFill (Gop,
              Index * (COUNT_BOX + COUNT_GAP), BOX_SIZE + BOX_GAP * 2,
              COUNT_BOX, COUNT_BOX,
              0xFF, 0xFF, 0xFF);
  }

  DEBUG ((
    DEBUG_ERROR,
    "TissotEmmcDiag: BlockIo=%d PassThru=%d NonDiscoverable=%d\n",
    (UINT32) Count,
    (UINT32) HasPassThru,
    (UINT32) HasNonDiscoverable
    ));

  if (Handles != NULL) {
    FreePool (Handles);
  }

  CpuDeadLoop ();
}

EFI_STATUS
EFIAPI
TissotEmmcDiagDxeEntryPoint (
  IN EFI_HANDLE        ImageHandle,
  IN EFI_SYSTEM_TABLE  *SystemTable
  )
{
  EFI_STATUS                     Status;
  EFI_EVENT                      Timer;
  EFI_GRAPHICS_OUTPUT_PROTOCOL  *Gop;

  //
  // Paint an unmistakable magenta frame the moment this driver is dispatched.
  // If the panel stays dark / goes straight to Android, UEFI never got as far
  // as this DXE driver, so the fault is in BootShim or FD placement rather
  // than in the SD/MMC stack.
  //
  Gop = NULL;
  if (!EFI_ERROR (gBS->LocateProtocol (&gEfiGraphicsOutputProtocolGuid,
                                       NULL, (VOID **) &Gop))) {
    DiagFill (Gop, 0, 0,
              Gop->Mode->Info->HorizontalResolution,
              Gop->Mode->Info->VerticalResolution,
              0xFF, 0x00, 0xFF);
  }

  Timer  = NULL;
  Status = gBS->CreateEvent (EVT_TIMER, TPL_CALLBACK,
                             TissotEmmcDiagNotify, NULL, &Timer);
  if (EFI_ERROR (Status)) {
    return Status;
  }

  Status = gBS->SetTimer (Timer, TimerRelative,
                          (UINT64) DIAG_DELAY_SECONDS * 10000000ULL);
  if (EFI_ERROR (Status)) {
    gBS->CloseEvent (Timer);
  }

  return EFI_SUCCESS;
}
