/*
 * TissotEmmcDxe - standalone eMMC (SDCC1) block driver for Xiaomi Mi A1 (tissot, MSM8953)
 *
 * Why this exists (verified against LK / Linux / EDK2 sources):
 *   - LK's target_uninit() does: CMD7 deselect, CMD5 SLEEP, then sdhci_mode_disable()
 *     (HC_MODE = 0 @ core+0x78).  When UEFI starts, the SDHCI command engine is dead and
 *     the card is asleep.  Standard registers still read fine, commands never run.
 *   - SdMmcPciHcDxe skips slots whose PRESENT_STATE[16]==0 when SlotType==Removable
 *     (this controller reports exactly that; Linux needs SDHCI_QUIRK_BROKEN_CARD_DETECTION).
 *   - Qualcomm power-IRQ handshake (PWRCTL_STATUS/CLEAR/CTL) is never serviced there.
 *
 * This driver replays LK's proven init (sdhci_msm_init + sdhci_init + mmc init), talks to the
 * controller directly (polled, ADMA2 with PIO fallback), and publishes a BlockIo.
 *
 * v3: reads are proven correct on hardware (GPT CRC ok, ADMA==PIO, BCD readable), yet
 * bootmgfw still reported 0xc000000d on a BCD that is byte-identical to Microsoft's own
 * installer BCD.  The one difference left is the open mode: the panel opens the BCD with
 * EFI_FILE_MODE_READ only, Windows Boot Manager opens it READ|WRITE.  So writes are now
 * implemented, but ONLY from the ESP upwards - everything below WRITE_FLOOR_LBA belongs to
 * Qualcomm (persist / modemst1 / modemst2 / fsc / fsg) and can never be written.
 * A diagnostic panel is drawn on the GOP framebuffer so the result is readable from a photo.
 */
#ifdef HOSTTEST
#include "hostshim.h"
#else
#include <Uefi.h>
#include <Protocol/BlockIo.h>
#include <Protocol/GraphicsOutput.h>
#include <Protocol/DevicePath.h>
#include <Protocol/SimpleFileSystem.h>
#include <Guid/FileInfo.h>
#endif

#define DRV_VERSION "v4"

/* ------------------------------------------------------------------ hardware map */
#define HC_BASE    0x07824900ULL   /* SDHCI "hc_mem"  */
#define CORE_BASE  0x07824000ULL   /* SDCC "core_mem" (MCI / vendor) */
#define GCC_BASE   0x01800000ULL

#define CORE_MCI_VERSION  (CORE_BASE + 0x050)
#define CORE_HC_MODE      (CORE_BASE + 0x078)
#define CORE_PWRCTL_STAT  (CORE_BASE + 0x0DC)
#define CORE_PWRCTL_MASK  (CORE_BASE + 0x0E0)
#define CORE_PWRCTL_CLR   (CORE_BASE + 0x0E4)
#define CORE_PWRCTL_CTL   (CORE_BASE + 0x0E8)

#define HC_VENDOR_SPEC    (HC_BASE + 0x10C)
#define HC_VENDOR_CAPS0   (HC_BASE + 0x11C)

#define GCC_SDCC1_CMD_RCGR (GCC_BASE + 0x42004)
#define GCC_SDCC1_CFG_RCGR (GCC_BASE + 0x42008)
#define GCC_SDCC1_M        (GCC_BASE + 0x4200C)
#define GCC_SDCC1_N        (GCC_BASE + 0x42010)
#define GCC_SDCC1_APPS_CBCR (GCC_BASE + 0x42018)
#define GCC_SDCC1_AHB_CBCR  (GCC_BASE + 0x4201C)

/* SDHCI standard register offsets (relative to HC_BASE) */
#define R_BLKSZ      0x04
#define R_BLKCNT     0x06
#define R_ARG        0x08
#define R_TMODE      0x0C
#define R_CMD        0x0E
#define R_RESP       0x10
#define R_BUF        0x20
#define R_PSTATE     0x24
#define R_HCTL       0x28
#define R_PWR        0x29
#define R_CLK        0x2C
#define R_TOUT       0x2E
#define R_SWRST      0x2F
#define R_NINT       0x30
#define R_EINT       0x32
#define R_NINT_EN    0x34
#define R_EINT_EN    0x36
#define R_NINT_SIG   0x38
#define R_EINT_SIG   0x3A
#define R_HCTL2      0x3E
#define R_CAPS       0x40
#define R_ADMA_ADDR  0x58
#define R_HCVER      0xFE

#ifdef FAKE_DISK
__asm__(".section .rdata,\"dr\"\n.balign 512\n.global gFakeDisk\ngFakeDisk:\n.incbin \"fake.img\"\n.global gFakeDiskEnd\ngFakeDiskEnd:\n.text\n");
extern UINT8 gFakeDisk[], gFakeDiskEnd[];
#endif

#define MAX_CHUNK_BLOCKS 256            /* 128 KiB bounce buffer */
#define BOUNCE_BYTES     (MAX_CHUNK_BLOCKS * 512)

/* Safety fence for writes.  The GPT of this phone is: ... Qualcomm partitions ... ,
 * p52 ESP @ 58593281 (489 MiB), p51 "pe" @ 59596800 (2000 MiB), p53 "win" @ 63692800.
 * Everything below the ESP is bootloader/modem/persist territory; a write there bricks
 * the phone.  So BlkWrite refuses any LBA below this fence regardless of what the caller
 * asks for.  Re-derive this value if the partition layout ever changes. */
#define WRITE_FLOOR_LBA  58593281ULL

/* ------------------------------------------------------------------ platform ops */
#ifndef HOSTTEST
static EFI_BOOT_SERVICES *gBS;
static EFI_SYSTEM_TABLE  *gST;

static inline UINT32 Rd32(UINT64 a){ UINT32 v; __asm__ volatile("ldr %w0,[%1]":"=r"(v):"r"(a):"memory"); return v; }
static inline UINT16 Rd16(UINT64 a){ UINT32 v; __asm__ volatile("ldrh %w0,[%1]":"=r"(v):"r"(a):"memory"); return (UINT16)v; }
static inline UINT8  Rd8 (UINT64 a){ UINT32 v; __asm__ volatile("ldrb %w0,[%1]":"=r"(v):"r"(a):"memory"); return (UINT8)v; }
static inline void Wr32(UINT64 a,UINT32 v){ __asm__ volatile("str %w0,[%1]"::"r"(v),"r"(a):"memory"); }
static inline void Wr16(UINT64 a,UINT16 v){ __asm__ volatile("strh %w0,[%1]"::"r"((UINT32)v),"r"(a):"memory"); }
static inline void Wr8 (UINT64 a,UINT8 v) { __asm__ volatile("strb %w0,[%1]"::"r"((UINT32)v),"r"(a):"memory"); }

static void Stall(UINTN us){ gBS->Stall(us); }

static void CacheFlushInv(void *p, UINTN len)
{
  UINT64 ctr; UINTN line, a, e;
  __asm__ volatile("mrs %0, ctr_el0":"=r"(ctr));
  line = 4UL << ((ctr >> 16) & 0xF);
  a = (UINTN)p & ~(line - 1); e = (UINTN)p + len;
  for (; a < e; a += line) __asm__ volatile("dc civac, %0"::"r"(a):"memory");
  __asm__ volatile("dsb sy":::"memory");
}

static void *PlatAllocDma(UINTN pages)
{
  EFI_PHYSICAL_ADDRESS a = 0xFFFFFFFFULL;
  if (EFI_ERROR(gBS->AllocatePages(AllocateMaxAddress, EfiBootServicesData, pages, &a))) return NULL;
  return (void *)(UINTN)a;
}
#endif /* !HOSTTEST */

/* ------------------------------------------------------------------ tiny libc */
#ifndef HOSTTEST
#pragma clang optimize off
void *memset(void *d, int c, UINTN n){ UINT8 *p=d; while(n--) *p++=(UINT8)c; return d; }
void *memcpy(void *d, const void *s, UINTN n){
  UINT8 *p=d; const UINT8 *q=s;
  if ((((UINTN)p | (UINTN)q) & 7) == 0) { UINT64 *pp=(UINT64*)p; const UINT64 *qq=(const UINT64*)q; while (n >= 8) { *pp++ = *qq++; n -= 8; } p=(UINT8*)pp; q=(const UINT8*)qq; }
  while(n--) *p++=*q++; return d; }
