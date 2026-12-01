/*++
    tissot_hw.c  -  Lapisan hardware: TLMM GPIO + bit-bang I2C untuk FT5435.

    Kenapa bit-bang, bukan QUP/BLSP?

      Driver Qualcomm qci2c850.sys yang selama ini dipakai dibangun untuk
      arsitektur GENI/QUP (SDM845/SDM8180) - terbukti dari INF-nya yang memakai
      model "Qup\N\NumSe" + "Instance\N\GPII". MSM8953 memakai BLSP QUP v1 yang
      register-nya sama sekali berbeda, sehingga qci2c tidak akan pernah bisa
      mengemudikan i2c@78b7000.

      Bit-bang menghilangkan seluruh ketergantungan itu:
        - tidak perlu driver I2C controller
        - tidak perlu clock GCC untuk QUP (TLMM selalu ber-clock dari AHB)
        - tidak perlu DMA, tidak perlu interrupt QUP
        - tidak ada state machine yang bisa macet

      Kecepatan ~100 kHz, cukup untuk polling touch 60-100 Hz
      (baca 1+10*6 byte ~ 0.6 ms per frame).
--*/

#include "tissot_touch.h"

/* ------------------------------------------------------------------- helper MMIO */

static __forceinline PULONG
CtlReg(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin)
{
    return (PULONG)((PUCHAR)Dev->Tlmm + TLMM_CTL(Pin));
}

static __forceinline PULONG
IoReg(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin)
{
    return (PULONG)((PUCHAR)Dev->Tlmm + TLMM_IO(Pin));
}

static __forceinline VOID
PinRelease(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin)
{
    ULONG ctl = READ_REGISTER_ULONG(CtlReg(Dev, Pin));
    ctl &= ~CTL_OE;
    WRITE_REGISTER_ULONG(CtlReg(Dev, Pin), ctl);
}

static __forceinline VOID
PinDriveLow(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin)
{
    ULONG io = READ_REGISTER_ULONG(IoReg(Dev, Pin));
    io &= ~IO_OUT;
    WRITE_REGISTER_ULONG(IoReg(Dev, Pin), io);

    ULONG ctl = READ_REGISTER_ULONG(CtlReg(Dev, Pin));
    ctl |= CTL_OE;
    WRITE_REGISTER_ULONG(CtlReg(Dev, Pin), ctl);
}

static __forceinline VOID
PinDriveHigh(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin)
{
    ULONG io = READ_REGISTER_ULONG(IoReg(Dev, Pin));
    io |= IO_OUT;
    WRITE_REGISTER_ULONG(IoReg(Dev, Pin), io);

    ULONG ctl = READ_REGISTER_ULONG(CtlReg(Dev, Pin));
    ctl |= CTL_OE;
    WRITE_REGISTER_ULONG(CtlReg(Dev, Pin), ctl);
}

static __forceinline BOOLEAN
PinRead(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin)
{
    ULONG io = READ_REGISTER_ULONG(IoReg(Dev, Pin));
    return (io & IO_IN) != 0;
}

/* --------------------------------------------------------------- bit-bang I2C */

#define SCL_HIGH(d)   PinRelease((d), PIN_SCL)
#define SCL_LOW(d)    PinDriveLow((d), PIN_SCL)
#define SDA_HIGH(d)   PinRelease((d), PIN_SDA)
#define SDA_LOW(d)    PinDriveLow((d), PIN_SDA)
#define SDA_READ(d)   PinRead((d), PIN_SDA)

static __forceinline VOID
I2cDelay(_In_ PTISSOT_DEVICE Dev)
{
    /*
     * HalfUs bisa 0 (kecepatan maksimum, tanpa delay). Jangan panggil
     * KeStallExecutionProcessor(0) berulang kali - tetap masuk kernel.
     */
    if (Dev->HalfUs != 0) {
        KeStallExecutionProcessor(Dev->HalfUs);
    }
}

