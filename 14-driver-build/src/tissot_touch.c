/*++
    tissot_touch.c  -  Driver touch FocalTech FT5435 untuk Xiaomi Mi A1 (tissot,
                       MSM8953) di Windows 11 ARM64.

    Tahap 1 (file ini): driver diagnostik.
      - map TLMM, konfigurasi pin, reset chip
      - bit-bang I2C, probe alamat 0x38, baca chip ID + register kunci
      - tulis SEMUA hasil ke registry supaya bisa dipanen lewat TWRP
        (tidak ada debugger/serial di device ini; registry adalah kanal output)

    Kalau tahap 1 terbukti (ChipId == 0x54), tahap 2 menambahkan pelaporan HID
    multitouch lewat VHF. Sengaja dipisah: kalau digabung dan ternyata bus I2C
    belum hidup, kita tidak bisa membedakan "I2C gagal" dari "HID salah".

    WDM, bukan KMDF: hanya butuh ntoskrnl.lib, tanpa stub WDFLDR dan tanpa
    section KMDF - lebih sedikit yang bisa salah saat di-link manual.
--*/

#include "tissot_touch.h"

/* ==================================================================== registry */

/*
 * Kanal output satu-satunya di device ini adalah registry.
 *
 * Setiap tulis SELALU diikuti ZwFlushKey. Tanpa flush, nilai yang kita tulis
 * masih di cache hive dan akan hilang kalau mesin hang/BSOD tepat setelahnya.
 * Justru nilai terakhir itulah yang paling kita butuhkan (menunjukkan langkah
 * mana yang membunuh mesin), jadi biaya flush per-nilai sepadan.
 */

typedef struct _DIAG_CTX {
    HANDLE  Key;
    BOOLEAN Open;
} DIAG_CTX, *PDIAG_CTX;

/*
 * Path key Diag TIDAK di-hardcode.
 *
 * Alasannya praktis: pada tahap 1 driver ini dimuat dengan menumpang pada
 * service kernel lain yang sudah auto-start (lihat catatan di
 * TissotStandaloneProbe). Kalau path-nya dipatok ke "Services\tissottouch",
 * ZwCreateKey akan gagal karena key induknya tidak ada, dan kita tidak
 * mendapat satu pun nilai diagnostik.
 *
 * Jadi path dibangun dari RegistryPath yang diberikan SCM - yaitu key service
 * yang benar-benar memuat kita - ditambah "\Diag". Hasilnya selalu bisa ditulis.
 */
static WCHAR g_DiagPath[192];

static BOOLEAN
BuildDiagPath(_In_opt_ PUNICODE_STRING ServicesPath)
{
    static const WCHAR suffix[] = L"\\Diag";
    ULONG i;
    ULONG len;

    g_DiagPath[0] = 0;

    if (ServicesPath == NULL || ServicesPath->Buffer == NULL || ServicesPath->Length == 0) {
        return FALSE;
    }

    len = ServicesPath->Length / sizeof(WCHAR);
    if (len + (sizeof(suffix) / sizeof(WCHAR)) >= (sizeof(g_DiagPath) / sizeof(WCHAR))) {
        return FALSE;
    }

    for (i = 0; i < len; i++) {
        g_DiagPath[i] = ServicesPath->Buffer[i];
    }
    for (i = 0; i < (sizeof(suffix) / sizeof(WCHAR)); i++) {
        g_DiagPath[len + i] = suffix[i];
    }

    return TRUE;
}

static VOID
DiagOpen(_Out_ PDIAG_CTX Ctx)
{
    UNICODE_STRING     name;
    OBJECT_ATTRIBUTES  oa;
    ULONG              disposition = 0;
    NTSTATUS           status;

    Ctx->Key  = NULL;
    Ctx->Open = FALSE;

    if (g_DiagPath[0] == 0) {
        return;
    }

    RtlInitUnicodeString(&name, g_DiagPath);
    InitializeObjectAttributes(&oa, &name,
                               OBJ_CASE_INSENSITIVE | OBJ_KERNEL_HANDLE,
                               NULL, NULL);

    status = ZwCreateKey(&Ctx->Key, KEY_ALL_ACCESS, &oa, 0, NULL,
                         REG_OPTION_NON_VOLATILE, &disposition);
    if (NT_SUCCESS(status) && Ctx->Key != NULL) {
        Ctx->Open = TRUE;
    } else {
        Ctx->Key = NULL;
    }
}

static VOID
DiagClose(_Inout_ PDIAG_CTX Ctx)
{
    if (Ctx->Open && Ctx->Key != NULL) {
        ZwFlushKey(Ctx->Key);
        ZwClose(Ctx->Key);
    }
    Ctx->Key  = NULL;
    Ctx->Open = FALSE;
}

static VOID
DiagDword(_In_ PDIAG_CTX Ctx, _In_ PCWSTR Name, _In_ ULONG Value)
{
    UNICODE_STRING valueName;

    if (!Ctx->Open) {
        return;
    }

    RtlInitUnicodeString(&valueName, Name);
    ZwSetValueKey(Ctx->Key, &valueName, 0, REG_DWORD, &Value, sizeof(Value));
    ZwFlushKey(Ctx->Key);
}

static VOID
DiagBytes(_In_ PDIAG_CTX Ctx, _In_ PCWSTR Name,
          _In_reads_(Len) const UCHAR *Data, _In_ ULONG Len)
{
    UNICODE_STRING valueName;

    if (!Ctx->Open) {
        return;
    }

    RtlInitUnicodeString(&valueName, Name);
    ZwSetValueKey(Ctx->Key, &valueName, 0, REG_BINARY, (PVOID)Data, Len);
    ZwFlushKey(Ctx->Key);
}

/* ---------------------------------------------------- baca/tulis DWORD di key lain */

static BOOLEAN
RegReadDword(_In_ PUNICODE_STRING Path, _In_ PCWSTR ValueName, _Out_ PULONG Value)
{
    UNICODE_STRING  value;
    OBJECT_ATTRIBUTES oa;
    HANDLE          key   = NULL;
    NTSTATUS        status;
    UCHAR           buf[sizeof(KEY_VALUE_PARTIAL_INFORMATION) + sizeof(ULONG)];
    ULONG           len   = 0;

    InitializeObjectAttributes(&oa, Path,
                               OBJ_CASE_INSENSITIVE | OBJ_KERNEL_HANDLE,
                               NULL, NULL);

    status = ZwOpenKey(&key, KEY_READ, &oa);
    if (!NT_SUCCESS(status)) {
        return FALSE;
    }

    RtlInitUnicodeString(&value, ValueName);
    status = ZwQueryValueKey(key, &value, KeyValuePartialInformation,
                             buf, sizeof(buf), &len);

    if (NT_SUCCESS(status)) {
        PKEY_VALUE_PARTIAL_INFORMATION info = (PKEY_VALUE_PARTIAL_INFORMATION)buf;
        if (info->Type == REG_DWORD && info->DataLength == sizeof(ULONG)) {
            *Value = *(PULONG)info->Data;
            ZwClose(key);
            return TRUE;
        }
    }

    ZwClose(key);
    return FALSE;
}