void *memmove(void *d, const void *s, UINTN n){
  UINT8 *p=d; const UINT8 *q=s;
  if (p < q) { while(n--) *p++=*q++; } else { p+=n; q+=n; while(n--) *--p=*--q; }
  return d; }
int memcmp(const void *a, const void *b, UINTN n){
  const UINT8 *p=a,*q=b; while(n--){ if(*p!=*q) return *p-*q; p++; q++; } return 0; }
#pragma clang optimize on
#endif

/* ------------------------------------------------------------------ log */
#define LOG_LINES 100
#define LOG_COLS  96
static char  gLog[LOG_LINES][LOG_COLS];
static UINTN gLogN;

static void LogPutc(char **p, char *e, char c){ if (*p < e) *(*p)++ = c; }
static void LogHex(char **p, char *e, UINT64 v, int width)
{
  int i, started = 0;
  for (i = 15; i >= 0; i--) {
    int d = (int)((v >> (i*4)) & 0xF);
    if (d || started || i < width) {
      started = 1;
      LogPutc(p, e, (char)(d < 10 ? '0'+d : 'a'+d-10));
    }
  }
  if (!started) LogPutc(p, e, '0');
}
static void Logf(const char *fmt, ...)
{
  __builtin_va_list ap; char *p, *e;
  if (gLogN >= LOG_LINES) return;
  p = gLog[gLogN]; e = p + LOG_COLS - 1;
  __builtin_va_start(ap, fmt);
  for (; *fmt; fmt++) {
    if (*fmt != '%') { LogPutc(&p, e, *fmt); continue; }
    fmt++;
    int w = 0, lng = 0;
    while (*fmt >= '0' && *fmt <= '9') { w = w*10 + (*fmt - '0'); fmt++; }
    if (*fmt == 'l') { lng = 1; fmt++; }
    if (*fmt == 'x') {
      UINT64 v = lng ? __builtin_va_arg(ap, UINT64) : (UINT64)__builtin_va_arg(ap, UINT32);
      LogHex(&p, e, v, w);
    } else if (*fmt == 'd') {
      UINT64 v = lng ? __builtin_va_arg(ap, UINT64) : (UINT64)__builtin_va_arg(ap, UINT32);
      char t[24]; int n = 0;
      if (!v) t[n++] = '0';
      while (v) { t[n++] = (char)('0' + v % 10); v /= 10; }
      while (n--) LogPutc(&p, e, t[n]);
    } else if (*fmt == 's') {
      const char *s = __builtin_va_arg(ap, const char *);
      while (s && *s) LogPutc(&p, e, *s++);
    } else if (*fmt == 'c') {
      LogPutc(&p, e, (char)__builtin_va_arg(ap, UINT32));
    } else if (*fmt == '%') LogPutc(&p, e, '%');
  }
  __builtin_va_end(ap);
  *p = 0; gLogN++;
}

/* ------------------------------------------------------------------ driver state */
typedef struct {
  UINT32  Resp[4];
  UINT16  Int, Err;
  UINT32  Idx, Arg, Rt, Blocks;
  BOOLEAN Read;
  const char *Why;
} CMD;
enum { RT_NONE, RT_R1, RT_R1B, RT_R2, RT_R3 };

typedef struct { UINT8 Width; BOOLEAN Hs; UINT32 Hz; const char *Name; } PROFILE;

static struct {
  BOOLEAN Ok;
  UINT64  Sectors;
  UINT32  Ocr, Rca, BaseHz, CurHz;
  BOOLEAN SectorMode, Pio;
  UINT8   Width; BOOLEAN Hs;
  const char *Profile;
  UINT8   ExtRev;
} E;

#pragma pack(1)
typedef struct { UINT16 Attr; UINT16 Len; UINT32 Addr; } ADMA32;
#pragma pack()

static UINT8  *gBounce;
static ADMA32 *gAdma;
static UINT8   gExt[512];

/* ------------------------------------------------------------------ small helpers */
static UINT32 GccBaseClk(void)
{
  UINT32 cfg = Rd32(GCC_SDCC1_CFG_RCGR);
  UINT32 src = (cfg >> 8) & 7, hid = cfg & 0x1F, mode = (cfg >> 12) & 3;
  UINT64 pr, rate;
  switch (src) {
    case 0: pr = 19200000ULL;   break;   /* XO          */
    case 1: pr = 800000000ULL;  break;   /* GPLL0       */
    case 2: pr = 1152000000ULL; break;   /* GPLL4       */
    case 4: pr = 400000000ULL;  break;   /* GPLL0 / 2   */
    default: return 0;
  }
  rate = pr * 2 / (hid ? (hid + 1) : 2);
  if (mode) {
    UINT32 m = Rd32(GCC_SDCC1_M) & 0xFF, n = Rd32(GCC_SDCC1_N) & 0xFF;
    UINT32 nn = (~n + m) & 0xFF;
    if (nn) rate = rate * m / nn;
  }
  return (UINT32)rate;
}

static void ResetLines(void)
{
  UINT32 t;
  Wr8(HC_BASE + R_SWRST, 0x06);
  for (t = 0; t < 100000; t += 100) { if (!(Rd8(HC_BASE + R_SWRST) & 0x06)) break; Stall(100); }
}

/* Qualcomm power-IRQ handshake (mirrors LK sdhci_clear_power_ctrl_irq / Linux handle_pwr_irq) */
static UINT32 PwrIrqService(UINT32 waitUs)
{
  UINT32 st = 0, t = 0, ack = 0, retry;
  for (;;) {
    st = Rd32(CORE_PWRCTL_STAT) & 0xF;
    if (st || t >= waitUs) break;
    Stall(100); t += 100;
  }
  if (!st) return 0;
  Wr32(CORE_PWRCTL_CLR, st);
  for (retry = 0; retry < 10 && (Rd32(CORE_PWRCTL_STAT) & st); retry++) { Wr32(CORE_PWRCTL_CLR, st); Stall(10); }
  if (st & 0x3) ack |= 0x1;      /* bus on/off success */
  if (st & 0xC) ack |= 0x4;      /* io signal success  */
  Wr32(CORE_PWRCTL_CTL, ack);
  return st;
}

static EFI_STATUS SetClock(UINT32 hz)
{
  UINT32 n = 0, t; UINT16 v;
  Wr16(HC_BASE + R_CLK, 0);                       /* stop SD clock + internal clock (as LK) */
  if (hz < E.BaseHz) {
    for (n = 1; n < 1023; n++) if (E.BaseHz / (2 * n) <= hz) break;   /* 10-bit divider, max 1023 */
  }
  v = (UINT16)(((n & 0xFF) << 8) | (((n >> 8) & 3) << 6) | 1);
  Wr16(HC_BASE + R_CLK, v);
  for (t = 0; t < 50000; t += 10) { if (Rd16(HC_BASE + R_CLK) & 2) break; Stall(10); }
  if (!(Rd16(HC_BASE + R_CLK) & 2)) return EFI_TIMEOUT;
  Wr16(HC_BASE + R_CLK, (UINT16)(v | 4));
  E.CurHz = n ? E.BaseHz / (2 * n) : E.BaseHz;
  return EFI_SUCCESS;
}

static void SetBusWidth(UINT8 w)
{
  UINT8 h = Rd8(HC_BASE + R_HCTL) & ~(UINT8)0x22;
  if (w == 8) h |= 0x20; else if (w == 4) h |= 0x02;
  Wr8(HC_BASE + R_HCTL, h);
}

