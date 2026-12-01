/*++
    tissot_touch.h  -  Konstanta hardware untuk FocalTech FT5435 pada Xiaomi Mi A1
                       (tissot / MSM8953).

    Semua angka di bawah diambil dari sumber, bukan tebakan:

      - Alamat & pin : stock DTB 13-stock-ref/stock-dtb.dtb
                       /soc/i2c@78b7000/focaltech@38
                         reg               = 0x38
                         interrupts        = <65 2>      -> IRQ  GPIO 65
                         focaltech,reset-gpio = <&tlmm 64 0>  -> RST GPIO 64
                         focaltech,name    = "ft5435"
                         focaltech,family-id = 0x54
                       /soc/pinctrl@1000000/i2c_3/i2c_3_active
                         pins = gpio10, gpio11           -> SCL GPIO 10, SDA GPIO 11
                       /soc/pinctrl@1000000/pmx_ts_int_active
                         pins = gpio65
                       /soc/pinctrl@1000000/pmx_ts_reset_active
                         pins = gpio64

      - Layout TLMM : drivers/pinctrl/qcom/pinctrl-msm8953.c (Linux v5.15)
                       ctl_reg = 0x1000 * id      mux_bit = 2   (3 bit)
                       io_reg  = 0x4 + 0x1000*id  pull_bit = 0  (2 bit)
                                                  drv_bit  = 6  (3 bit)
                                                  oe_bit   = 9
                                                  in_bit   = 0
                                                  out_bit  = 1
--*/

#pragma once

#include <ntddk.h>

/* ---------------------------------------------------------------- alamat fisik */

#define TLMM_BASE_PA        0x01000000UL
#define TLMM_SIZE           0x00300000UL

#define GCC_BASE_PA         0x01800000UL
#define GCC_SIZE            0x00080000UL

#define BLSP1_QUP3_BASE_PA  0x078B7000UL
#define BLSP1_QUP3_SIZE     0x00000600UL

/* ------------------------------------------------------------------ pin touch */

#define PIN_SCL     10
#define PIN_SDA     11
#define PIN_RST     64
#define PIN_INT     65

/* --------------------------------------------------------------- register TLMM */

#define TLMM_CTL(id)        (0x1000UL * (ULONG)(id))
#define TLMM_IO(id)         (0x4UL    + 0x1000UL * (ULONG)(id))
#define TLMM_INTR_CFG(id)   (0x8UL    + 0x1000UL * (ULONG)(id))
#define TLMM_INTR_STAT(id)  (0xcUL    + 0x1000UL * (ULONG)(id))

#define CTL_MUX_SHIFT       2
#define CTL_MUX_MASK        (0x7UL << CTL_MUX_SHIFT)
#define CTL_PULL_SHIFT      0
#define CTL_PULL_MASK       (0x3UL << CTL_PULL_SHIFT)
#define CTL_DRV_SHIFT       6
#define CTL_DRV_MASK        (0x7UL << CTL_DRV_SHIFT)
#define CTL_OE              (1UL << 9)

#define IO_IN               (1UL << 0)
#define IO_OUT              (1UL << 1)

#define MUX_GPIO            0
#define PULL_NONE           0
#define PULL_DOWN           1
#define PULL_KEEPER         2
#define PULL_UP             3
#define DRV_2MA             0
#define DRV_8MA             2

/* ------------------------------------------------------------- FT5435 (FT5x46) */

#define FT_I2C_ADDR         0x38        /* 7-bit */

#define FT_REG_DEVMODE      0x00
#define FT_REG_TD_STATUS    0x02
#define FT_REG_CHIPID       0xA3
#define FT_REG_FWVER        0xA6
#define FT_REG_FWID         0xA8

#define FT_MAX_POINTS       10
#define FT_POINT_STRIDE     6           /* byte per titik pada FT5x46 */
#define FT_POINT_BASE       0x03

/* ---------------------------------------------------------- bit-bang I2C timing */

/* 100 kHz -> setengah periode 5 us */
#define I2C_HALF_US         5