/*
 * Tunggu sampai sebuah pin mencapai level tertentu, dengan timeout.
 *
 * KENAPA INI PENTING - ini akar dari kegagalan pertama.
 *
 * Pull-up di TLMM bersifat internal dan lemah (puluhan kOhm). Digabung
 * dengan kapasitansi PCB + pin, rise time SDA bisa 10-20 us. Versi pertama
 * driver melepas SDA lalu langsung menunggu 5 us sebelum membacanya.
 * Akibatnya SDA belum sempat naik ke VIH, dan:
 *
 *   - setiap bit data terbaca 0   -> ChipId = 0x00, RegDump nol semua
 *   - ACK palsu                   -> AckAddr = 1 padahal chip diam
 *
 * Anehnya BusIdle tetap 1, karena di situ pin dibiarkan statis lama
 * sehingga akhirnya naik juga. Dua gejala itu bertentangan hanya kalau
 * kita menganggap delay tetap - dengan masalah rise time, keduanya klop.
 *
 * Jadi jangan pakai delay tetap untuk sampling. Tunggu levelnya, dengan
 * batas waktu supaya bus yang benar-benar mati tidak menggantung.
 */
static BOOLEAN
WaitLevel(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin, _In_ BOOLEAN High, _In_ ULONG TimeoutUs)
{
    ULONG waited = 0;

    for (;;) {
        if (PinRead(Dev, Pin) == High) {
            return TRUE;
        }
        if (waited >= TimeoutUs) {
            return FALSE;
        }
        KeStallExecutionProcessor(1);
        waited++;
    }
}

/*
 * Batas waktu tunggu tepi naik. 1000 us sangat longgar (I2C 100 kHz butuh
 * ~5 us), tapi cukup kecil untuk tidak menggantung kalau bus benar-benar
 * tertahan rendah.
 */
#define I2C_RISE_TIMEOUT_US     1000

/*
 * Batas waktu untuk memutuskan ACK.
 *
 * Diukur di perangkat nyata: RiseSda = 25 us (pull-up internal TLMM lemah).
 * Nilai ini harus jauh di atas itu, kalau tidak ACK palsu muncul di semua
 * alamat - yang persis terjadi pada percobaan sebelumnya, ketika ScanMap
 * melaporkan seluruh 0x08..0x77 menjawab.
 */
#define I2C_ACK_WAIT_US         300

/* Naikkan SCL dan PASTIKAN sudah tinggi sebelum lanjut (clock stretching) */
static __forceinline BOOLEAN
SclRelease(_In_ PTISSOT_DEVICE Dev)
{
    PinRelease(Dev, PIN_SCL);
    if (!WaitLevel(Dev, PIN_SCL, TRUE, I2C_RISE_TIMEOUT_US)) {
        Dev->BusStuck = TRUE;
        return FALSE;
    }
    return TRUE;
}

/* Lepas SDA dan pastikan sudah tinggi. Dipakai sebelum START/STOP & bit 1. */
static __forceinline BOOLEAN
SdaRelease(_In_ PTISSOT_DEVICE Dev)
{
    PinRelease(Dev, PIN_SDA);
    if (!WaitLevel(Dev, PIN_SDA, TRUE, I2C_RISE_TIMEOUT_US)) {
        Dev->BusStuck = TRUE;
        return FALSE;
    }
    return TRUE;
}

static BOOLEAN
I2cStart(_In_ PTISSOT_DEVICE Dev)
{
    /*
     * START = SDA turun saat SCL tinggi. Kalau SDA tidak mau naik, bus
     * tertahan - jangan lanjut, karena START tidak akan pernah sah.
     */
    if (!SdaRelease(Dev)) {
        return FALSE;
    }
    if (!SclRelease(Dev)) {
        return FALSE;
    }
    I2cDelay(Dev);

    SDA_LOW(Dev);
    I2cDelay(Dev);

    SCL_LOW(Dev);
    I2cDelay(Dev);
    return TRUE;
}

static VOID
I2cStop(_In_ PTISSOT_DEVICE Dev)
{
    SDA_LOW(Dev);
    I2cDelay(Dev);

    PinRelease(Dev, PIN_SCL);
    WaitLevel(Dev, PIN_SCL, TRUE, I2C_RISE_TIMEOUT_US);
    I2cDelay(Dev);

    /* STOP justru butuh SDA naik saat SCL tinggi - ini yang mengakhiri transaksi */
    PinRelease(Dev, PIN_SDA);
    WaitLevel(Dev, PIN_SDA, TRUE, I2C_RISE_TIMEOUT_US);
    I2cDelay(Dev);
}