/* ------------------------------------------------------------------ host init (LK sdhci_msm_init + sdhci_init) */
static EFI_STATUS HostInit(void)
{
  UINT32 t, ver, caps;

  /* clocks must be on (LK leaves them on; just make sure) */
  if (Rd32(GCC_SDCC1_AHB_CBCR) & 0x80000000u)  { Wr32(GCC_SDCC1_AHB_CBCR,  Rd32(GCC_SDCC1_AHB_CBCR)  | 1); Stall(100); }
  if (Rd32(GCC_SDCC1_APPS_CBCR) & 0x80000000u) { Wr32(GCC_SDCC1_APPS_CBCR, Rd32(GCC_SDCC1_APPS_CBCR) | 1); Stall(100); }

  Wr32(HC_VENDOR_SPEC, 0xA1C);                              /* LK: SDCC_VENDOR_SPECIFIC_FUNC */
  Wr32(CORE_HC_MODE, Rd32(CORE_HC_MODE) | 0x1);             /* HC_MODE_EN  (LK turned it OFF) */
  Wr32(CORE_HC_MODE, Rd32(CORE_HC_MODE) | (1u << 13));      /* FF_CLK_SW_RST_DIS */
  Stall(200);

  Wr8(HC_BASE + R_SWRST, 0x01);                             /* soft reset all */
  for (t = 0; t < 100000; t += 100) { if (!(Rd8(HC_BASE + R_SWRST) & 1)) break; Stall(100); }
  if (Rd8(HC_BASE + R_SWRST) & 1) return EFI_TIMEOUT;

  PwrIrqService(1000);                                       /* ack anything the reset raised */
  Wr32(CORE_PWRCTL_MASK, 0xF);

  ver = Rd32(CORE_MCI_VERSION);
  caps = Rd32(HC_BASE + R_CAPS);
  if (((ver >> 28) >= 1) && ((ver & 0xFF) != 0x11) && ((ver & 0xFF) != 0x12))
    Wr32(HC_VENDOR_CAPS0, caps | (1u << 26));                /* advertise 1.8V (eMMC VCCQ) */

  Wr8(HC_BASE + R_PWR, 0x0A);                                /* 1.8V, bus off */
  Wr8(HC_BASE + R_PWR, 0x0B);                                /* 1.8V, bus on  */
  PwrIrqService(100000);

  Wr8(HC_BASE + R_HCTL, 0x10);                               /* ADMA2 (32-bit), 1-bit bus */
  Wr16(HC_BASE + R_HCTL2, 0);
  Wr16(HC_BASE + R_NINT_EN, 0x00FF);                         /* status bits only; no signals (polled) */
  Wr16(HC_BASE + R_EINT_EN, 0x03FF);
  Wr16(HC_BASE + R_NINT_SIG, 0);
  Wr16(HC_BASE + R_EINT_SIG, 0);
  Wr8(HC_BASE + R_TOUT, 0xE);
  return EFI_SUCCESS;
}

/* ------------------------------------------------------------------ command engine */
static EFI_STATUS CmdSend(CMD *c)
{
  UINT32 t, i, nblk = c->Blocks;
  UINT16 flags = 0, tm = 0, st = 0;
  c->Why = ""; c->Int = c->Err = 0;

  for (t = 0; ; t += 100) {
    if (!(Rd32(HC_BASE + R_PSTATE) & 3)) break;
    if (t >= 200000) { c->Why = "inhibit"; return EFI_TIMEOUT; }
    Stall(100);
  }
  switch (c->Rt) {
    case RT_R1:  flags = 2 | 0x08 | 0x10; break;
    case RT_R1B: flags = 3 | 0x08 | 0x10; break;
    case RT_R2:  flags = 1 | 0x08; break;
    case RT_R3:  flags = 2; break;
    default: break;
  }
  if (nblk) flags |= 0x20;

  Wr8(HC_BASE + R_TOUT, 0xE);
  Wr32(HC_BASE + R_NINT, 0xFFFFFFFFu);                       /* clear normal+error status */

  if (nblk) {
    if (!E.Pio) {
      UINT32 bytes = nblk * 512, off = 0, k = 0;
      while (bytes) {
        UINT32 l = bytes > 0x8000 ? 0x8000 : bytes;
        gAdma[k].Attr = 0x21; gAdma[k].Len = (UINT16)l; gAdma[k].Addr = (UINT32)(UINTN)(gBounce + off);
        off += l; bytes -= l; k++;
      }
      gAdma[k - 1].Attr = 0x23;                              /* valid | end */
      CacheFlushInv(gAdma, k * sizeof(ADMA32));
      CacheFlushInv(gBounce, nblk * 512);
      Wr32(HC_BASE + R_ADMA_ADDR, (UINT32)(UINTN)gAdma);
      tm |= 1;                                               /* DMA enable */
    }
    Wr16(HC_BASE + R_BLKSZ, 512);
    Wr16(HC_BASE + R_BLKCNT, (UINT16)nblk);
    if (c->Read) tm |= 0x10;
    if (nblk > 1) tm |= 0x20 | 0x02 | 0x04;                  /* multi | blkcnt-en | auto-CMD12 */
  }
  Wr32(HC_BASE + R_ARG, c->Arg);
  Wr16(HC_BASE + R_TMODE, tm);
  Wr16(HC_BASE + R_CMD, (UINT16)((c->Idx << 8) | flags));

  for (t = 0; ; t += 10) {                                   /* command complete */
    st = Rd16(HC_BASE + R_NINT);
    if (st & 0x8000) { c->Why = "cmd-err"; goto fail; }
    if (st & 1) break;
    if (t >= 300000) { c->Why = "cmd-timeout"; goto fail; }
    Stall(10);
  }
  Wr16(HC_BASE + R_NINT, 1);
  for (i = 0; i < 4; i++) c->Resp[i] = Rd32(HC_BASE + R_RESP + i * 4);

  if (nblk && E.Pio) {
    for (i = 0; i < nblk; i++) {
      UINT32 w;
      for (t = 0; ; t += 10) {
        st = Rd16(HC_BASE + R_NINT);
        if (st & 0x8000) { c->Why = "pio-err"; goto fail; }
        if (st & 0x20) break;                                /* buffer read ready */
        if (t >= 1000000) { c->Why = "pio-timeout"; goto fail; }
        Stall(10);
      }
      Wr16(HC_BASE + R_NINT, 0x20);
      for (w = 0; w < 128; w++) {
        UINT32 v = Rd32(HC_BASE + R_BUF);
        UINT8 *d = gBounce + i * 512 + w * 4;
        d[0] = (UINT8)v; d[1] = (UINT8)(v >> 8); d[2] = (UINT8)(v >> 16); d[3] = (UINT8)(v >> 24);
      }
    }
  }
  if (nblk || c->Rt == RT_R1B) {                             /* transfer complete / busy released */
    for (t = 0; ; t += 10) {
      st = Rd16(HC_BASE + R_NINT);
      if (st & 0x8000) { c->Why = "xfer-err"; goto fail; }
      if (st & 2) break;
      if (t >= 3000000) { c->Why = "xfer-timeout"; goto fail; }
      Stall(10);
    }
    Wr16(HC_BASE + R_NINT, 2);
  }
  if (nblk && !E.Pio) CacheFlushInv(gBounce, nblk * 512);
  return EFI_SUCCESS;

fail:
  c->Int = Rd16(HC_BASE + R_NINT); c->Err = Rd16(HC_BASE + R_EINT);
  ResetLines();
  return EFI_DEVICE_ERROR;
}

/* data command with automatic ADMA2 -> PIO fallback (ADMA is the LK-proven path, PIO the safety net) */
static EFI_STATUS DataCmd(CMD *c)
{
  EFI_STATUS s = CmdSend(c);
  if (s && !E.Pio) {
    Logf("  ADMA2 failed (%s int=%04x err=%04x) -> PIO", c->Why, c->Int, c->Err);
    E.Pio = TRUE;
    s = CmdSend(c);
  }
  return s;
}

static EFI_STATUS Cmd(UINT32 idx, UINT32 arg, UINT32 rt, CMD *out)
{
  CMD c; EFI_STATUS s;
  memset(&c, 0, sizeof c); c.Idx = idx; c.Arg = arg; c.Rt = rt;
  s = CmdSend(&c); if (out) *out = c; return s;
}