static BOOLEAN
RegWriteDword(_In_ PUNICODE_STRING Path, _In_ PCWSTR ValueName, _In_ ULONG Value)
{
    UNICODE_STRING  value;
    OBJECT_ATTRIBUTES oa;
    HANDLE          key = NULL;
    NTSTATUS        status;
    ULONG           disposition = 0;
    BOOLEAN         ok = FALSE;

    InitializeObjectAttributes(&oa, Path,
                               OBJ_CASE_INSENSITIVE | OBJ_KERNEL_HANDLE,
                               NULL, NULL);

    status = ZwCreateKey(&key, KEY_ALL_ACCESS, &oa, 0, NULL,
                         REG_OPTION_NON_VOLATILE, &disposition);
    if (NT_SUCCESS(status) && key != NULL) {
        RtlInitUnicodeString(&value, ValueName);
        status = ZwSetValueKey(key, &value, 0, REG_DWORD, &Value, sizeof(Value));
        if (NT_SUCCESS(status)) {
            ZwFlushKey(key);
            ok = TRUE;
        }
        ZwClose(key);
    }

    return ok;
}


/* ===================================================================== probe */

/*
 * Bentuk nama nilai bernomor: Prefix + N, mis. "Ping" + 3 -> "Ping3".
 * Dipakai untuk nilai yang berulang (ping, hasil scan bus).
 */
static PCWSTR
NumName(_Out_ WCHAR *Buf, _In_ PCWSTR Prefix, _In_ ULONG N)
{
    ULONG i = 0;
    WCHAR digits[4];
    ULONG nd = 0;

    while (Prefix[i] != 0 && i < 24) {
        Buf[i] = Prefix[i];
        i++;
    }

    if (N == 0) {
        digits[nd++] = L'0';
    }
    while (N > 0) {
        digits[nd++] = (WCHAR)(L'0' + (N % 10));
        N /= 10;
    }
    while (nd > 0) {
        Buf[i++] = digits[--nd];
    }
    Buf[i] = 0;

    return Buf;
}