/* ------------------------------------------------------------ diagnostik (reg) */

#define TISSOT_SVC_NAME     L"tissottouch"
#define TISSOT_DIAG_KEY     L"\\Registry\\Machine\\System\\CurrentControlSet\\Services\\tissottouch\\Diag"

/* nama nilai registry */
#define DIAG_STAGE          L"Stage"
#define DIAG_CTL10          L"Ctl10"
#define DIAG_CTL11          L"Ctl11"
#define DIAG_CTL64          L"Ctl64"
#define DIAG_CTL65          L"Ctl65"
#define DIAG_IO10           L"Io10"
#define DIAG_IO11           L"Io11"
#define DIAG_IO65           L"Io65"
#define DIAG_SCL_STUCK      L"SclStuck"
#define DIAG_SDA_STUCK      L"SdaStuck"
#define DIAG_ACK_ADDR       L"AckAddr"
#define DIAG_CHIPID         L"ChipId"
#define DIAG_DEVMODE        L"DevMode"
#define DIAG_TDSTATUS       L"TdStatus"
#define DIAG_FWVER          L"FwVer"
#define DIAG_FWID           L"FwId"
#define DIAG_ERR            L"LastError"
#define DIAG_REGS           L"RegDump"

/* tahap (Stage) untuk melacak sampai mana driver berhasil */
#define STAGE_NONE          0
#define STAGE_MAPPED        1
#define STAGE_PINS_CFG      2
#define STAGE_RESET_DONE    3
#define STAGE_BUS_IDLE      4
#define STAGE_ADDR_ACK      5
#define STAGE_CHIPID_OK     6
#define STAGE_READY         7

typedef struct _TISSOT_DEVICE {
    PVOID   Tlmm;
    ULONG   TlmmLen;
    PVOID   Gcc;
    ULONG   GccLen;
    PVOID   Qup;
    ULONG   QupLen;

    /* setengah periode bit-bang dalam mikrodetik; 5 = ~100 kHz */
    ULONG       HalfUs;

    /* alamat 7-bit efektif + urutan bit, diisi TissotI2cDetect */
    UCHAR       Addr7;
    BOOLEAN     MsbFirst;

    /* di-set kalau SCL/SDA tertahan rendah (rise time habis / bus short) */
    BOOLEAN     BusStuck;

    KSPIN_LOCK  Lock;
    ULONG       Stage;
    NTSTATUS    LastError;
} TISSOT_DEVICE, *PTISSOT_DEVICE;

/* ============================================ SPMI / boost VBUS OTG (PMI8940) */

/*
 * Modul terpisah, tissot_spmi.c. Dipakai untuk memeriksa dan menyalakan
 * boost 5 V VBUS pada PMI8940 - satu-satunya jalur yang mungkin, karena
 * DWC3 tidak punya switch VBUS sendiri.
 *
 * Semua alamat diverifikasi terhadap stock DTB; lihat komentar di
 * tissot_spmi.c untuk daftar sumbernya.
 */

typedef struct _TISSOT_SPMI {
    PVOID   Core;
    PVOID   Chnls;
    PVOID   Obsrvr;
    PVOID   Cnfg;

    ULONG   Apid;
    BOOLEAN ApidOk;

    /*
     * SID PMIC tujuan untuk Read8/Write8. APID dicari ulang per alamat,
     * karena APID itu per PERIPHERAL (chgr@1000, otg@1100, bat-if@1200
     * masing-masing punya channel sendiri).
     */
    ULONG   TargetSid;

    ULONG   LastStatus;
    ULONG   LastCmd;
    ULONG   WriteCount;
    ULONG   ErrorCount;

    /* hasil TissotSpmiProbeWritable - apakah window chnls bisa ditulis */
    ULONG   ProbeBefore0;
    ULONG   ProbeAfter0;
    ULONG   ProbeBefore1;
    ULONG   ProbeAfter1;
    ULONG   StatusA0;
    ULONG   StatusA1;
    ULONG   StatusB0;
} TISSOT_SPMI, *PTISSOT_SPMI;