static void LogCmdFail(const char *n, CMD *c, EFI_STATUS s)
{
  Logf("  %s FAIL(%x) %s int=%04x err=%04x", n, (UINT32)s, c->Why, c->Int, c->Err);
}

/* ------------------------------------------------------------------ eMMC protocol */
static EFI_STATUS WaitTran(void)
{
  UINT32 i; CMD c;
  for (i = 0; i < 400; i++) {
    if (Cmd(13, E.Rca << 16, RT_R1, &c) == EFI_SUCCESS) {
      if (c.Resp[0] & 0x80) return EFI_DEVICE_ERROR;                       /* SWITCH_ERROR */
      if (((c.Resp[0] >> 9) & 0xF) == 4 && (c.Resp[0] & 0x100)) return EFI_SUCCESS;
    }
    Stall(1000);
  }
  return EFI_TIMEOUT;
}

static EFI_STATUS Switch(UINT32 idx, UINT32 val)
{
  CMD c; EFI_STATUS s = Cmd(6, (3u << 24) | (idx << 16) | (val << 8), RT_R1B, &c);
  if (s) { LogCmdFail("CMD6", &c, s); return s; }
  return WaitTran();
}

static EFI_STATUS ReadExtCsd(void)
{
  CMD c; EFI_STATUS s;
  memset(&c, 0, sizeof c); c.Idx = 8; c.Rt = RT_R1; c.Blocks = 1; c.Read = TRUE;
  s = DataCmd(&c);
  if (s) { LogCmdFail("CMD8", &c, s); return s; }
  memcpy(gExt, gBounce, 512);
  return EFI_SUCCESS;
}

static UINT64 ExtSectors(void){ return (UINT64)gExt[212] | ((UINT64)gExt[213] << 8) | ((UINT64)gExt[214] << 16) | ((UINT64)gExt[215] << 24); }

static EFI_STATUS CardInit(const PROFILE *p)
{
  CMD c; EFI_STATUS s; UINT32 i; UINT64 sec1;

  E.Rca = 1;
  SetBusWidth(1); Wr16(HC_BASE + R_HCTL2, 0);
  s = SetClock(400000);
  if (s) { Logf("  clk400k FAIL base=%d", E.BaseHz); return s; }
  Stall(2000);

  s = Cmd(0, 0, RT_NONE, &c);                                 /* GO_IDLE: also wakes a SLEEPing card */
  if (s) { LogCmdFail("CMD0", &c, s); return s; }
  Stall(3000);
  for (i = 0; i < 300; i++) {
    s = Cmd(1, 0x40FF8000u, RT_R3, &c);
    if (s) { LogCmdFail("CMD1", &c, s); return s; }
    if (c.Resp[0] & 0x80000000u) break;
    Stall(5000);
  }
  if (!(c.Resp[0] & 0x80000000u)) { Logf("  CMD1 busy forever ocr=%08x", c.Resp[0]); return EFI_TIMEOUT; }
  E.Ocr = c.Resp[0]; E.SectorMode = (E.Ocr & 0x40000000u) != 0;

  s = Cmd(2, 0, RT_R2, &c);
  if (s) { LogCmdFail("CMD2", &c, s); return s; }
  Logf("  CID %08x %08x %08x %08x", c.Resp[3], c.Resp[2], c.Resp[1], c.Resp[0]);
  s = Cmd(3, E.Rca << 16, RT_R1, &c);
  if (s) { LogCmdFail("CMD3", &c, s); return s; }
  s = Cmd(7, E.Rca << 16, RT_R1, &c);
  if (s) { LogCmdFail("CMD7", &c, s); return s; }
  Stall(1000);

  s = ReadExtCsd(); if (s) return s;
  sec1 = ExtSectors(); E.ExtRev = gExt[192];
  Logf("  EXT_CSD rev=%d sectors=%d type=%02x pcfg=%02x", E.ExtRev, (UINT32)sec1, gExt[196], gExt[179]);
  if (!sec1) { Logf("  EXT_CSD sectors=0"); return EFI_DEVICE_ERROR; }

  if (gExt[179] & 7) Switch(179, gExt[179] & ~7u);            /* make sure user area is selected */

  if (p->Width > 1) {
    s = Switch(183, p->Width == 8 ? 2 : 1);
    if (s) { Logf("  bus-width %d rejected", p->Width); return s; }
    SetBusWidth(p->Width);
  }
  if (p->Hs) {
    s = Switch(185, 1);
    if (s) { Logf("  HS_TIMING rejected"); return s; }
    Wr16(HC_BASE + R_CLK, 0);                                 /* LK sdhci_set_uhs_mode: stop clk, set mode, restart */
    Wr16(HC_BASE + R_HCTL2, 1);                               /* SDR25 as LK does for HS */
  }
  s = SetClock(p->Hz);
  if (s) { Logf("  clk %d FAIL", p->Hz); return s; }
  Stall(1000);

  s = ReadExtCsd();                                           /* verify the faster bus actually works */
  if (s) return s;
  if (ExtSectors() != sec1) { Logf("  verify mismatch %d vs %d", (UINT32)ExtSectors(), (UINT32)sec1); return EFI_DEVICE_ERROR; }

  E.Sectors = sec1; E.Width = p->Width; E.Hs = p->Hs; E.Profile = p->Name;
  return EFI_SUCCESS;
}

static EFI_STATUS EmmcRead(UINT64 lba, UINT32 count, UINT8 *dst)
{
#ifdef FAKE_DISK
  if ((lba + count) * 512 > (UINT64)(gFakeDiskEnd - gFakeDisk)) return EFI_DEVICE_ERROR;
  memcpy(dst, gFakeDisk + lba * 512, (UINTN)count * 512); return EFI_SUCCESS;
#endif
  while (count) {
    UINT32 n = count > MAX_CHUNK_BLOCKS ? MAX_CHUNK_BLOCKS : count, tries;
    CMD c; EFI_STATUS s = EFI_DEVICE_ERROR;
    for (tries = 0; tries < 3; tries++) {
      memset(&c, 0, sizeof c);
      c.Idx = n > 1 ? 18 : 17; c.Arg = (UINT32)(E.SectorMode ? lba : lba * 512);
      c.Rt = RT_R1; c.Blocks = n; c.Read = TRUE;
      s = DataCmd(&c);
      if (!s) break;
    }
    if (s) return EFI_DEVICE_ERROR;
    memcpy(dst, gBounce, n * 512);
    dst += n * 512; lba += n; count -= n;
  }
  return EFI_SUCCESS;
}

static EFI_STATUS EmmcWrite(UINT64 lba, UINT32 count, const UINT8 *src)
{
#ifdef FAKE_DISK
  if ((lba + count) * 512 > (UINT64)(gFakeDiskEnd - gFakeDisk)) return EFI_DEVICE_ERROR;
  memcpy(gFakeDisk + lba * 512, src, (UINTN)count * 512); return EFI_SUCCESS;
#endif
  while (count) {
    UINT32 n = count > MAX_CHUNK_BLOCKS ? MAX_CHUNK_BLOCKS : count, tries;
    CMD c; EFI_STATUS s = EFI_DEVICE_ERROR;
    memcpy(gBounce, src, n * 512);                           /* DMA source: bounce buffer */
    for (tries = 0; tries < 3; tries++) {
      memset(&c, 0, sizeof c);
      c.Idx = n > 1 ? 25 : 24;                               /* CMD25 WRITE_MULTIPLE / CMD24 WRITE_BLOCK */
      c.Arg = (UINT32)(E.SectorMode ? lba : lba * 512);
      c.Rt = RT_R1; c.Blocks = n; c.Read = FALSE;            /* Read=FALSE -> TMODE direction = write */
      s = CmdSend(&c);                                       /* no PIO fallback: PIO write path is not implemented */
      if (!s) break;
    }
    if (s) return EFI_DEVICE_ERROR;
    src += n * 512; lba += n; count -= n;
  }
  return EFI_SUCCESS;
}