static VOID
TissotProbe(_In_ PTISSOT_DEVICE Dev)
{
    DIAG_CTX  diag;
    NTSTATUS  status;
    UCHAR     chipId   = 0;
    UCHAR     devMode  = 0;
    UCHAR     tdStatus = 0;
    UCHAR     fwVer    = 0;
    UCHAR     fwId     = 0;
    UCHAR     dump[32];
    BOOLEAN   idle;

    RtlZeroMemory(dump, sizeof(dump));

    DiagOpen(&diag);

    /*
 * Cap waktu build. Tanpa ini kita tidak bisa membedakan "driver lama masih
 * yang jalan" dari "driver baru tapi hasilnya sama" - jebakan yang sudah
 * berkali-kali membuang waktu di proyek ini. Nilai ini ditulis PALING AWAL,
 * sebelum apa pun yang bisa gagal.
 */
    {
        static const char stamp[] = __DATE__ " " __TIME__;
        DiagBytes(&diag, L"BuildStamp", (const UCHAR *)stamp, sizeof(stamp) - 1);
    }

/*
 * Penanda versi skema. Naikkan angka ini setiap kali isi Diag berubah, supaya
 * pembaca bisa langsung tahu apakah data yang dilihat berasal dari driver
 * dengan field yang diharapkan.
 */
    DiagDword(&diag, L"DiagVersion", 4);

    DiagDword(&diag, L"DriverLoaded", 1);
    DiagDword(&diag, L"DriverEntryRan", 1);

    status = TissotHwInit(Dev);
    DiagDword(&diag, DIAG_STAGE, Dev->Stage);
    if (!NT_SUCCESS(status)) {
        DiagDword(&diag, DIAG_ERR, (ULONG)status);
        DiagDword(&diag, L"MapFailed", 1);
        DiagClose(&diag);
        return;
    }
    DiagDword(&diag, L"MapOk", 1);

    /* simpan ctl/io apa adanya - bukti pin benar-benar berubah */
    DiagDword(&diag, DIAG_CTL10, READ_REGISTER_ULONG((PULONG)((PUCHAR)Dev->Tlmm + TLMM_CTL(PIN_SCL))));
    DiagDword(&diag, DIAG_CTL11, READ_REGISTER_ULONG((PULONG)((PUCHAR)Dev->Tlmm + TLMM_CTL(PIN_SDA))));
    DiagDword(&diag, DIAG_CTL64, READ_REGISTER_ULONG((PULONG)((PUCHAR)Dev->Tlmm + TLMM_CTL(PIN_RST))));
    DiagDword(&diag, DIAG_CTL65, READ_REGISTER_ULONG((PULONG)((PUCHAR)Dev->Tlmm + TLMM_CTL(PIN_INT))));

    TissotHwReset(Dev);
    DiagDword(&diag, DIAG_STAGE, Dev->Stage);

    /* bus harus idle tinggi; kalau tidak, ada short atau pull-up mati */
    idle = TissotBusIdle(Dev);
    DiagDword(&diag, DIAG_SCL_STUCK, TissotPinRead(Dev, PIN_SCL) ? 0 : 1);
    DiagDword(&diag, DIAG_SDA_STUCK, TissotPinRead(Dev, PIN_SDA) ? 0 : 1);
    DiagDword(&diag, L"BusIdle", idle ? 1 : 0);

    /*
     * Level pin mentah. Berguna untuk memisahkan dua kegagalan yang
     * gejalanya sama:
     *   - SCL/SDA tinggi tapi tidak ada ACK -> wiring benar, chip mati/belum
     *     dapat daya, atau alamat salah
     *   - SCL atau SDA tertahan rendah        -> pin salah / di-short / OE nyangkut
     * INT (GPIO 65) tinggi hampir selalu berarti chip sudah dapat daya.
     */
    DiagDword(&diag, DIAG_IO10, READ_REGISTER_ULONG((PULONG)((PUCHAR)Dev->Tlmm + TLMM_IO(PIN_SCL))));
    DiagDword(&diag, DIAG_IO11, READ_REGISTER_ULONG((PULONG)((PUCHAR)Dev->Tlmm + TLMM_IO(PIN_SDA))));
    DiagDword(&diag, DIAG_IO65, READ_REGISTER_ULONG((PULONG)((PUCHAR)Dev->Tlmm + TLMM_IO(PIN_INT))));
    DiagDword(&diag, L"IntHigh", TissotPinRead(Dev, PIN_INT) ? 1 : 0);

    if (idle) {
        Dev->Stage = STAGE_BUS_IDLE;
    }
    DiagDword(&diag, DIAG_STAGE, Dev->Stage);

    /*
     * Ukur rise time SCL dan SDA. Ini angka yang menentukan apakah delay
     * tetap 5 us cukup atau tidak - pertanyaan yang sebelumnya harus
     * ditebak dan berujung pada "semua data 0".
     */
    DiagDword(&diag, L"RiseScl", TissotI2cMeasureRise(Dev, PIN_SCL));
    DiagDword(&diag, L"RiseSda", TissotI2cMeasureRise(Dev, PIN_SDA));

    /*
     * Coba pulihkan bus sebelum apa pun. Kalau ada slave yang tertinggal
     * menahan SDA, seluruh transaksi berikutnya akan gagal tanpa pesan.
     */
    TissotI2cBusRecover(Dev);
    DiagDword(&diag, L"BusStuck", Dev->BusStuck ? 1 : 0);
    DiagDword(&diag, L"IdleAfterRecover", TissotBusIdle(Dev) ? 1 : 0);

    /* ---------------------------------------------------------- pindai bus */
    {
        ULONG scan[4];
        ULONG a;
        ULONG count = 0;

        RtlZeroMemory(scan, sizeof(scan));
        TissotI2cScan(Dev, scan);

        for (a = 0; a < 128; a++) {
            if (scan[a >> 5] & (1UL << (a & 31))) {
                WCHAR nm[32];
                DiagDword(&diag, NumName(nm, L"Found", count), a);
                count++;
                if (count >= 8) {
                    break;
                }
            }
        }
        DiagDword(&diag, L"FoundCount", count);
        DiagBytes(&diag, L"ScanMap", (const UCHAR *)scan, sizeof(scan));
    }

    /* ------------------------------------------------ deteksi alamat chip */
    {
        UCHAR   detAddr = 0;
        ULONG   detMsb  = 0;
        UCHAR   detId   = 0;
        NTSTATUS det;

        det = TissotI2cDetect(Dev, &detAddr, &detMsb, &detId);
        DiagDword(&diag, L"DetectOk", NT_SUCCESS(det) ? 1 : 0);
        DiagDword(&diag, L"DetAddr", detAddr);
        DiagDword(&diag, L"DetMsb", detMsb);
        DiagDword(&diag, L"DetId", detId);
    }

    /* -------------------------------------------- kestabilan baca chip ID */
    {
        UCHAR samples[8];
        ULONG i;
        ULONG stable = 0;
        BOOLEAN regAcked;

        RtlZeroMemory(samples, sizeof(samples));

        for (i = 0; i < 8; i++) {
            UCHAR v = 0;
            if (NT_SUCCESS(TissotI2cReadBlockEx(Dev, FT_REG_CHIPID, &v, 1, &regAcked))) {
                samples[i] = v;
                if (v == samples[0]) {
                    stable++;
                }
            }
            KeStallExecutionProcessor(1000);
        }

        DiagBytes(&diag, L"IdSamples", samples, sizeof(samples));
        DiagDword(&diag, L"IdStable", stable);
    }

    /* probe alamat + baca chip id */
    {
        /*
         * AckAddr harus melaporkan ACK yang SEBENARNYA, bukan suksesnya
         * pembacaan. Versi sebelumnya memakai NT_SUCCESS(status), sehingga
         * alamat yang di-NACK tampil sebagai 0 - padahal Stage bisa saja
         * sudah 5 (ADDR_ACK). Dua nilai yang saling bertentangan di satu
         * dump itu membingungkan dan sempat membuat saya salah menilai.
         */
        BOOLEAN addrAcked = TissotI2cAck(Dev, Dev->Addr7);
        DiagDword(&diag, DIAG_ACK_ADDR, addrAcked ? 1 : 0);

        if (addrAcked) {
            Dev->Stage = STAGE_ADDR_ACK;
        }
    }

    status = TissotI2cReadReg(Dev, FT_REG_CHIPID, &chipId);
    DiagDword(&diag, DIAG_ERR, (ULONG)status);

    if (NT_SUCCESS(status)) {
        DiagDword(&diag, DIAG_CHIPID, chipId);

        if (chipId == 0x54) {
            Dev->Stage = STAGE_CHIPID_OK;
        }

        if (NT_SUCCESS(TissotI2cReadReg(Dev, FT_REG_DEVMODE, &devMode))) {
            DiagDword(&diag, DIAG_DEVMODE, devMode);
        }
        if (NT_SUCCESS(TissotI2cReadReg(Dev, FT_REG_TD_STATUS, &tdStatus))) {
            DiagDword(&diag, DIAG_TDSTATUS, tdStatus);
        }
        if (NT_SUCCESS(TissotI2cReadReg(Dev, FT_REG_FWVER, &fwVer))) {
            DiagDword(&diag, DIAG_FWVER, fwVer);
        }
        if (NT_SUCCESS(TissotI2cReadReg(Dev, FT_REG_FWID, &fwId))) {
            DiagDword(&diag, DIAG_FWID, fwId);
        }

        /* dump 32 byte pertama: sidik jari chip kalau ID tak terduga */
        if (NT_SUCCESS(TissotI2cReadBlock(Dev, 0x00, dump, sizeof(dump)))) {
            DiagBytes(&diag, DIAG_REGS, dump, sizeof(dump));
            Dev->Stage = STAGE_READY;
        }
    }

    DiagDword(&diag, DIAG_STAGE, Dev->Stage);
    /*
     * ---------------------------------------------------------------- VBUS OTG
     *
     * Diperiksa di sini karena beberapa alasan:
     *   - driver ini sudah terbukti jalan dan bisa menulis registry
     *   - state SPMI saat Windows berjalan itulah yang menentukan OTG,
     *     bukan state saat UEFI
     *   - tidak perlu memotret layar UEFI untuk tahu di mana putusnya
     *
     * Dua tahap disengaja: baca dulu, baru nyalakan. Kalau langsung menulis,
     * kita tidak akan pernah tahu apakah Windows/UEFI sudah menyalakannya.
     */
    {
        TISSOT_SPMI        spmi;
        TISSOT_VBUS_REPORT rep;

        if (NT_SUCCESS(TissotSpmiInit(&spmi))) {
            DiagDword(&diag, L"VbusMapped", 1);

            if (NT_SUCCESS(TissotVbusReadState(&spmi, &rep))) {
                ULONG aChgr, aOtg, aBat, aRev;

                TissotVbusMapApid(&spmi, &aChgr, &aOtg, &aBat, &aRev);
                DiagDword(&diag, L"ApidChgr",  aChgr);
                DiagDword(&diag, L"ApidOtg",   aOtg);
                DiagDword(&diag, L"ApidBatIf", aBat);
                DiagDword(&diag, L"ApidRevid", aRev);

                /*
                 * CATATAN: uji REVID lewat window chnls DIHAPUS.
                 *
                 * Percobaan sebelumnya menulis perintah READ ke window chnls.
                 * Menurut dokumentasi arbiter (dan komentar di TissotUsbDxe.c),
                 * perintah baca HARUS lewat obsrvr; chnls hanya untuk tulis.
                 * Membaca lewat chnls membuat status DONE tidak pernah muncul,
                 * dan busy-wait kita menahan driver - cukup untuk membuat boot
                 * tidak selesai.
                 *
                 * Window untuk tulis tetap dipilih sesuai owner channel,
                 * karena itu yang benar dan tidak menimbulkan risiko.
                 */
                DiagDword(&diag, L"RevObsrvrOnly", 1);

                /*
                 * v11 menunjukkan vbusstatus = 0x03 (DONE + FAILURE), jadi
                 * arbiter MENOLAK transaksi. Baca penyebabnya dari tabel
                 * ownership, mode channel, dan konfigurasi core arbiter.
                 */
                {
                    ULONG oAll = 0, oEe = 0, mode = 0, cfg = 0, cst = 0;

                    TissotVbusDiagnoseFailure(&spmi, &oAll, &oEe, &mode, &cfg, &cst);
                    DiagDword(&diag, L"OwnerRaw",  oAll);
                    DiagDword(&diag, L"OwnerEe",   oEe);
                    DiagDword(&diag, L"ChanMode",  mode);
                    DiagDword(&diag, L"CoreCfg",   cfg);
                    DiagDword(&diag, L"CoreStat",  cst);
                }

                /*
                 * Uji ulang dengan cara yang SAMA seperti TissotKeyDxe.c,
                 * yang terbukti bekerja di perangkat ini (tombol volume
                 * dibaca lewat SPMI di UEFI):
                 *
                 *   - hanya menunggu DONE, tidak memeriksa FAILURE
                 *   - tetap membaca RDATA0
                 *   - APID dipilih yang owner-nya EE0
                 *
                 * Kalau cara ini memberi REVID wajar, berarti pemeriksaan
                 * FAILURE kitalah yang membuang data yang sebenarnya ada.
                 */
                {
                    ULONG cand[4] = {0xFFFFFFFF, 0, 0, 0};
                    ULONG nCand = 0;
                    ULONG apidOwned = 0xFFFFFFFF;
                    NTSTATUS stOwn;

                    stOwn = TissotSpmiApidForOwned(&spmi, 2, 0x0100,
                                                  &apidOwned, &nCand, cand);
                    DiagDword(&diag, L"RevCandCount", nCand);
                    DiagDword(&diag, L"RevCand0", cand[0]);
                    DiagDword(&diag, L"RevOwnedApid", apidOwned);
                    DiagDword(&diag, L"RevOwnedSt", (ULONG)stOwn);
                }

                /*
                 * Uji suku EE pada offset window.
                 *
                 * Di kernel, offset = 0x8000*apid + 0x1000*ee, dengan `ee`
                 * adalah EE PEMILIK channel - bukan EE kita. REVID terbukti
                 * bukan milik EE0, jadi kemungkinan besar offset kitalah
                 * yang salah (bukan chip yang diam).
                 *
                 * REVID diuji lewat suku EE 0..3, ditambah tabel ownership.
                 * Nilai wajar = 0x40..0x5F untuk PMI8940.
                 */
                {
                    ULONG o0 = 0, o1 = 0, o2 = 0;
                    UCHAR ev[8];
                    ULONG es[8];
                    ULONG k;
                    UCHAR best = 0;
                    ULONG bestEe = 0xFF;

                    TissotSpmiOwnerTable(&spmi, 0x41, &o0, &o1, &o2);
                    DiagDword(&diag, L"Own41_0", o0);
                    DiagDword(&diag, L"Own41_1", o1);
                    DiagDword(&diag, L"Own41_2", o2);

                    /*
                     * Uji SEMUA suku EE 0..7, bukan hanya 0..3.
                     *
                     * own41_0 = 0x4 -> owner channel REVID adalah EE4,
                     * bukan EE0. Percobaan sebelumnya hanya mencoba 0..3,
                     * jadi belum pernah menyentuh window yang benar.
                     */
                    for (k = 0; k < 8; k++) {
                        ev[k] = 0;
                        es[k] = 0;
                        TissotSpmiRead8Ee(&spmi, 0x0100, k, &ev[k], &es[k]);
                        if (ev[k] >= 0x20 && ev[k] <= 0x7F && bestEe == 0xFF) {
                            best = ev[k];
                            bestEe = k;
                        }
                    }

                    DiagDword(&diag, L"RevBestEe",  bestEe);
                    DiagDword(&diag, L"RevBestVal", best);

                    /*
                     * KONTROL: PON.
                     *
                     * TissotKeyDxe.c membaca PON (tombol power/volume) lewat
                     * SPMI di UEFI dan itu BERHASIL di perangkat ini. PON ada
                     * di sid 0, peripheral 0x08, register RT_STS = 0x10.
                     *
                     * Jadi kalau driver ini bisa membaca PON dengan benar,
                     * transport-nya sehat dan masalahnya khusus pada PMI8940.
                     * Kalau PON juga nol, transport SPMI-nya yang salah -
                     * dan itu yang harus diperbaiki lebih dulu.
                     *
                     * PON_RT_STS tidak boleh 0x00 dan tidak 0xFF; biasanya
                     * mencerminkan status tombol.
                     */
                    {
                        UCHAR pv = 0;
                        ULONG ps = 0;
                        ULONG ponApid = 0xFFFFFFFF;
                        NTSTATUS pst;

                        /*
                         * BUG yang diperbaiki di sini: alamat PON adalah
                         * 0x0800 (peripheral 0x08 + offset 0), BUKAN 0x08.
                         *
                         * PPID = (sid << 8) | (addr >> 8). Dengan addr 0x08
                         * hasilnya 0x000 - tidak pernah cocok, karena itu
                         * percobaan sebelumnya mendapat STATUS_NOT_FOUND.
                         * Dengan 0x0800 hasilnya 0x008, dan itulah nilai yang
                         * dipakai TissotKeyDxe.c (PON_PERIPH = 0x008) yang
                         * terbukti berhasil membaca tombol volume.
                         */
                        pst = TissotSpmiApidFor(&spmi, 0, 0x0800, &ponApid);
                        DiagDword(&diag, L"PonApid", ponApid);
                        DiagDword(&diag, L"PonApidSt", (ULONG)pst);

                        if (NT_SUCCESS(pst)) {
                            ULONG savedSid = spmi.TargetSid;
                            spmi.TargetSid = 0;      /* PON di PM8953 = sid 0 */

                            UCHAR tv = 0, sv = 0;
                            ULONG ts = 0, ss = 0;

                            TissotSpmiRead8Ee(&spmi, 0x0800 + 0x10, 0, &pv, &ps);
                            DiagDword(&diag, L"PonRtSts", pv);
                            DiagDword(&diag, L"PonSts",  ps);

                            /*
                             * PERPH_TYPE dan PERPH_SUBTYPE adalah register
                             * KONSTANTA: nilainya tidak bergantung state, dan
                             * tidak pernah 0x00 untuk peripheral yang ada.
                             *
                             * Ini kanari yang tidak bisa menipu. PON_RT_STS
                             * yang 0x00 masih bisa berarti "tidak ada tombol
                             * ditekan", tapi PERPH_TYPE = 0x00 berarti jalur
                             * bacanya memang tidak bekerja.
                             */
                            TissotSpmiRead8Ee(&spmi, 0x0800 + 0x00, 0, &tv, &ts);
                            TissotSpmiRead8Ee(&spmi, 0x0800 + 0x01, 0, &sv, &ss);
                            DiagDword(&diag, L"PonPerphType", tv);
                            DiagDword(&diag, L"PonTypeSt",    ts);
                            DiagDword(&diag, L"PonSubtype",   sv);
                            DiagDword(&diag, L"PonSubSt",     ss);

                            /*
                             * Uji hipotesis "first read after idle = 0".
                             *
                             * PERPH_TYPE dibaca lagi DENGAN retry. Kalau
                             * hipotesis benar, hasilnya 0x01 (nilai PON yang
                             * benar), bukan 0x00 seperti pembacaan pertama.
                             */
                            {
                                UCHAR tv2 = 0, sv2 = 0;
                                ULONG ts2 = 0, ss2 = 0;

                                TissotSpmiRead8Retry(&spmi, 0x0800 + 0x00, &tv2, &ts2);
                                TissotSpmiRead8Retry(&spmi, 0x0800 + 0x01, &sv2, &ss2);
                                DiagDword(&diag, L"PonTypeRetry", tv2);
                                DiagDword(&diag, L"PonTypeRetrySt", ts2);
                                DiagDword(&diag, L"PonSubRetry",  sv2);

                                /*
                                 * REVID PMI8940 (sid 2) dengan retry. Ini
                                 * uji yang paling penting: kalau nilainya
                                 * sekarang wajar (0x40..0x5F), berarti
                                 * seluruh kegagalan PMI8940 hari ini hanya
                                 * soal transaksi pertama, bukan penolakan.
                                 */
                                {
                                    ULONG savedSid2 = spmi.TargetSid;
                                    ULONG sidIdx;

                                    /*
                                     * REVID blok 0x0100, isinya:
                                     *   0x00 REVISION1
                                     *   0x01 REVISION2
                                     *   0x02 REVISION3
                                     *   0x03 REVISION4  <-- revisi sebenarnya
                                     *   0x04 MANUFACTURER_ID
                                     *
                                     * Percobaan sebelumnya membaca offset 0x00
                                     * dan mendapat 0x00 - itu wajar, karena
                                     * REVISION1 boleh nol. Revisi chip ada di
                                     * offset 0x03. Jadi "REVID nol" bukan bukti
                                     * transport rusak; saya membaca register
                                     * yang salah.
                                     *
                                     * Di-scan seluruh blok untuk kedua SID supaya
                                     * polanya terlihat, bukan menebak satu offset.
                                     */
                                    for (sidIdx = 0; sidIdx < 2; sidIdx++) {
                                        ULONG sid = (sidIdx == 0) ? 2 : 0;
                                        UCHAR rv = 0;
                                        ULONG rs = 0;
                                        ULONG k;

                                        spmi.TargetSid = sid;

                                        for (k = 0; k < 5; k++) {
                                            rv = 0; rs = 0;
                                            TissotSpmiRead8Ee(&spmi, 0x0100 + k, 0, &rv, &rs);

                                            if (sidIdx == 0) {
                                                static const WCHAR *rn[5] = {
                                                    L"Rev2_0", L"Rev2_1", L"Rev2_2",
                                                    L"Rev2_3", L"Rev2_4"
                                                };
                                                DiagDword(&diag, rn[k], rv);
                                                if (k == 3) {
                                                    DiagDword(&diag, L"Rev2St", rs);
                                                }
                                            } else {
                                                static const WCHAR *rn0[5] = {
                                                    L"Rev0_0", L"Rev0_1", L"Rev0_2",
                                                    L"Rev0_3", L"Rev0_4"
                                                };
                                                DiagDword(&diag, rn0[k], rv);
                                                if (k == 3) {
                                                    DiagDword(&diag, L"Rev0St", rs);
                                                }
                                            }
                                        }
                                    }

                                    spmi.TargetSid = savedSid2;
                                }
                            }

                            spmi.TargetSid = savedSid;
                        }
                    }

                    /* catat semuanya, supaya bisa dilihat polanya */
                    {
                        static const WCHAR *names[8] = {
                            L"Ee0", L"Ee1", L"Ee2", L"Ee3",
                            L"Ee4", L"Ee5", L"Ee6", L"Ee7"
                        };
                        for (k = 0; k < 8; k++) {
                            DiagDword(&diag, names[k], ev[k]);
                        }
                    }
                }

                /*
                 * Enumerasi SEMUA APID untuk bat-if, otg, chgr.
                 *
                 * Transport SPMI terbukti sehat (REVID Manufacturing ID
                 * 0x51 terbaca di kedua SID). Tapi bat-if selalu FAILURE
                 * sementara REVID/PON bersih. Kalau ada lebih dari satu
                 * channel untuk PPID yang sama, kita mungkin menulis ke
                 * channel yang bukan jalur perintah.
                 */
                {
                    ULONG a[8], o[8], n, k;
                    static const WCHAR *nm[8] = {
                        L"Bat_0", L"Bat_1", L"Bat_2", L"Bat_3",
                        L"Bat_4", L"Bat_5", L"Bat_6", L"Bat_7"
                    };
                    static const WCHAR *om[8] = {
                        L"BatO_0", L"BatO_1", L"BatO_2", L"BatO_3",
                        L"BatO_4", L"BatO_5", L"BatO_6", L"BatO_7"
                    };

                    n = TissotSpmiEnumApid(&spmi, 2, 0x1200, a, o, 8);
                    DiagDword(&diag, L"BatCandN", n);
                    for (k = 0; k < n && k < 8; k++) {
                        DiagDword(&diag, nm[k], a[k]);
                        DiagDword(&diag, om[k], o[k]);
                    }

                    n = TissotSpmiEnumApid(&spmi, 2, 0x1100, a, o, 8);
                    DiagDword(&diag, L"OtgCandN", n);
                    for (k = 0; k < n && k < 3; k++) {
                        DiagDword(&diag, k == 0 ? L"Otg_0" :
                                             (k == 1 ? L"Otg_1" : L"Otg_2"), a[k]);
                        DiagDword(&diag, k == 0 ? L"OtgO_0" :
                                             (k == 1 ? L"OtgO_1" : L"OtgO_2"), o[k]);
                    }
                }

                /*
                 * UJI TULIS: opcode 16 (WRITE) vs 14 (EXT_WRITE_LONG).
                 *
                 * Dokumen register arbiter menyebut:
                 *   14 = PMIC_ARB_OP_EXT_WRITE_LONG_BUFF
                 *   15 = PMIC_ARB_OP_READ
                 *   16 = PMIC_ARB_OP_WRITE          <-- tulis satu byte
                 *
                 * Driver ini memakai 14 sebagai "write", dan setiap tulis ke
                 * PMI8940 memberi FAILURE - sementara baca (15) selalu
                 * bersih. Itu pola yang cocok dengan opcode yang salah.
                 *
                 * Diuji ke register yang bisa dibaca balik (CHGR_CFG),
                 * dengan kedua opcode, lalu dibaca ulang.
                 */
                {
                    ULONG stW = 0;
                    UCHAR before = 0, after = 0, tmpRead = 0;
                    ULONG stR = 0;
                    NTSTATUS ws;

                    /* baca keadaan awal CHGR_CFG (0x1000 + 0x12) */
                    TissotSpmiRead8Ee(&spmi, 0x1012, 0, &before, &stR);
                    DiagDword(&diag, L"CfgBefore", before);

                    /* tulis dengan opcode 16 (WRITE) - set bit CHG_EN */
                    ws = TissotSpmiWrite8Op(&spmi, 0x1012,
                                            (UCHAR)(before | 0x80), 16, &stW);
                    DiagDword(&diag, L"W16Status", stW);
                    DiagDword(&diag, L"W16Nt", (ULONG)ws);

                    /* baca balik */
                    TissotSpmiRead8Ee(&spmi, 0x1012, 0, &after, &stR);
                    DiagDword(&diag, L"CfgAfter16", after);

                    /*
                     * UJI SECURE ACCESS.
                     *
                     * Tulis mengembalikan DONE tanpa error, tapi tidak satu
                     * pun register berubah - termasuk blok 0x1010..0x1015
                     * yang nilainya tetap sama semua.
                     *
                     * Itu gejala khas register TERKUNCI. Peripheral QPNP
                     * punya SEC_ACCESS di offset 0xD0; menulis 0xA5 ke sana
                     * membuka kunci penulisan untuk peripheral itu.
                     *
                     * Diuji pada chgr (0x10D0) dan otg (0x11D0).
                     */
                    {
                        UCHAR saBefore = 0, saAfter = 0;
                        UCHAR cfgB = 0, cfgA = 0;
                        UCHAR trB = 0, trA = 0;
                        ULONG stX = 0;
                        UCHAR t = 0;

                        ULONG stale1 = 0, fin1 = 0;
                        ULONG eeK = 0, finK = 0;
                        UCHAR rb = 0;

                        /*
                         * UJI 3: BASE dan STRIDE untuk tulis.
                         *
                         * Baca memakai obsrvr + 0x8000*apid dan berhasil.
                         * Tulis memakai chnls + 0x8000*apid dan gagal total.
                         * Asimetri ini belum pernah diuji dari sisi tulis.
                         *
                         * Empat kombinasi, tiap kali tulis lalu baca balik:
                         *   (chnls, 0x8000) (obsrvr, 0x8000)
                         *   (chnls, 0x1000) (obsrvr, 0x1000)
                         */
                        /*
                         * Owner tiap peripheral. chgr BELUM pernah dibaca
                         * owner-nya - hanya bat-if dan otg. Kalau chgr milik
                         * EE lain, tulis ke CHGR_CFG pasti gagal sementara
                         * BACA tetap berhasil lewat obsrvr (window pengamat).
                         * Itu persis asimetri yang kita lihat.
                         */
                        /*
                         * UJI DASAR: apakah tulis MMIO ke window chnls
                         * mendarat sama sekali. Sebelum menyalahkan
                         * protokol, pastikan tulisnya bekerja.
                         */
                        TissotSpmiProbeWritable(&spmi);
                        DiagDword(&diag, L"PbBefore0", spmi.ProbeBefore0);
                        DiagDword(&diag, L"PbAfter0",  spmi.ProbeAfter0);
                        DiagDword(&diag, L"PbBefore1", spmi.ProbeBefore1);
                        DiagDword(&diag, L"PbAfter1",  spmi.ProbeAfter1);
                        DiagDword(&diag, L"StA0", spmi.StatusA0);
                        DiagDword(&diag, L"StA1", spmi.StatusA1);
                        DiagDword(&diag, L"StB0", spmi.StatusB0);

                        {
                            ULONG oA = 0, oB = 0, oC = 0;

                            TissotSpmiOwnerTable(&spmi, 0x21, &oA, &oB, &oC);
                            DiagDword(&diag, L"OwnChgr", oA & 0x7);
                            DiagDword(&diag, L"OwnChgrRaw", oA);

                            TissotSpmiOwnerTable(&spmi, 0x26, &oA, &oB, &oC);
                            DiagDword(&diag, L"OwnOtg", oA & 0x7);

                            TissotSpmiOwnerTable(&spmi, 0x12, &oA, &oB, &oC);
                            DiagDword(&diag, L"OwnBat", oA & 0x7);
                        }

                        {
                            UCHAR t1 = 0;
                            ULONG fs = 0;

                            /* chnls + 0x8000, nilai 0xA1 */
                            TissotSpmiWrite8Raw(&spmi, 0x1012, 0xA1, 16, FALSE, 0, &fs);
                            KeStallExecutionProcessor(500);
                            t1 = 0;
                            TissotSpmiRead8Ee(&spmi, 0x1012, 0, &t1, &stX);
                            DiagDword(&diag, L"RwC0", t1);
                            DiagDword(&diag, L"RwC0S", fs);

                            /* obsrvr + 0x8000, nilai 0xA2 */
                            TissotSpmiWrite8Raw(&spmi, 0x1012, 0xA2, 16, TRUE, 0, &fs);
                            KeStallExecutionProcessor(500);
                            t1 = 0;
                            TissotSpmiRead8Ee(&spmi, 0x1012, 0, &t1, &stX);
                            DiagDword(&diag, L"RwO0", t1);
                            DiagDword(&diag, L"RwO0S", fs);

                            /* chnls + 0x1000, nilai 0xA3 */
                            TissotSpmiWrite8Raw(&spmi, 0x1012, 0xA3, 16, FALSE, 1, &fs);
                            KeStallExecutionProcessor(500);
                            t1 = 0;
                            TissotSpmiRead8Ee(&spmi, 0x1012, 0, &t1, &stX);
                            DiagDword(&diag, L"RwC1", t1);
                            DiagDword(&diag, L"RwC1S", fs);

                            /* obsrvr + 0x1000, nilai 0xA4 */
                            TissotSpmiWrite8Raw(&spmi, 0x1012, 0xA4, 16, TRUE, 1, &fs);
                            KeStallExecutionProcessor(500);
                            t1 = 0;
                            TissotSpmiRead8Ee(&spmi, 0x1012, 0, &t1, &stX);
                            DiagDword(&diag, L"RwO1", t1);
                            DiagDword(&diag, L"RwO1S", fs);
                        }

                        /*
                         * UJI 1: SUKU EE pada offset window tulis.
                         *
                         * Baca terbukti bekerja dengan ee=0, tapi baca dan
                         * tulis memakai base berbeda (obsrvr vs chnls).
                         * Tidak ada jaminan suku EE-nya sama.
                         *
                         * Tulis nilai penanda 0x80|ee ke CHGR_CFG (0x1012)
                         * lewat ee 0..7, lalu baca balik setelah masing-masing.
                         * ee yang benar akan membuat nilai berubah.
                         */
                        for (eeK = 0; eeK < 8; eeK++) {
                            UCHAR a3 = 0;

                            TissotSpmiWrite8Full(&spmi, 0x1012,
                                                 (UCHAR)(0x80 | eeK), 16,
                                                 eeK, 0xFFFFFFFF, &finK);
                            KeStallExecutionProcessor(500);

                            TissotSpmiRead8Ee(&spmi, 0x1012, 0, &a3, &stX);

                            if (eeK == 0) DiagDword(&diag, L"EeW0", a3);
                            if (eeK == 1) DiagDword(&diag, L"EeW1", a3);
                            if (eeK == 2) DiagDword(&diag, L"EeW2", a3);
                            if (eeK == 3) DiagDword(&diag, L"EeW3", a3);
                            if (eeK == 4) DiagDword(&diag, L"EeW4", a3);
                            if (eeK == 5) DiagDword(&diag, L"EeW5", a3);
                            if (eeK == 6) DiagDword(&diag, L"EeW6", a3);
                            if (eeK == 7) DiagDword(&diag, L"EeW7", a3);
                        }

                        /*
                         * UJI 2: register CONFIG (offset 0x04 di window).
                         *
                         * Belum pernah disentuh. Kalau CONFIG menyimpan
                         * jumlah byte transaksi, membiarkannya 0 membuat
                         * perintah diterima tapi tanpa data - persis gejala
                         * "DONE tapi tidak ada efek".
                         *
                         * Dicoba Cfg = 1 lalu 0x100.
                         */
                        TissotSpmiWrite8Full(&spmi, 0x1012, 0x80, 16, 0, 1, &finK);
                        KeStallExecutionProcessor(500);
                        TissotSpmiRead8Ee(&spmi, 0x1012, 0, &rb, &stX);
                        DiagDword(&diag, L"Cfg1Val", rb);
                        DiagDword(&diag, L"Cfg1St", finK);

                        rb = 0;
                        TissotSpmiWrite8Full(&spmi, 0x1012, 0x80, 16, 0, 0x100, &finK);
                        KeStallExecutionProcessor(500);
                        TissotSpmiRead8Ee(&spmi, 0x1012, 0, &rb, &stX);
                        DiagDword(&diag, L"Cfg100Val", rb);
                        DiagDword(&diag, L"Cfg100St", finK);

                        /*
                         * UJI STATUS BASI.
                         *
                         * Semua tulis sebelumnya mengaku DONE seketika tapi
                         * tidak mengubah apa pun. Kalau DONE itu sisa dari
                         * transaksi lama (register status sticky), polling
                         * kita berhenti terlalu cepat.
                         *
                         * Di sini status dibersihkan (W1C) sebelum perintah
                         * dikirim, dan status awal dicatat.
                         */
                        TissotSpmiWrite8Clean(&spmi, 0x10D0, 0xA5, 16, &stale1, &fin1);
                        DiagDword(&diag, L"StaleSt", stale1);
                        DiagDword(&diag, L"CleanFinSt", fin1);

                        TissotSpmiRead8Ee(&spmi, 0x10D0, 0, &saAfter, &stX);
                        DiagDword(&diag, L"SecAccClean", saAfter);

                        /* --- chgr --- */
                        TissotSpmiRead8Ee(&spmi, 0x10D0, 0, &saBefore, &stX);
                        DiagDword(&diag, L"SecAccB", saBefore);
                        DiagDword(&diag, L"SecAccSt", stX);

                        /* unlock chgr */
                        TissotSpmiWrite8Op(&spmi, 0x10D0, 0xA5, 16, &stX);
                        DiagDword(&diag, L"UnlockSt", stX);

                        TissotSpmiRead8Ee(&spmi, 0x10D0, 0, &saAfter, &stX);
                        DiagDword(&diag, L"SecAccA", saAfter);

                        /* baca CHGR_CFG sebelum */
                        TissotSpmiRead8Ee(&spmi, 0x1012, 0, &cfgB, &stX);
                        DiagDword(&diag, L"CfgB2", cfgB);

                        /* tulis setelah unlock */
                        TissotSpmiWrite8Op(&spmi, 0x1012, (UCHAR)(cfgB | 0x80), 16, &stX);
                        DiagDword(&diag, L"CfgWSt", stX);

                        TissotSpmiRead8Ee(&spmi, 0x1012, 0, &cfgA, &stX);
                        DiagDword(&diag, L"CfgA2", cfgA);

                        /* --- otg: unlock lalu tulis TRIM6 --- */
                        TissotSpmiWrite8Op(&spmi, 0x11D0, 0xA5, 16, &stX);
                        DiagDword(&diag, L"OtgUnlSt", stX);

                        TissotSpmiRead8Ee(&spmi, 0x11F6, 0, &trB, &stX);
                        DiagDword(&diag, L"TrimB2", trB);

                        TissotSpmiWrite8Op(&spmi, 0x11F6, (UCHAR)(trB | 0x04), 16, &stX);
                        DiagDword(&diag, L"TrimWSt", stX);

                        TissotSpmiRead8Ee(&spmi, 0x11F6, 0, &trA, &stX);
                        DiagDword(&diag, L"TrimA2", trA);

                        /* --- CMD_CHG setelah unlock bat-if --- */
                        TissotSpmiWrite8Op(&spmi, 0x12D0, 0xA5, 16, &stX);
                        TissotSpmiWrite8Op(&spmi, 0x1242, 0x01, 16, &stX);
                        DiagDword(&diag, L"ChgWSt2", stX);
                        t = 0;
                        TissotSpmiRead8Ee(&spmi, 0x1242, 0, &t, &stX);
                        DiagDword(&diag, L"ChgA2", t);

                        /* --- REVID sebagai kontrol bahwa baca masih sehat --- */
                        t = 0;
                        TissotSpmiRead8Ee(&spmi, 0x0104, 0, &t, &stX);
                        DiagDword(&diag, L"MfgCtl", t);
                    }
                }

                DiagDword(&diag, L"VbusPpid",    rep.Ppid);
                DiagDword(&diag, L"VbusApid",    rep.Apid);
                DiagDword(&diag, L"VbusApidOk",  rep.ApidOk ? 1 : 0);
                DiagDword(&diag, L"VbusOwner",   rep.Owner);
                DiagDword(&diag, L"VbusStatus",  rep.Status);
                DiagDword(&diag, L"CmdChgBefore",  rep.CmdChgBefore);
                DiagDword(&diag, L"Trim6Before",   rep.Trim6Before);
                DiagDword(&diag, L"ChgrCfgBefore", rep.ChgrCfgBefore);

                /*
                 * Nyalakan hanya kalau memang belum nyala. Kalau OTG_EN sudah
                 * 1, artinya ada yang menyalakan sebelumnya - dan kalau VBUS
                 * tetap mati, masalahnya bukan di sini.
                 */
                if ((rep.CmdChgBefore & 0x01) == 0) {
                    NTSTATUS st = TissotVbusEnable(&spmi, &rep);
                    DiagDword(&diag, L"VbusEnableStatus", (ULONG)st);
                } else {
                    DiagDword(&diag, L"VbusEnableStatus", 0xFFFFFFFF);
                }

                DiagDword(&diag, L"VbusStep",      rep.Step);
                DiagDword(&diag, L"CmdChgAfter",   rep.CmdChgAfter);
                DiagDword(&diag, L"Trim6After",    rep.Trim6After);
                DiagDword(&diag, L"ChgrCfgAfter",  rep.ChgrCfgAfter);
            } else {
                DiagDword(&diag, L"VbusPpid",   rep.Ppid);
                DiagDword(&diag, L"VbusApidOk", 0);
                DiagDword(&diag, L"VbusStep",   rep.Step);
            }

            DiagDword(&diag, L"VbusErrCount", spmi.ErrorCount);
            TissotSpmiDeinit(&spmi);
        } else {
            DiagDword(&diag, L"VbusMapped", 0);
        }
    }

    DiagDword(&diag, L"ProbeDone", 1);

    DiagClose(&diag);
}