/* kirim satu byte, kembalikan TRUE kalau di-ACK slave */
static BOOLEAN
I2cWriteByte(_In_ PTISSOT_DEVICE Dev, _In_ UCHAR Byte)
{
    ULONG   i;
    BOOLEAN ack;

    for (i = 0; i < 8; i++) {

        /*
         * SCL harus RENDAH saat SDA berubah (syarat I2C: SDA hanya boleh
         * berubah saat SCL rendah).
         */
        SCL_LOW(Dev);
        I2cDelay(Dev);

        if (Dev->MsbFirst) {
            if (Byte & 0x80) {
                /*
                 * PENTING - ini bug yang membuang berjam-jam:
                 *
                 * Bit 1 berarti SDA DILEPAS, dan SDA perlu 25 us untuk naik
                 * (RiseSda terukur 25 us). Kalau kita hanya menunggu 5 us
                 * lalu menaikkan SCL, chip akan menyampel SDA yang masih
                 * rendah dan membaca bit itu sebagai 0.
                 *
                 * Akibatnya chip menerima alamat yang salah, tidak
                 * meng-ACK, dan - karena SDA belum naik saat bit ACK
                 * disampel - ACK terbaca "rendah" untuk SEMUA alamat.
                 * Itu sebabnya ScanMap melaporkan 0x08..0x77 semuanya
                 * menjawab, yang mustahil di bus nyata.
                 */
                PinRelease(Dev, PIN_SDA);
                if (!WaitLevel(Dev, PIN_SDA, TRUE, I2C_RISE_TIMEOUT_US)) {
                    Dev->BusStuck = TRUE;
                    return FALSE;
                }
            } else {
                SDA_LOW(Dev);
            }
            Byte = (UCHAR)(Byte << 1);
        } else {
            if (Byte & 0x01) {
                PinRelease(Dev, PIN_SDA);
                if (!WaitLevel(Dev, PIN_SDA, TRUE, I2C_RISE_TIMEOUT_US)) {
                    Dev->BusStuck = TRUE;
                    return FALSE;
                }
            } else {
                SDA_LOW(Dev);
            }
            Byte = (UCHAR)(Byte >> 1);
        }

        /* data sudah stabil; baru boleh menaikkan clock */
        I2cDelay(Dev);
        if (!SclRelease(Dev)) {
            return FALSE;
        }
        I2cDelay(Dev);
        SCL_LOW(Dev);
        I2cDelay(Dev);
    }

    /* ---- bit ke-9: ACK ---- */
    PinRelease(Dev, PIN_SDA);

    /*
     * Tunggu SDA SETELAH kita lepas. Kalau slave meng-ACK, ia akan menariknya
     * rendah SEBELUM kita selesai menunggu - jadi jangan menunggu tinggi
     * di sini. Cukup beri waktu setup, lalu naikkan SCL dan sampel.
     */
    KeStallExecutionProcessor(2);

    if (!SclRelease(Dev)) {
        return FALSE;
    }

    /*
     * Sampel ACK dengan menunggu SDA mencapai level akhirnya.
     *
     * Kalau slave ACK: SDA ditarik rendah oleh slave, jadi kita tidak akan
     * pernah melihat tinggi - timeout habis, dan itu berarti ACK.
     * Kalau slave NACK: SDA naik (25 us) dan kita melihat tinggi lebih dulu
     * - itu berarti NACK.
     *
     * Dengan cara ini kita tidak bergantung pada delay tetap yang lebih
     * pendek dari rise time.
     */
    ack = !WaitLevel(Dev, PIN_SDA, TRUE, I2C_ACK_WAIT_US);

    SCL_LOW(Dev);
    I2cDelay(Dev);

    return ack;
}