static EFI_STATUS EmmcBringUp(void)
{
#ifdef FAKE_DISK
  E.Ok = TRUE; E.Sectors = (UINT64)(gFakeDiskEnd - gFakeDisk) / 512; E.SectorMode = TRUE; E.Profile = "FAKE DISK (qemu glue test)"; E.BaseHz = 1; E.CurHz = 1;
  Logf("FAKE_DISK build: hardware path bypassed"); return EFI_SUCCESS;
#endif
  static const PROFILE profiles[] = {
    { 8, TRUE,  50000000, "8bit HS 50MHz"  },
    { 8, FALSE, 25000000, "8bit 25MHz"     },
    { 4, FALSE, 20000000, "4bit 20MHz"     },
    { 1, FALSE, 12500000, "1bit 12.5MHz"   },
  };
  UINT32 pi, ver; UINT32 gcc, capHz;
  EFI_STATUS s = EFI_DEVICE_ERROR;

  Logf("pre: hcmode=%08x pst=%08x hctl=%02x pwr=%02x clk=%04x",
       Rd32(CORE_HC_MODE), Rd32(HC_BASE + R_PSTATE), Rd8(HC_BASE + R_HCTL), Rd8(HC_BASE + R_PWR), Rd16(HC_BASE + R_CLK));
  Logf("pre: caps=%08x hctl2=%04x vspec=%08x mci=%08x", Rd32(HC_BASE + R_CAPS), Rd16(HC_BASE + R_HCTL2), Rd32(HC_VENDOR_SPEC), Rd32(CORE_MCI_VERSION));
  Logf("gcc: cfg=%08x apps=%08x ahb=%08x", Rd32(GCC_SDCC1_CFG_RCGR), Rd32(GCC_SDCC1_APPS_CBCR), Rd32(GCC_SDCC1_AHB_CBCR));

  gcc = GccBaseClk();
  capHz = ((Rd32(HC_BASE + R_CAPS) >> 8) & 0xFF) * 1000000u;
  E.BaseHz = (gcc >= 1000000u && gcc <= 400000000u) ? gcc : capHz;
  Logf("base clk=%dHz (rcg=%d caps=%d)", E.BaseHz, gcc, capHz);

  for (pi = 0; pi < sizeof(profiles) / sizeof(profiles[0]); pi++) {
    Logf("try profile: %s", profiles[pi].Name);
    s = HostInit();
    if (s) { Logf("  HostInit FAIL(%x)", (UINT32)s); continue; }
    ver = Rd32(CORE_HC_MODE);
    if (pi == 0) Logf("post: hcmode=%08x pwr=%02x pwrctl=%x", ver, Rd8(HC_BASE + R_PWR), Rd32(CORE_PWRCTL_STAT));
    s = CardInit(&profiles[pi]);
    if (!s) { E.Ok = TRUE; return EFI_SUCCESS; }
  }
  return s;
}


/* ------------------------------------------------------------------ integrity self-checks (core, host-testable) */
static UINT32 Rd32le(const UINT8 *p){ return (UINT32)p[0] | ((UINT32)p[1] << 8) | ((UINT32)p[2] << 16) | ((UINT32)p[3] << 24); }
static UINT64 Rd64le(const UINT8 *p){ return (UINT64)Rd32le(p) | ((UINT64)Rd32le(p + 4) << 32); }
static UINT32 Crc32(const UINT8 *p, UINTN n)
{
  UINT32 c = 0xFFFFFFFFu; UINTN i; int k;
  for (i = 0; i < n; i++) { c ^= p[i]; for (k = 0; k < 8; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1))); }
  return ~c;
}

static UINT8 gSec[512];
static UINT8 gGpt[32768];
static UINT8 gTestA[BOUNCE_BYTES], gTestB[BOUNCE_BYTES];

static void Ascii8(char *o, const UINT8 *p, UINTN n)
{ UINTN i; for (i = 0; i < n; i++) o[i] = (p[i] >= 0x20 && p[i] < 0x7F) ? (char)p[i] : '.'; o[n] = 0; }

static void SelfTestAdmaVsPio(void)
{
  UINT32 lba, bad = 0, done = 0;
  if (E.Pio) { Logf("selftest ADMA/PIO: skipped (PIO already primary)"); return; }
  for (lba = 0; lba < 2048; lba += MAX_CHUNK_BLOCKS) {
    E.Pio = FALSE;
    if (EmmcRead(lba, MAX_CHUNK_BLOCKS, gTestA) || E.Pio) { Logf("selftest: ADMA read @%d failed", lba); return; }
    E.Pio = TRUE;
    if (EmmcRead(lba, MAX_CHUNK_BLOCKS, gTestB)) { E.Pio = FALSE; Logf("selftest: PIO read @%d failed", lba); return; }
    if (memcmp(gTestA, gTestB, sizeof gTestA)) bad++;
    done++;
  }
  E.Pio = FALSE;
  Logf("selftest ADMA vs PIO over 1MiB: %s (%d/%d chunks differ)", bad ? "MISMATCH" : "identical", bad, done);
}

static void GptSummary(void)
{
  UINT32 hsz, crc, calc, num, esz, ecrc, i, used = 0, shown = 0, sectors;
  UINT64 elba; UINT8 hdr[512];
  if (EmmcRead(1, 1, gSec)) { Logf("GPT: LBA1 read FAILED"); return; }
  if (memcmp(gSec, "EFI PART", 8)) { Logf("GPT: no signature at LBA1"); return; }
  memcpy(hdr, gSec, 512);
  hsz = Rd32le(hdr + 12); crc = Rd32le(hdr + 16);
  if (hsz < 92 || hsz > 512) { Logf("GPT: bad header size %d", hsz); return; }
  hdr[16] = hdr[17] = hdr[18] = hdr[19] = 0; calc = Crc32(hdr, hsz);
  elba = Rd64le(hdr + 72); num = Rd32le(hdr + 80); esz = Rd32le(hdr + 84); ecrc = Rd32le(hdr + 88);
  Logf("GPT header CRC %s  entries=%d x %d  backup@%d", calc == crc ? "OK" : "BAD", num, esz, (UINT32)Rd64le(hdr + 32));
  if (!esz || esz > 512 || (UINT64)num * esz > sizeof gGpt) { Logf("GPT: entry array too big/odd, skipped"); return; }
  sectors = (num * esz + 511) / 512;
  if (EmmcRead(elba, sectors, gTestA)) { Logf("GPT: entries read FAILED"); return; }
  memcpy(gGpt, gTestA, num * esz);
  Logf("GPT entries CRC %s", Crc32(gGpt, num * esz) == ecrc ? "OK" : "BAD");
  for (i = 0; i < num; i++) {
    const UINT8 *e = gGpt + i * esz; UINT32 z = 0, k; const char *tag = NULL;
    static const UINT8 tEsp[8] = {0x28,0x73,0x2A,0xC1,0x1F,0xF8,0xD2,0x11}, tBd[8] = {0xA2,0xA0,0xD0,0xEB,0xE5,0xB9,0x33,0x44},
                       tMsr[8] = {0x16,0xE3,0xC9,0xE3,0x5C,0x0B,0xB8,0x4D}, tRe[8] = {0xA4,0xBB,0x94,0xDE,0xD1,0x06,0x40,0x4D};
    for (k = 0; k < 16; k++) z |= e[k];
    if (!z) continue;
    used++;
    if (!memcmp(e, tEsp, 8)) tag = "ESP"; else if (!memcmp(e, tBd, 8)) tag = "MS-DATA";
    else if (!memcmp(e, tMsr, 8)) tag = "MSR"; else if (!memcmp(e, tRe, 8)) tag = "WINRE";
    if (tag && shown < 14) {
      UINT64 f = Rd64le(e + 32), l = Rd64le(e + 40); char nm[13], oem[9], fs[9]; UINT32 q;
      for (q = 0; q < 12; q++) { UINT8 c = e[56 + q * 2]; nm[q] = (c >= 0x20 && c < 0x7F) ? (char)c : (c ? '?' : ' '); } nm[12] = 0;
      oem[0] = fs[0] = 0;
      if (!EmmcRead(f, 1, gSec)) {
        Ascii8(oem, gSec + 3, 8);
        if (!memcmp(gSec + 3, "NTFS    ", 8)) memcpy(fs, "NTFS", 5);
        else if (!memcmp(gSec + 0x52, "FAT32   ", 8)) memcpy(fs, "FAT32", 6);
        else if (!memcmp(gSec + 0x36, "FAT16", 5)) memcpy(fs, "FAT16", 6);
        else if (!memcmp(gSec + 0x36, "FAT12", 5)) memcpy(fs, "FAT12", 6);
        else memcpy(fs, "?", 2);
        if (gSec[510] != 0x55 || gSec[511] != 0xAA) memcpy(fs, "nosig", 6);
      }
      Logf("#%d %s %s %dMiB @%d fs=%s", i + 1, tag, nm, (UINT32)((l - f + 1) / 2048), (UINT32)f, fs);
      shown++;
    }
  }
  Logf("GPT: %d partitions in use (showing ESP / Windows-type only)", used);
}