/* ============================================================== standalone probe */

/*
 * Ping ulang berkala.
 *
 * Kalau probe pertama gagal ACK, penyebab paling mungkin bukan pin salah
 * (pin sudah diambil dari DTB) melainkan panel belum mendapat daya saat
 * DriverEntry jalan - regulator touch biasanya baru dinyalakan driver display.
 *
 * Thread ini mencoba lagi 4x tiap 5 detik dan mencatat Ping1..Ping4.
 * Kalau Ping1=0 tapi Ping3=1, artinya I2C kita benar dan yang kurang hanya
 * urutan daya - masalah yang sama sekali berbeda dari "pin/ timing salah".
 * Tanpa ini kita butuh satu siklus boot tambahan hanya untuk mengetahuinya.
 */

#define PING_INTERVAL_S     5
#define PING_ATTEMPTS       12

static VOID TissotCleanup(_Inout_ PTISSOT_DEVICE Dev);

static VOID
TissotPingThread(_In_ PVOID Context)
{
    static TISSOT_DEVICE dev;
    DIAG_CTX      diag;
    LARGE_INTEGER delay;
    WCHAR         name[32];
    UCHAR         chipId;
    NTSTATUS      status;
    ULONG         n;

    UNREFERENCED_PARAMETER(Context);

    delay.QuadPart = -(LONGLONG)PING_INTERVAL_S * 10 * 1000 * 1000;  /* relatif */

    RtlZeroMemory(&dev, sizeof(dev));

    DiagOpen(&diag);

    if (!NT_SUCCESS(TissotHwInit(&dev))) {
        DiagDword(&diag, L"PingMapFailed", 1);
        DiagClose(&diag);
        PsTerminateSystemThread(STATUS_SUCCESS);
        return;
    }

    /* TissotHwInit menahan RST rendah; lepaskan supaya chip keluar dari reset */
    TissotHwReset(&dev);

    for (n = 1; n <= PING_ATTEMPTS; n++) {

        KeDelayExecutionThread(KernelMode, FALSE, &delay);

        chipId = 0;
        status = TissotI2cReadReg(&dev, FT_REG_CHIPID, &chipId);

        DiagDword(&diag, NumName(name, L"Ping", n), NT_SUCCESS(status) ? 1 : 0);
        DiagDword(&diag, NumName(name, L"PingInt", n), TissotPinRead(&dev, PIN_INT) ? 1 : 0);

        if (NT_SUCCESS(status)) {
            DiagDword(&diag, NumName(name, L"PingId", n), chipId);
        }

        DiagDword(&diag, L"PingDone", n);
    }

    DiagClose(&diag);

    TissotCleanup(&dev);
    PsTerminateSystemThread(STATUS_SUCCESS);
}