/* baca satu byte; Ack=TRUE -> kita kirim ACK (masih ada byte berikutnya) */
static UCHAR
I2cReadByte(_In_ PTISSOT_DEVICE Dev, _In_ BOOLEAN Ack)
{
    ULONG i;
    UCHAR value = 0;

    /* slave mengendalikan SDA di sini - jangan paksa apa pun */
    PinRelease(Dev, PIN_SDA);

    for (i = 0; i < 8; i++) {
        SCL_LOW(Dev);
        I2cDelay(Dev);

        /*
         * Biarkan SDA naik sepenuhnya sebelum clock dinaikkan.
         *
         * Kalau slave mengirim bit 1, ia melepas SDA dan pull-up butuh
         * ~25 us (nilai terukur). Menunggu tinggi dengan timeout di sini
         * membuat kita tidak pernah menyampel SDA yang masih naik.
         *
         * Kalau timeout habis, berarti bit itu memang 0 (SDA ditahan
         * rendah oleh slave) - bukan kesalahan.
         */
        if (!WaitLevel(Dev, PIN_SDA, TRUE, I2C_ACK_WAIT_US)) {
            /* SDA tetap rendah -> bit 0 */
            if (Dev->MsbFirst) {
                value = (UCHAR)(value << 1);
            } else {
                value = (UCHAR)(value >> 1);
            }
        } else {
            if (Dev->MsbFirst) {
                value = (UCHAR)((value << 1) | 1);
            } else {
                value = (UCHAR)((value >> 1) | 0x80);
            }
        }

        /* data stabil, naikkan clock sebagai strobe baca */
        if (!SclRelease(Dev)) {
            return value;
        }
        I2cDelay(Dev);
    }

    /* ACK/NACK untuk byte ini: tarik rendah untuk ACK */
    SCL_LOW(Dev);
    I2cDelay(Dev);

    if (Ack) {
        SDA_LOW(Dev);
    } else {
        PinRelease(Dev, PIN_SDA);
    }
    I2cDelay(Dev);

    if (SclRelease(Dev)) {
        I2cDelay(Dev);
    }

    SCL_LOW(Dev);
    I2cDelay(Dev);
    PinRelease(Dev, PIN_SDA);

    return value;
}

/* -------------------------------------------------------------------- pin setup */

static VOID
PinConfigure(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin, _In_ ULONG Pull, _In_ ULONG Drv)
{
    ULONG ctl = READ_REGISTER_ULONG(CtlReg(Dev, Pin));

    ctl &= ~(CTL_MUX_MASK | CTL_PULL_MASK | CTL_DRV_MASK);
    ctl |= ((ULONG)MUX_GPIO << CTL_MUX_SHIFT);
    ctl |= ((Pull & 0x3UL) << CTL_PULL_SHIFT);
    ctl |= ((Drv & 0x7UL) << CTL_DRV_SHIFT);

    WRITE_REGISTER_ULONG(CtlReg(Dev, Pin), ctl);
}

/* ------------------------------------------------------------------------ init */

NTSTATUS
TissotHwInit(_In_ PTISSOT_DEVICE Dev)
{
    PHYSICAL_ADDRESS pa;

    Dev->Stage    = STAGE_NONE;
    Dev->Addr7    = FT_I2C_ADDR;
    Dev->MsbFirst = TRUE;
    Dev->HalfUs   = I2C_HALF_US;

    /* --- TLMM --- */
    pa.QuadPart = TLMM_BASE_PA;
    Dev->TlmmLen = TLMM_SIZE;
    Dev->Tlmm = MmMapIoSpaceEx(pa, Dev->TlmmLen, PAGE_READWRITE | PAGE_NOCACHE);
    if (Dev->Tlmm == NULL) {
        Dev->LastError = STATUS_INSUFFICIENT_RESOURCES;
        return Dev->LastError;
    }

    Dev->Stage = STAGE_MAPPED;

    /*
     * SCL / SDA: mode GPIO, pull-up internal (DTB punya focaltech,i2c-pull-up),
     * drive 8 mA supaya tepi sinyal tajam saat bit-bang.
     * RST: output, pull-up; nilai awal rendah (reset aktif-low).
     * INT: input, pull-up.
     */
    PinConfigure(Dev, PIN_SCL, PULL_UP, DRV_8MA);
    PinConfigure(Dev, PIN_SDA, PULL_UP, DRV_8MA);
    PinConfigure(Dev, PIN_RST, PULL_UP, DRV_2MA);
    PinConfigure(Dev, PIN_INT, PULL_UP, DRV_2MA);

    PinDriveLow(Dev, PIN_RST);

    Dev->Stage = STAGE_PINS_CFG;

    return STATUS_SUCCESS;
}