/* ------------------------------------------------------------------ UEFI glue */
#ifndef HOSTTEST
#include "font8x8.inc"

EFI_GUID gEfiBlockIoProtocolGuid         = EFI_BLOCK_IO_PROTOCOL_GUID;
EFI_GUID gEfiDevicePathProtocolGuid      = EFI_DEVICE_PATH_PROTOCOL_GUID;
EFI_GUID gEfiGraphicsOutputProtocolGuid  = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;
static EFI_GUID gEndOfDxeGuid     = { 0x02ce967a, 0xdd7e, 0x4ffc, { 0x9e, 0xe7, 0x81, 0x0c, 0xf0, 0x47, 0x08, 0x80 } };
static EFI_GUID gReadyToBootGuid  = { 0x7ce88fb3, 0x4bd7, 0x4679, { 0x87, 0xa8, 0xa8, 0xd8, 0xde, 0xe5, 0x0d, 0x0b } };
static EFI_GUID gSimpleFsGuid     = { 0x964e5b22, 0x6459, 0x11d2, { 0x8e, 0x39, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b } };
static EFI_GUID gFileInfoGuid     = { 0x09576e92, 0x6d3f, 0x11d2, { 0x8e, 0x39, 0x00, 0xa0, 0xc9, 0x69, 0x72, 0x3b } };

#pragma pack(1)
typedef struct { VENDOR_DEVICE_PATH Ven; EFI_DEVICE_PATH_PROTOCOL End; } EMMC_DP;
#pragma pack()
/* v4: device path.  v2/v3 published  MemMap(EfiMemoryMappedIO) + MSG_EMMC_DP(0x1D) + HD().
 * The eMMC messaging node is only 5 bytes long (4-byte header + UINT8 SlotNumber) and the
 * subtype 0x1D was added in UEFI 2.7, so Windows' device-path parser has no case for it and
 * rejects the whole path with STATUS_INVALID_PARAMETER - which is exactly the 0xc000000d
 * bootmgfw reported while the BCD itself was provably readable.
 * A HW_VENDOR (VenHw) node is the canonical "opaque platform device" form that Windows boot
 * code handles for every non-PCI storage controller (Qualcomm UFS drivers use the same shape).
 * PartitionDxe appends the HD() node on top of this, giving  VenHw + HD(partition). */
static EMMC_DP gDp = {
  { { HARDWARE_DEVICE_PATH, HW_VENDOR_DP, { sizeof(VENDOR_DEVICE_PATH), 0 } },
    { 0x7b3f1c2e, 0x4a55, 0x4d8b, { 0x9c, 0x11, 0x2f, 0x6a, 0x88, 0x3d, 0x51, 0x07 } } },
  { END_DEVICE_PATH_TYPE, END_ENTIRE_DEVICE_PATH_SUBTYPE, { sizeof(EFI_DEVICE_PATH_PROTOCOL), 0 } }
};

static EFI_BLOCK_IO_MEDIA gMedia;
static EFI_BLOCK_IO_PROTOCOL gBlkIo;
static EFI_HANDLE gBlkHandle;
static BOOLEAN gBusy;

static EFI_STATUS EFIAPI BlkReset(EFI_BLOCK_IO_PROTOCOL *t, BOOLEAN ext){ return EFI_SUCCESS; }
static EFI_STATUS EFIAPI BlkRead(EFI_BLOCK_IO_PROTOCOL *t, UINT32 id, EFI_LBA lba, UINTN size, VOID *buf)
{
  EFI_STATUS s;
  if (id != gMedia.MediaId) return EFI_MEDIA_CHANGED;
  if (size == 0) return EFI_SUCCESS;                      /* spec: zero length always succeeds, even with NULL buffer */
  if (!buf) return EFI_INVALID_PARAMETER;
  if (size % 512) return EFI_BAD_BUFFER_SIZE;
  if (lba + size / 512 > E.Sectors) return EFI_INVALID_PARAMETER;
  if (gBusy) return EFI_DEVICE_ERROR;
  gBusy = TRUE;
  s = EmmcRead(lba, (UINT32)(size / 512), (UINT8 *)buf);
  gBusy = FALSE;
  return s;
}
static EFI_STATUS EFIAPI BlkWrite(EFI_BLOCK_IO_PROTOCOL *t, UINT32 id, EFI_LBA lba, UINTN size, VOID *buf)
{
  EFI_STATUS s;
  if (id != gMedia.MediaId) return EFI_MEDIA_CHANGED;
  if (size == 0) return EFI_SUCCESS;
  if (!buf) return EFI_INVALID_PARAMETER;
  if (size % 512) return EFI_BAD_BUFFER_SIZE;
  if (lba + size / 512 > E.Sectors) return EFI_INVALID_PARAMETER;
  if (lba < WRITE_FLOOR_LBA) return EFI_WRITE_PROTECTED;      /* Qualcomm region: never */
  if (E.Pio) return EFI_DEVICE_ERROR;                         /* ADMA2 required for writes */
  if (gBusy) return EFI_DEVICE_ERROR;
  gBusy = TRUE;
  s = EmmcWrite(lba, (UINT32)(size / 512), (UINT8 *)buf);
  gBusy = FALSE;
  return s;
}
static EFI_STATUS EFIAPI BlkFlush(EFI_BLOCK_IO_PROTOCOL *t){ return EFI_SUCCESS; }


/* ---- ESP / BCD inspection through the firmware's own Fat driver (what bootmgfw sees) ---- */
static UINT64 gInfoBuf[64];

static EFI_STATUS OpenSize(EFI_FILE_PROTOCOL *root, CHAR16 *path, EFI_FILE_PROTOCOL **out, UINT64 *size)
{
  EFI_FILE_PROTOCOL *f; UINTN isz = sizeof gInfoBuf; EFI_STATUS s;
  s = root->Open(root, &f, path, EFI_FILE_MODE_READ, 0);
  if (EFI_ERROR(s)) return s;
  s = f->GetInfo(f, &gFileInfoGuid, &isz, gInfoBuf);
  if (EFI_ERROR(s)) { f->Close(f); return s; }
  *size = ((EFI_FILE_INFO *)gInfoBuf)->FileSize; *out = f;
  return EFI_SUCCESS;
}