NTSTATUS TissotSpmiInit(_Out_ PTISSOT_SPMI S);
VOID     TissotSpmiDeinit(_Inout_ PTISSOT_SPMI S);
NTSTATUS TissotSpmiApidFor(_In_ PTISSOT_SPMI S, _In_ ULONG Sid, _In_ ULONG Addr,
                           _Out_ PULONG Apid);
NTSTATUS TissotSpmiFindApid(_Inout_ PTISSOT_SPMI S, _In_ ULONG Sid, _In_ ULONG Addr);
NTSTATUS TissotSpmiRead8(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _Out_ PUCHAR Value);
NTSTATUS TissotSpmiRead8Lenient(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr,
                                _Out_ PUCHAR Value, _Out_ PULONG RawStatus);
NTSTATUS TissotSpmiApidForOwned(_In_ PTISSOT_SPMI S, _In_ ULONG Sid, _In_ ULONG Addr,
                                _Out_ PULONG Apid, _Out_ PULONG CandCount,
                                _Out_ PULONG CandOwners);
NTSTATUS TissotSpmiRead8Ee(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ ULONG EeTerm,
                           _Out_ PUCHAR Value, _Out_ PULONG RawStatus);
NTSTATUS TissotSpmiRead8Retry(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr,
                              _Out_ PUCHAR Value, _Out_ PULONG Status);
ULONG    TissotSpmiEnumApid(_In_ PTISSOT_SPMI S, _In_ ULONG Sid, _In_ ULONG Addr,
                            _Out_ PULONG ApidArr, _Out_ PULONG OwnArr, _In_ ULONG Max);
NTSTATUS TissotSpmiWrite8Op(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ UCHAR Value,
                            _In_ ULONG Opc, _Out_ PULONG StatusOut);
NTSTATUS TissotSpmiWrite8Clean(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ UCHAR Value,
                               _In_ ULONG Opc, _Out_ PULONG StaleStatus,
                               _Out_ PULONG FinalStatus);
NTSTATUS TissotSpmiWrite8Full(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ UCHAR Value,
                              _In_ ULONG Opc, _In_ ULONG EeTerm, _In_ ULONG Cfg,
                              _Out_ PULONG FinalStatus);
VOID     TissotSpmiProbeWritable(_Inout_ PTISSOT_SPMI S);
NTSTATUS TissotSpmiWrite8Raw(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ UCHAR Value,
                             _In_ ULONG Opc, _In_ BOOLEAN UseObsrvr, _In_ ULONG StrideMode,
                             _Out_ PULONG FinalStatus);
VOID     TissotSpmiOwnerTable(_In_ PTISSOT_SPMI S, _In_ ULONG Apid,
                              _Out_ PULONG Own0, _Out_ PULONG Own1, _Out_ PULONG Own2);
NTSTATUS TissotSpmiRead8Ex(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr,
                           _In_ BOOLEAN UseObsrvr, _Out_ PUCHAR Value);
NTSTATUS TissotSpmiWrite8(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ UCHAR Value);
NTSTATUS TissotSpmiMaskedWrite(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr,
                               _In_ UCHAR Mask, _In_ UCHAR Value,
                               _Out_opt_ PUCHAR OldOut);

/* ---------------------------------------------------------------- API internal */

/* ------------------------------------------------ diagnostik & boost VBUS OTG */

typedef struct _TISSOT_VBUS_REPORT {
    ULONG    Step;              /* 0 map gagal, 1 APID, 2 owner, 3 baca, .. 6 selesai */
    ULONG    Ppid;
    ULONG    Apid;
    BOOLEAN  ApidOk;
    ULONG    Owner;              /* bit[2:0] tabel ownership - EE pemilik channel */
    ULONG    Status;             /* status arbiter terakhir */

    UCHAR    CmdChgBefore;
    UCHAR    CmdChgAfter;
    UCHAR    Trim6Before;
    UCHAR    Trim6After;
    UCHAR    ChgrCfgBefore;
    UCHAR    ChgrCfgAfter;

    NTSTATUS LastError;
} TISSOT_VBUS_REPORT, *PTISSOT_VBUS_REPORT;