static TISSOT_DEVICE g_Standalone;

static VOID
TissotStandaloneProbe(_In_ PUNICODE_STRING ServicesPath)
{
    HANDLE thread = NULL;

    /*
     * TIDAK ADA GERBANG LAGI.
     *
     * Sejarah gerbang ini, supaya tidak ada yang mengulanginya:
     *
     * v1: "jalan kecuali ProbeEnable == 0", lalu menulis 0 sebelum kerja.
     *     Boot pertama jalan, semua boot berikutnya keluar. Saya membaca
     *     data basi berjam-jam karena BuildStamp di hive masih milik biner
     *     lama, dan sempat menyimpulkan hal yang salah tentang hardware.
     *
     * v2/v3: "harus == 1". Ini butuh menulis registry offline. `reg.exe`
     *     diblokir Security Policy, dan menyunting sel hive manual TERBUKTI
     *     BERBAHAYA - percobaan pertama salah offset dan hampir merusak
     *     SYSTEM hive (hive korup = Windows tidak bisa boot).
     *
     * v4: "jalan kalau belum ada". Terdengar aman, tapi tetap gagal karena
     *     nilai 0 sudah tersimpan permanen dari v1 di disk.
     *
     * Kesimpulan: gerbang ini hanya menambah jalur kegagalan tanpa memberi
     * perlindungan nyata. Probe tidak pernah menggantung mesin - Stage
     * selalu mencapai 7 (READY) dan driver keluar dengan bersih. Jadi
     * gerbangnya dihapus, bukan diperbaiki lagi.
     *
     * Kalau nanti ternyata probe mematikan mesin, baru tambahkan pemadam.
     * Sampai sekarang belum pernah terjadi.
     */

    if (!BuildDiagPath(ServicesPath)) {
        return;
    }

    RtlZeroMemory(&g_Standalone, sizeof(g_Standalone));
    g_Standalone.Stage = STAGE_NONE;

    TissotProbe(&g_Standalone);
    TissotCleanup(&g_Standalone);

    /* ping susulan - biarkan jalan di thread sendiri, jangan tahan boot */
    if (NT_SUCCESS(PsCreateSystemThread(&thread,
                                        THREAD_ALL_ACCESS,
                                        NULL,
                                        NULL,
                                        NULL,
                                        TissotPingThread,
                                        NULL))) {
        ZwClose(thread);
    }
}