static void InspectBcd(EFI_FILE_PROTOCOL *root, UINTN vol)
{
  EFI_FILE_PROTOCOL *f; UINT64 sz; EFI_STATUS s; UINT8 *a = NULL, *b = NULL; UINTN n, got, off;
  UINT32 x = 0, i, seq1, seq2, chk, hb;
  static CHAR16 *names[] = { L"\\EFI\\Microsoft\\Boot\\bootmgfw.efi", L"\\EFI\\Microsoft\\Boot\\BCD.LOG", L"\\EFI\\Microsoft\\Boot\\BCD.LOG1",
                             L"\\EFI\\Microsoft\\Boot\\BCD.LOG2", L"\\EFI\\BOOT\\BOOTAA64.EFI" };
  static const char *shortn[] = { "bootmgfw.efi", "BCD.LOG", "BCD.LOG1", "BCD.LOG2", "BOOTAA64.EFI" };

  for (i = 0; i < 5; i++) {
    s = OpenSize(root, names[i], &f, &sz);
    if (!EFI_ERROR(s)) { Logf("  %s: %d bytes", shortn[i], (UINT32)sz); f->Close(f); }
    else if (i == 0 || i == 4) Logf("  %s: not found (%x)", shortn[i], (UINT32)s);
  }
  s = OpenSize(root, L"\\EFI\\Microsoft\\Boot\\BCD", &f, &sz);
  if (EFI_ERROR(s)) { Logf("  BCD: open FAILED (%x) -> this alone explains the boot error", (UINT32)s); return; }
  Logf("  BCD: %d bytes", (UINT32)sz);
  {                                                            /* what bootmgfw actually does: open READ|WRITE */
    EFI_FILE_PROTOCOL *fw = NULL;
    EFI_STATUS ws = root->Open(root, &fw, L"\\EFI\\Microsoft\\Boot\\BCD",
                               EFI_FILE_MODE_READ | EFI_FILE_MODE_WRITE, 0);
    Logf("  BCD open READ|WRITE: %s (%x)", EFI_ERROR(ws) ? "FAILED" : "ok", (UINT32)ws);
    if (!EFI_ERROR(ws) && fw) fw->Close(fw);
  }
  if (sz == 0 || sz > 0x400000) { Logf("  BCD: size looks wrong (0 or >4MiB)"); f->Close(f); return; }
  n = (UINTN)sz;
  if (EFI_ERROR(gBS->AllocatePool(EfiBootServicesData, n, (VOID **)&a)) || EFI_ERROR(gBS->AllocatePool(EfiBootServicesData, n, (VOID **)&b))) { f->Close(f); return; }
  got = n; s = f->Read(f, &got, a);
  if (EFI_ERROR(s) || got != n) { Logf("  BCD: whole-file read FAILED st=%x got=%d", (UINT32)s, (UINT32)got); goto out; }
  f->SetPosition(f, 0);
  for (off = 0; off < n; ) {                                 /* second pass in odd 3000-byte pieces */
    UINTN w = n - off > 3000 ? 3000 : n - off; got = w;
    s = f->Read(f, &got, b + off);
    if (EFI_ERROR(s) || got != w) { Logf("  BCD: chunked read FAILED @%d st=%x", (UINT32)off, (UINT32)s); goto out; }
    off += w;
  }
  Logf("  BCD: 2 read passes %s", memcmp(a, b, n) ? "DIFFER (data unstable!)" : "identical");
  if (memcmp(a, "regf", 4)) { Logf("  BCD: NOT a registry hive (first bytes %02x %02x %02x %02x)", a[0], a[1], a[2], a[3]); goto out; }
  seq1 = Rd32le(a + 4); seq2 = Rd32le(a + 8); chk = Rd32le(a + 0x1FC); hb = Rd32le(a + 0x28);
  for (i = 0; i < 127; i++) x ^= Rd32le(a + i * 4);
  if (x == 0xFFFFFFFFu) x = 0xFFFFFFFEu; else if (x == 0) x = 1;
  Logf("  BCD hive: regf ok  seq=%d/%d %s  hdr-checksum %s", seq1, seq2, seq1 == seq2 ? "(clean)" : "(DIRTY, needs .LOG)", x == chk ? "ok" : "BAD");
  Logf("  BCD hive: bins=%d  file=%d  %s  hbin@4096 %s", hb, (UINT32)sz, (UINT64)hb + 4096 == sz ? "size matches" : "size MISMATCH",
       (n >= 4100 && !memcmp(a + 4096, "hbin", 4)) ? "ok" : "MISSING");
out:
  if (a) gBS->FreePool(a);
  if (b) gBS->FreePool(b);
  f->Close(f);
}

static void ProbeWim(EFI_FILE_PROTOCOL *root);

static void InspectVolumes(void)
{
  UINTN n = 0, i, hits = 0; EFI_HANDLE *h = NULL;
  if (EFI_ERROR(gBS->LocateHandleBuffer(ByProtocol, &gSimpleFsGuid, NULL, &n, &h)) || !h) { Logf("SimpleFS: no volumes"); return; }
  Logf("SimpleFS volumes: %d (firmware FVs + eMMC partitions)", (UINT32)n);
  for (i = 0; i < n; i++) {
    EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *sfs = NULL; EFI_FILE_PROTOCOL *root = NULL, *efi = NULL;
    if (EFI_ERROR(gBS->HandleProtocol(h[i], &gSimpleFsGuid, (VOID **)&sfs)) || !sfs) continue;
    if (EFI_ERROR(sfs->OpenVolume(sfs, &root)) || !root) continue;
    if (!EFI_ERROR(root->Open(root, &efi, L"\\EFI", EFI_FILE_MODE_READ, 0))) {
      efi->Close(efi); hits++;
      Logf("volume %d has \\EFI:", (UINT32)i); InspectBcd(root, i); ProbeWim(root);
    }
    root->Close(root);
  }
  if (!hits) Logf("no volume with \\EFI found: ESP not mounted/readable by firmware");
  gBS->FreePool(h);
}

/* bootmgr loads \sources\boot.wim (451-503 MB, i.e. very high LBAs) into the ramdisk right
 * after the BCD.  If reads only work near LBA 0 the boot dies there with a different error,
 * so probe the head and the very last 4 KiB of the wim here. */
static void ProbeWim(EFI_FILE_PROTOCOL *root)
{
  EFI_FILE_PROTOCOL *f; UINT64 sz; UINT8 b[16]; UINTN got = 16; EFI_STATUS s;
  s = OpenSize(root, L"\\sources\\boot.wim", &f, &sz);
  if (EFI_ERROR(s)) { Logf("  boot.wim: not found (%x)", (UINT32)s); return; }
  s = f->Read(f, &got, b);
  if (EFI_ERROR(s) || got != 16) {
    Logf("  boot.wim %d B: head read FAILED %x", (UINT32)sz, (UINT32)s);
    f->Close(f); return;
  }
  Logf("  boot.wim %d B sig=%c%c%c%c%c", (UINT32)sz, b[0], b[1], b[2], b[3], b[4]);
  s = f->SetPosition(f, sz - 4096);
  if (!EFI_ERROR(s)) { got = 4096; s = f->Read(f, &got, gTestA); }
  Logf("  boot.wim tail@%d read: %s (%d B)", (UINT32)(sz - 4096), EFI_ERROR(s) ? "FAILED" : "ok", (UINT32)got);
  f->Close(f);
}

/* ---- diagnostic panel on the GOP framebuffer ---- */
static BOOLEAN ShowPanel(UINT32 bandRgb)
{
  EFI_GRAPHICS_OUTPUT_PROTOCOL *g = NULL;
  EFI_GRAPHICS_OUTPUT_BLT_PIXEL *px; UINTN pages, W, H, scale, cw, lh, i, row, col, gy, gx, hdr;
  EFI_PHYSICAL_ADDRESS a = 0;

  if (EFI_ERROR(gBS->LocateProtocol(&gEfiGraphicsOutputProtocolGuid, NULL, (VOID **)&g)) || !g || !g->Mode || !g->Mode->Info) return FALSE;
  W = g->Mode->Info->HorizontalResolution; if (W < 320) return FALSE;
  scale = W >= 900 ? 2 : 1; cw = 8 * scale; lh = 9 * scale + (scale > 1 ? 2 : 0); hdr = 3 * lh;
  H = hdr + gLogN * lh + lh; if (H > g->Mode->Info->VerticalResolution) H = g->Mode->Info->VerticalResolution;
  pages = (W * H * 4 + 4095) / 4096;
  if (EFI_ERROR(gBS->AllocatePages(AllocateAnyPages, EfiBootServicesData, pages, &a))) return FALSE;
  px = (EFI_GRAPHICS_OUTPUT_BLT_PIXEL *)(UINTN)a;
  for (i = 0; i < W * H; i++) { px[i].Blue = 0x14; px[i].Green = 0x10; px[i].Red = 0x10; px[i].Reserved = 0; }
  for (i = 0; i < W * hdr; i++) { px[i].Blue = (UINT8)bandRgb; px[i].Green = (UINT8)(bandRgb >> 8); px[i].Red = (UINT8)(bandRgb >> 16); }

  for (row = 0; row <= gLogN; row++) {
    const char *s; UINTN y0, n;
    char title[LOG_COLS];
    if (row == 0) {
      const char *t = "TISSOT EMMC " DRV_VERSION " :: "; n = 0;
      while (t[n]) { title[n] = t[n]; n++; }
      { const char *r = E.Ok ? "OK" : "FAILED"; UINTN k = 0; while (r[k]) title[n++] = r[k++]; }
      title[n] = 0; s = title; y0 = lh;
    } else { s = gLog[row - 1]; y0 = hdr + (row - 1) * lh; }
    for (col = 0; s[col] && (col + 1) * cw <= W; col++) {
      unsigned char ch = (unsigned char)s[col]; const UINT8 *gl = gFont8x8[ch & 0x7F];
      for (gy = 0; gy < 8 * scale; gy++) for (gx = 0; gx < 8 * scale; gx++) {
        if ((gl[gy / scale] >> (gx / scale)) & 1) {
          UINTN X = col * cw + gx, Y = y0 + gy;
          if (Y < H && X < W) { px[Y * W + X].Blue = 0xFF; px[Y * W + X].Green = 0xFF; px[Y * W + X].Red = 0xFF; }
        }
      }
    }
  }
  g->Blt(g, px, EfiBltBufferToVideo, 0, 0, 0, 0, W, H, 0);
  gBS->FreePages(a, pages);
  return TRUE;
}