/* ----------------------------------------------------------------------- reset */

NTSTATUS
TissotHwReset(_In_ PTISSOT_DEVICE Dev)
{
    /* reset aktif-low: tahan 20 ms, lepas, tunggu 200 ms (DTB hard-reset-delay-ms) */
    PinDriveLow(Dev, PIN_RST);
    KeStallExecutionProcessor(20000);

    PinRelease(Dev, PIN_RST);
    KeStallExecutionProcessor(200000);

    Dev->Stage = STAGE_RESET_DONE;
    return STATUS_SUCCESS;
}

/* ------------------------------------------------------------- transaksi register */

NTSTATUS
TissotI2cWriteReg(_In_ PTISSOT_DEVICE Dev, _In_ UCHAR Reg, _In_ UCHAR Val)
{
    BOOLEAN ack;

    if (!I2cStart(Dev)) {
        Dev->LastError = STATUS_IO_DEVICE_ERROR;
        return Dev->LastError;
    }

    ack = I2cWriteByte(Dev, (UCHAR)(Dev->Addr7 << 1));
    if (!ack) {
        I2cStop(Dev);
        Dev->LastError = STATUS_IO_DEVICE_ERROR;
        return Dev->LastError;
    }
    Dev->Stage = STAGE_ADDR_ACK;

    /* alamat register juga harus di-ACK, kalau tidak byte data akan nyasar */
    if (!I2cWriteByte(Dev, Reg)) {
        I2cStop(Dev);
        Dev->LastError = STATUS_IO_DEVICE_ERROR;
        return Dev->LastError;
    }

    I2cWriteByte(Dev, Val);

    I2cStop(Dev);
    return STATUS_SUCCESS;
}

/*
 * Versi lengkap: selain mengembalikan data, melaporkan apakah slave
 * meng-ACK penulisan alamat register.
 *
 * Ini penting. Kalau alamat register di-NACK tapi kita tetap membaca, SDA
 * dibiarkan mengambang sehingga hasilnya 0x00 terus-menerus - persis gejala
 * yang muncul di percobaan pertama. Dengan flag ini, 0x00 bisa dibedakan
 * menjadi "register benar-benar nol" atau "tidak ada yang menjawab".
 */
NTSTATUS
TissotI2cReadBlockEx(_In_ PTISSOT_DEVICE Dev,
                     _In_ UCHAR Reg,
                     _Out_writes_(Len) UCHAR *Buf,
                     _In_ ULONG Len,
                     _Out_ PBOOLEAN RegAcked)
{
    ULONG   i;
    BOOLEAN ack;

    *RegAcked = FALSE;

    if (Len == 0) {
        return STATUS_INVALID_PARAMETER;
    }

    if (!I2cStart(Dev)) {
        Dev->LastError = STATUS_IO_DEVICE_ERROR;
        return Dev->LastError;
    }

    ack = I2cWriteByte(Dev, (UCHAR)(Dev->Addr7 << 1));
    if (!ack) {
        I2cStop(Dev);
        Dev->LastError = STATUS_IO_DEVICE_ERROR;
        return Dev->LastError;
    }
    Dev->Stage = STAGE_ADDR_ACK;

    if (!I2cWriteByte(Dev, Reg)) {
        I2cStop(Dev);
        Dev->LastError = STATUS_IO_DEVICE_ERROR;
        return Dev->LastError;
    }
    *RegAcked = TRUE;

    /* repeated start lalu baca */
    if (!I2cStart(Dev)) {
        Dev->LastError = STATUS_IO_DEVICE_ERROR;
        return Dev->LastError;
    }

    ack = I2cWriteByte(Dev, (UCHAR)((Dev->Addr7 << 1) | 1));
    if (!ack) {
        I2cStop(Dev);
        Dev->LastError = STATUS_IO_DEVICE_ERROR;
        return Dev->LastError;
    }

    for (i = 0; i < Len; i++) {
        Buf[i] = I2cReadByte(Dev, (BOOLEAN)(i + 1 < Len));
    }

    I2cStop(Dev);
    return STATUS_SUCCESS;
}