/* ==================================================================== WDM glue */

typedef struct _DEVICE_CONTEXT {
    TISSOT_DEVICE   Hw;
    PDEVICE_OBJECT  LowerDevice;
} DEVICE_CONTEXT, *PDEVICE_CONTEXT;

static VOID
TissotCleanup(_Inout_ PTISSOT_DEVICE Dev)
{
    if (Dev->Tlmm != NULL) {
        MmUnmapIoSpace(Dev->Tlmm, Dev->TlmmLen);
        Dev->Tlmm = NULL;
    }
}

static NTSTATUS
TissotDispatchPnp(_In_ PDEVICE_OBJECT DeviceObject, _In_ PIRP Irp)
{
    PDEVICE_CONTEXT    ctx   = (PDEVICE_CONTEXT)DeviceObject->DeviceExtension;
    PIO_STACK_LOCATION irpSp = IoGetCurrentIrpStackLocation(Irp);
    NTSTATUS           status;

    switch (irpSp->MinorFunction) {

    case IRP_MN_START_DEVICE:
        /*
         * START_DEVICE selalu di PASSIVE_LEVEL, jadi aman memanggil
         * ZwCreateKey / MmMapIoSpaceEx / KeStallExecutionProcessor.
         */
        TissotProbe(&ctx->Hw);
        IoSkipCurrentIrpStackLocation(Irp);
        return IoCallDriver(ctx->LowerDevice, Irp);

    case IRP_MN_REMOVE_DEVICE:
        TissotCleanup(&ctx->Hw);
        IoSkipCurrentIrpStackLocation(Irp);
        status = IoCallDriver(ctx->LowerDevice, Irp);
        IoDetachDevice(ctx->LowerDevice);
        IoDeleteDevice(DeviceObject);
        return status;

    default:
        IoSkipCurrentIrpStackLocation(Irp);
        return IoCallDriver(ctx->LowerDevice, Irp);
    }
}