static UINT32 gBand;
static VOID EFIAPI GopNotify(EFI_EVENT ev, VOID *ctx)
{
  static BOOLEAN done;
  if (done) return;
  if (ShowPanel(gBand)) { UINTN k, secs = E.Ok ? 20 : 20; done = TRUE; for (k = 0; k < secs; k++) gBS->Stall(1000000); }
}

static void CountHandles(UINTN *blk, UINTN *fs)
{
  UINTN n = 0; EFI_HANDLE *h = NULL;
  *blk = *fs = 0;
  if (!EFI_ERROR(gBS->LocateHandleBuffer(ByProtocol, &gEfiBlockIoProtocolGuid, NULL, &n, &h)) && h) { *blk = n; gBS->FreePool(h); }
  n = 0; h = NULL;
  if (!EFI_ERROR(gBS->LocateHandleBuffer(ByProtocol, &gSimpleFsGuid, NULL, &n, &h)) && h) { *fs = n; gBS->FreePool(h); }
}

static VOID EFIAPI ConnectNotify(EFI_EVENT ev, VOID *ctx)
{
  if (gBlkHandle) gBS->ConnectController(gBlkHandle, NULL, NULL, TRUE);
}

EFI_STATUS EFIAPI EfiMain(EFI_HANDLE image, EFI_SYSTEM_TABLE *st)
{
  EFI_STATUS s; UINTN b0, f0, b1, f1; UINT32 band; EFI_EVENT ev;
  gST = st; gBS = st->BootServices;

  Logf("TissotEmmcDxe " DRV_VERSION "  LK left: HC_MODE off + card asleep");
  gBounce = PlatAllocDma(BOUNCE_BYTES / 4096 + 1);
  gAdma   = PlatAllocDma(1);
  if (!gBounce || !gAdma) { Logf("alloc DMA buffers FAILED"); s = EFI_OUT_OF_RESOURCES; goto done; }
  memset(gBounce, 0, BOUNCE_BYTES); memset(gAdma, 0, 4096);

  s = EmmcBringUp();
  if (!s) {
    UINT8 *chk = (UINT8 *)gBounce;
    Logf("EMMC OK: %s base=%dMHz cur=%dkHz %s", E.Profile, E.BaseHz / 1000000, E.CurHz / 1000, E.Pio ? "PIO" : "ADMA2");
    Logf("size=%d sectors (%d MiB)  mode=%s", (UINT32)E.Sectors, (UINT32)(E.Sectors / 2048), E.SectorMode ? "sector" : "byte");
    if (!EmmcRead(0, 2, chk)) {
      Logf("LBA0 sig=%02x%02x  LBA1=%c%c%c%c%c%c%c%c %s", chk[510], chk[511], chk[512], chk[513], chk[514], chk[515], chk[516], chk[517], chk[518], chk[519],
           (chk[512] == 'E' && chk[513] == 'F' && chk[514] == 'I') ? "(GPT OK)" : "(no GPT!)");
    } else Logf("LBA0/1 read FAILED (pio=%d)", E.Pio);

    gMedia.MediaId = 1; gMedia.RemovableMedia = FALSE; gMedia.MediaPresent = TRUE; gMedia.LogicalPartition = FALSE;
    gMedia.ReadOnly = FALSE;                                 /* v3: writeable from WRITE_FLOOR_LBA up */
    gMedia.WriteCaching = FALSE; gMedia.BlockSize = 512; gMedia.IoAlign = 1;
    gMedia.LastBlock = E.Sectors - 1; gMedia.LogicalBlocksPerPhysicalBlock = 1; gMedia.OptimalTransferLengthGranularity = 1;
    gBlkIo.Revision = EFI_BLOCK_IO_PROTOCOL_REVISION2; gBlkIo.Media = &gMedia;
    gBlkIo.Reset = BlkReset; gBlkIo.ReadBlocks = BlkRead; gBlkIo.WriteBlocks = BlkWrite; gBlkIo.FlushBlocks = BlkFlush;

    CountHandles(&b0, &f0);
    s = gBS->InstallProtocolInterface(&gBlkHandle, &gEfiDevicePathProtocolGuid, EFI_NATIVE_INTERFACE, &gDp);
    if (!EFI_ERROR(s)) s = gBS->InstallProtocolInterface(&gBlkHandle, &gEfiBlockIoProtocolGuid, EFI_NATIVE_INTERFACE, &gBlkIo);
    Logf("publish BlockIo (write from LBA %d): %x", (UINT32)WRITE_FLOOR_LBA, (UINT32)s);
    if (!EFI_ERROR(s)) {
      gBS->ConnectController(gBlkHandle, NULL, NULL, TRUE);
      CountHandles(&b1, &f1);
      Logf("BlockIo handles %d -> %d, SimpleFS %d -> %d", (UINT32)b0, (UINT32)b1, (UINT32)f0, (UINT32)f1);
      if (b1 == b0 + 1) Logf("WARN: no partitions bound yet (retry at EndOfDxe)");
      SelfTestAdmaVsPio();
      GptSummary();
      InspectVolumes();
      gBS->CreateEventEx(EVT_NOTIFY_SIGNAL, TPL_CALLBACK, ConnectNotify, NULL, &gEndOfDxeGuid, &ev);
      gBS->CreateEventEx(EVT_NOTIFY_SIGNAL, TPL_CALLBACK, ConnectNotify, NULL, &gReadyToBootGuid, &ev);
    }
  }
done:
  E.Ok = !EFI_ERROR(s) && E.Ok;
#ifdef FAKE_DISK
  { UINTN li; for (li = 0; li < gLogN; li++) { CHAR16 w[LOG_COLS + 3]; UINTN q = 0; while (gLog[li][q]) { w[q] = (CHAR16)gLog[li][q]; q++; } w[q++] = L'\r'; w[q++] = L'\n'; w[q] = 0; gST->ConOut->OutputString(gST->ConOut, w); } }
#endif
  band = E.Ok ? 0x006020 : 0x901010; gBand = band;
  if (ShowPanel(band)) {
    UINTN secs = E.Ok ? 20 : 25, k; for (k = 0; k < secs; k++) gBS->Stall(1000000);       /* keep the panel readable */
  } else {                                                                              /* GOP not up yet: draw when it appears */
    EFI_EVENT gev; VOID *reg;
    if (!EFI_ERROR(gBS->CreateEvent(EVT_NOTIFY_SIGNAL, TPL_CALLBACK, GopNotify, NULL, &gev)))
      gBS->RegisterProtocolNotify(&gEfiGraphicsOutputProtocolGuid, gev, &reg);
  }
  return EFI_SUCCESS;                                                                    /* never block boot */
}
#endif /* !HOSTTEST */