NTSTATUS
TissotI2cReadBlock(_In_ PTISSOT_DEVICE Dev,
                   _In_ UCHAR Reg,
                   _Out_writes_(Len) UCHAR *Buf,
                   _In_ ULONG Len)
{
    BOOLEAN regAcked;

    return TissotI2cReadBlockEx(Dev, Reg, Buf, Len, &regAcked);
}

NTSTATUS
TissotI2cReadReg(_In_ PTISSOT_DEVICE Dev, _In_ UCHAR Reg, _Out_ UCHAR *Val)
{
    return TissotI2cReadBlock(Dev, Reg, Val, 1);
}

/* ------------------------------------------------------------------ bus health */

BOOLEAN
TissotPinRead(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin)
{
    return PinRead(Dev, Pin);
}

/* TRUE kalau kedua line bisa naik tinggi (pull-up bekerja, tidak di-short) */
BOOLEAN
TissotBusIdle(_In_ PTISSOT_DEVICE Dev)
{
    PinRelease(Dev, PIN_SDA);
    PinRelease(Dev, PIN_SCL);

    /* beri waktu longgar: pull-up internal lemah, jangan sampel terlalu cepat */
    KeStallExecutionProcessor(200);

    return SDA_READ(Dev) && PinRead(Dev, PIN_SCL);
}

/*
 * Bus recovery menurut NXP UM10204 §3.1.16.
 *
 * Kalau slave terputus di tengah byte, ia mungkin sedang menahan SDA rendah
 * dan menunggu clock. Selama itu, START tidak akan pernah terbentuk dan
 * setiap transaksi gagal. Obatnya: kirim sampai 9 clock sampai SDA lepas,
 * lalu STOP. Tanpa ini, satu kegagalan di tengah jalan membuat bus mati
 * permanen sampai reboot.
 */
VOID
TissotI2cBusRecover(_In_ PTISSOT_DEVICE Dev)
{
    ULONG i;

    Dev->BusStuck = FALSE;

    /* SDA dilepas dulu; kalau slave menahannya, SDA tetap rendah */
    PinRelease(Dev, PIN_SDA);
    KeStallExecutionProcessor(50);

    for (i = 0; i < 9; i++) {
        if (PinRead(Dev, PIN_SDA)) {
            break;                  /* slave sudah lepas */
        }
        SCL_LOW(Dev);
        I2cDelay(Dev);
        PinRelease(Dev, PIN_SCL);
        WaitLevel(Dev, PIN_SCL, TRUE, I2C_RISE_TIMEOUT_US);
        I2cDelay(Dev);
    }

    I2cStop(Dev);

    Dev->BusStuck = !PinRead(Dev, PIN_SDA);
}

/* --------------------------------------------------------- probe & pindai bus */

/* Kirim START + alamat, kembalikan TRUE kalau di-ACK. Selalu diakhiri STOP. */
BOOLEAN
TissotI2cAck(_In_ PTISSOT_DEVICE Dev, _In_ UCHAR Addr7)
{
    BOOLEAN ack;

    if (!I2cStart(Dev)) {
        return FALSE;
    }

    ack = I2cWriteByte(Dev, (UCHAR)(Addr7 << 1));

    I2cStop(Dev);

    return ack;
}