static NTSTATUS
TissotDispatchCreateClose(_In_ PDEVICE_OBJECT DeviceObject, _In_ PIRP Irp)
{
    UNREFERENCED_PARAMETER(DeviceObject);

    Irp->IoStatus.Status      = STATUS_SUCCESS;
    Irp->IoStatus.Information = 0;
    IoCompleteRequest(Irp, IO_NO_INCREMENT);
    return STATUS_SUCCESS;
}

static NTSTATUS
TissotDispatchDeviceControl(_In_ PDEVICE_OBJECT DeviceObject, _In_ PIRP Irp)
{
    UNREFERENCED_PARAMETER(DeviceObject);

    Irp->IoStatus.Status      = STATUS_INVALID_DEVICE_REQUEST;
    Irp->IoStatus.Information = 0;
    IoCompleteRequest(Irp, IO_NO_INCREMENT);
    return STATUS_INVALID_DEVICE_REQUEST;
}

static NTSTATUS
TissotAddDevice(_In_ PDRIVER_OBJECT DriverObject, _In_ PDEVICE_OBJECT PhysicalDeviceObject)
{
    PDEVICE_OBJECT  deviceObject = NULL;
    PDEVICE_CONTEXT ctx;
    NTSTATUS        status;

    status = IoCreateDevice(DriverObject,
                            sizeof(DEVICE_CONTEXT),
                            NULL,
                            FILE_DEVICE_UNKNOWN,
                            FILE_DEVICE_SECURE_OPEN,
                            FALSE,
                            &deviceObject);
    if (!NT_SUCCESS(status)) {
        return status;
    }

    ctx = (PDEVICE_CONTEXT)deviceObject->DeviceExtension;
    RtlZeroMemory(ctx, sizeof(*ctx));

    ctx->LowerDevice = IoAttachDeviceToDeviceStack(deviceObject, PhysicalDeviceObject);
    if (ctx->LowerDevice == NULL) {
        IoDeleteDevice(deviceObject);
        return STATUS_NO_SUCH_DEVICE;
    }

    deviceObject->Flags |= DO_BUFFERED_IO;
    deviceObject->Flags &= ~DO_DEVICE_INITIALIZING;

    return STATUS_SUCCESS;
}