NTSTATUS TissotVbusReadState(_Inout_ PTISSOT_SPMI S, _Out_ PTISSOT_VBUS_REPORT R);
NTSTATUS TissotVbusEnable(_Inout_ PTISSOT_SPMI S, _Inout_ PTISSOT_VBUS_REPORT R);
VOID     TissotVbusMapApid(_Inout_ PTISSOT_SPMI S, _Out_ PULONG ApidChgr,
                           _Out_ PULONG ApidOtg, _Out_ PULONG ApidBatIf,
                           _Out_ PULONG ApidRevid);
NTSTATUS TissotVbusReadRevId(_Inout_ PTISSOT_SPMI S, _Out_ PUCHAR RevId);
VOID     TissotVbusDiagnoseFailure(_Inout_ PTISSOT_SPMI S,
                                   _Out_ PULONG OwnerAll, _Out_ PULONG Owner,
                                   _Out_ PULONG Mode, _Out_ PULONG CoreCfg,
                                   _Out_ PULONG CoreStatus);

NTSTATUS TissotHwInit(_In_ PTISSOT_DEVICE Dev);
NTSTATUS TissotHwReset(_In_ PTISSOT_DEVICE Dev);
BOOLEAN  TissotPinRead(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin);
BOOLEAN  TissotBusIdle(_In_ PTISSOT_DEVICE Dev);

/* Apakah ada slave yang menarik ACK di alamat 7-bit ini */
BOOLEAN  TissotI2cAck(_In_ PTISSOT_DEVICE Dev, _In_ UCHAR Addr7);

/* Kirim clock sampai bus lepas - obat slave yang menahan SDA */
VOID     TissotI2cBusRecover(_In_ PTISSOT_DEVICE Dev);

/* Ukur rise time sebuah pin dalam mikrodetik; 0 = tidak pernah naik */
ULONG    TissotI2cMeasureRise(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin);

/* Pindai 0x08..0x77. Hasilnya bitmap 128 bit di Out[4]. */
VOID     TissotI2cScan(_In_ PTISSOT_DEVICE Dev, _Out_writes_(4) PULONG Out);

/*
 * Cari kombinasi alamat (0x38 / 0x70) yang menghasilkan chip ID wajar.
 * 0x70 perlu diuji karena config FT5435 di stock ROM memakai angka itu
 * (kemungkinan alamat 8-bit, bukan hasil geser).
 */
NTSTATUS TissotI2cDetect(_In_ PTISSOT_DEVICE Dev,
                         _Out_ PUCHAR OutAddr7,
                         _Out_ PULONG OutMsbFirst,
                         _Out_ PUCHAR OutChipId);

NTSTATUS TissotI2cReadReg(_In_ PTISSOT_DEVICE Dev, _In_ UCHAR Reg, _Out_ UCHAR *Val);
NTSTATUS TissotI2cWriteReg(_In_ PTISSOT_DEVICE Dev, _In_ UCHAR Reg, _In_ UCHAR Val);
NTSTATUS TissotI2cReadBlock(_In_ PTISSOT_DEVICE Dev, _In_ UCHAR Reg,
                            _Out_writes_(Len) UCHAR *Buf, _In_ ULONG Len);

/*
 * Sama seperti TissotI2cReadBlock, tapi melaporkan apakah slave meng-ACK
 * penulisan ALAMAT REGISTER (bukan cuma alamat slave). Ini yang membedakan
 * "chip tidak ada" dari "chip ada tapi protokol register-nya beda".
 */
NTSTATUS TissotI2cReadBlockEx(_In_ PTISSOT_DEVICE Dev, _In_ UCHAR Reg,
                              _Out_writes_(Len) UCHAR *Buf, _In_ ULONG Len,
                              _Out_ PBOOLEAN RegAcked);