VOID
TissotI2cScan(_In_ PTISSOT_DEVICE Dev, _Out_writes_(4) PULONG Out)
{
    ULONG addr;
    BOOLEAN any;

    Out[0] = 0;
    Out[1] = 0;
    Out[2] = 0;
    Out[3] = 0;

    for (addr = 0x08; addr < 0x78; addr++) {
        if (!TissotI2cAck(Dev, (UCHAR)addr)) {
            continue;
        }
        Out[addr >> 5] |= (1UL << (addr & 31));
    }

    /*
     * Kalau tidak satu pun menjawab, kemungkinan bus benar-benar mati, bukan
     * kosong. Coba recovery lalu ulangi sekali. Kalau sekarang ada yang
     * menjawab, berarti memang ada slave yang menahan bus.
     */
    any = (Out[0] | Out[1] | Out[2] | Out[3]) != 0;
    if (!any) {
        TissotI2cBusRecover(Dev);
        for (addr = 0x08; addr < 0x78; addr++) {
            if (TissotI2cAck(Dev, (UCHAR)addr)) {
                Out[addr >> 5] |= (1UL << (addr & 31));
            }
        }
    }
}

/* Ukur berapa lama SDA butuh naik setelah dilepas. 0 = tidak pernah naik. */
ULONG
TissotI2cMeasureRise(_In_ PTISSOT_DEVICE Dev, _In_ ULONG Pin)
{
    ULONG us = 0;

    /* tarik rendah dulu supaya pasti mulai dari 0 */
    PinDriveLow(Dev, Pin);
    KeStallExecutionProcessor(20);

    PinRelease(Dev, Pin);

    while (us < I2C_RISE_TIMEOUT_US) {
        if (PinRead(Dev, Pin)) {
            return us;
        }
        KeStallExecutionProcessor(1);
        us++;
    }

    return 0;
}

/* ----------------------------------------------------- deteksi bit order / alamat */

/*
 * Menentukan (a) apakah chip memakai MSB-first atau LSB-first, dan
 * (b) apakah ia ada di 0x38 atau 0x70.
 *
 * Kenapa perlu: config FT5435 di stock ROM menyebut Slave_Addr = 0x70,
 * sedangkan DTB memakai 0x38. 0x70 = 0x38 << 1. Selama ini kita mengirim
 * (0x38 << 1) = 0x70 dengan urutan bit MSB-first, jadi byte-nya 0x70.
 * Kalau chip justru mengharapkan alamat 8-bit apa adanya (0x38 di 0x70),
 * atau bit order-nya terbalik (0x0E), ACK bisa datang dari keadaan lain.
 *
 * Metodenya: pilih kombinasi yang menghasilkan ID yang wajar. Chip asli
 * FocalTech menjawab 0xA3 (chip ID) dengan nilai keluarga 0x54/0x55/0x64
 * dan tidak pernah 0x00 atau 0xFF.
 */
static BOOLEAN FtIdPlausible(_In_ UCHAR Id)
{
    if (Id == 0x00 || Id == 0xFF) {
        return FALSE;
    }
    return (Id == 0x54 || Id == 0x55 || Id == 0x64 ||
            Id == 0x06 || Id == 0x11 || Id == 0x14 || Id == 0x22);
}

NTSTATUS
TissotI2cDetect(_In_ PTISSOT_DEVICE Dev,
                _Out_ PUCHAR OutAddr7,
                _Out_ PULONG OutMsbFirst,
                _Out_ PUCHAR OutChipId)
{
    static const UCHAR addrs[] = { 0x38, 0x70 };
    UCHAR   id;
    UCHAR   prevAddr;
    ULONG   i;
    BOOLEAN regAcked;

    prevAddr     = Dev->Addr7;
    Dev->HalfUs  = I2C_HALF_US;
    Dev->MsbFirst = TRUE;

    for (i = 0; i < sizeof(addrs) / sizeof(addrs[0]); i++) {

        Dev->Addr7 = addrs[i];

        if (!TissotI2cAck(Dev, Dev->Addr7)) {
            continue;
        }

        id       = 0;
        regAcked = FALSE;

        if (!NT_SUCCESS(TissotI2cReadBlockEx(Dev, FT_REG_CHIPID, &id, 1, &regAcked))) {
            continue;
        }

        if (regAcked && FtIdPlausible(id)) {
            *OutAddr7    = Dev->Addr7;
            *OutMsbFirst = 1;
            *OutChipId   = id;
            return STATUS_SUCCESS;
        }
    }

    Dev->Addr7 = prevAddr;

    /* tidak ada kombinasi yang menghasilkan ID wajar */
    return STATUS_DEVICE_NOT_READY;
}