static VOID
TissotUnload(_In_ PDRIVER_OBJECT DriverObject)
{
    UNREFERENCED_PARAMETER(DriverObject);
}

NTSTATUS
DriverEntry(_In_ PDRIVER_OBJECT DriverObject, _In_ PUNICODE_STRING RegistryPath)
{
    ULONG i;

    DriverObject->DriverExtension->AddDevice = TissotAddDevice;
    DriverObject->DriverUnload               = TissotUnload;

    for (i = 0; i <= IRP_MJ_MAXIMUM_FUNCTION; i++) {
        DriverObject->MajorFunction[i] = TissotDispatchDeviceControl;
    }

    DriverObject->MajorFunction[IRP_MJ_CREATE]         = TissotDispatchCreateClose;
    DriverObject->MajorFunction[IRP_MJ_CLOSE]          = TissotDispatchCreateClose;
    DriverObject->MajorFunction[IRP_MJ_CLEANUP]        = TissotDispatchCreateClose;
    DriverObject->MajorFunction[IRP_MJ_PNP]            = TissotDispatchPnp;
    DriverObject->MajorFunction[IRP_MJ_DEVICE_CONTROL] = TissotDispatchDeviceControl;

    /*
     * Tahap 1: jalankan probe di sini (bukan menunggu PDO dari ACPI).
     * BuildDiagPath dipanggil lebih dulu supaya jalur PnP juga punya tujuan
     * tulis kalau nanti node ACPI ditambahkan.
     */
    BuildDiagPath(RegistryPath);

    if (RegistryPath != NULL) {
        TissotStandaloneProbe(RegistryPath);
    }

    return STATUS_SUCCESS;
}
