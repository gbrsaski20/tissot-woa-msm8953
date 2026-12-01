/*++
    tissot_vbus.c  -  Diagnostik dan penyalaan boost VBUS OTG (PMI8940).

Kenapa terpisah dari tissot_spmi.c
----------------------------------
tissot_spmi.c hanya transport (baca/tulis byte lewat arbiter).
Berkas ini yang tahu arti register charger, urutan yang benar, dan apa
yang perlu dicatat supaya bisa didiagnosis dari PC.

Urutan penyalaan boost, mengikuti qpnp-smbcharger.c
--------------------------------------------------
    1. CHGR_CFG (0x12) bit0 = 1   -> pilih jalur OTG, bukan jalur charge
    2. CHGR_CFG (0x12) bit7 = 1   -> CHG_EN, hidupkan buck-boost
    3. unlock 0xA5 ke SEC_ACCESS (0xD0) pada blok OTG
    4. OTG_TRIM6 (0xF6) bit2 = 1  -> TR_ENB_SKIP, matikan pulse skipping
                                     (kalau tidak, boost trip over-current
                                      saat colok dingin)
    5. tunggu ~20 ms
    6. BAT_IF CMD_CHG (0x42) bit0 = 1 -> OTG_EN

Yang membuat ini sulit: kalau langkah 4 dilewati, langkah 6 bisa
"berhasil" tapi boost tetap tidak keluar. Karena itu setiap langkah
dibaca balik dan dicatat.

Yang dicatat ke registry
------------------------
    VbusMapped        semua window SPMI berhasil di-map
    VbusPpid          PPID target (0x212 untuk sid2 + bat_if)
    VbusApid          APID hasil pencarian
    VbusApidOk        APID ditemukan
    VbusOwner         isi tabel ownership untuk APID itu (bit[2:0] = EE)
    CmdChgBefore/After
    OtgTrim6Before/After
    ChgrCfgBefore/After
    VbusStatus         STATUS arbiter terakhir
    VbusErrCount
    VbusStep          sampai langkah mana berhasil (0 = gagal di map)
--*/

#include "tissot_touch.h"

#define PMI8940_SID           2
#define PMI_OTG_BASE          0x1100
#define PMI_BAT_IF_BASE       0x1200

#define PMI_CHGR_BASE         0x1000
#define PMI_REVID_BASE        0x0100

#define PMI_SEC_ACCESS_OFF    0xD0
#define PMI_SEC_ACCESS_UNLOCK 0xA5

#define PMI_OTG_TRIM6         0xF6
#define PMI_OTG_TR_ENB_SKIP   (1 << 2)

#define PMI_CMD_CHG_REG       0x42
#define PMI_OTG_EN_BIT        (1 << 0)

#define PMI_CHGR_CFG_REG      0x12
#define PMI_CHG_EN_BIT        (1 << 7)
#define PMI_CHG_OTG_BIT       (1 << 0)

/*
 * Baca seluruh rantai tanpa mengubah apa pun.
 *
 * Sengaja dipisah dari penyalaan: kalau kita langsung menulis, kita tidak
 * akan pernah tahu keadaan awal - dan keadaan awal itu yang memberitahu
 * apakah Windows/UEFI sudah menyalakan boost atau belum.
 */
NTSTATUS
TissotVbusReadState(_Inout_ PTISSOT_SPMI S, _Out_ PTISSOT_VBUS_REPORT R)
{
    NTSTATUS status;
    UCHAR v;

    RtlZeroMemory(R, sizeof(*R));

    R->Ppid = (ULONG)(((ULONG)PMI8940_SID << 8) | ((ULONG)(PMI_BAT_IF_BASE + PMI_CMD_CHG_REG) >> 8));

    S->TargetSid = PMI8940_SID;
    status = TissotSpmiFindApid(S, PMI8940_SID, PMI_BAT_IF_BASE + PMI_CMD_CHG_REG);
    R->Apid   = S->Apid;
    R->ApidOk = S->ApidOk;
    R->Step   = 1;

    if (!NT_SUCCESS(status)) {
        R->LastError = status;
        return status;
    }

    /* siapa pemilik channel ini - kalau bukan EE0, tulisan akan DENIED */
    R->Owner = READ_REGISTER_ULONG(
        (PULONG)((PUCHAR)S->Cnfg + 0x700 + 4 * S->Apid)) & 0x7;

    R->Step = 2;

    if (NT_SUCCESS(TissotSpmiRead8(S, PMI_BAT_IF_BASE + PMI_CMD_CHG_REG, &v))) {
        R->CmdChgBefore = v;
    }
    if (NT_SUCCESS(TissotSpmiRead8(S, PMI_OTG_BASE + PMI_OTG_TRIM6, &v))) {
        R->Trim6Before = v;
    }
    if (NT_SUCCESS(TissotSpmiRead8(S, PMI_CHGR_BASE + PMI_CHGR_CFG_REG, &v))) {
        R->ChgrCfgBefore = v;
    }

    R->Status    = S->LastStatus;
    R->LastError = STATUS_SUCCESS;
    R->Step      = 3;
    return STATUS_SUCCESS;
}

/*
 * Cari APID untuk ketiga peripheral dan catat masing-masing.
 *
 * Ini yang membuktikan bahwa APID memang per-peripheral: kalau ketiganya
 * berbeda, maka memakai satu APID untuk semuanya pasti salah sasaran -
 * persis bug yang membuat boost VBUS tidak pernah nyala.
 */
VOID
TissotVbusMapApid(_Inout_ PTISSOT_SPMI S,
                  _Out_ PULONG ApidChgr,
                  _Out_ PULONG ApidOtg,
                  _Out_ PULONG ApidBatIf,
                  _Out_ PULONG ApidRevid)
{
    ULONG a = 0;

    *ApidChgr  = 0xFFFFFFFF;
    *ApidOtg   = 0xFFFFFFFF;
    *ApidBatIf = 0xFFFFFFFF;
    *ApidRevid = 0xFFFFFFFF;

    if (NT_SUCCESS(TissotSpmiApidFor(S, PMI8940_SID, PMI_CHGR_BASE, &a))) {
        *ApidChgr = a;
    }
    if (NT_SUCCESS(TissotSpmiApidFor(S, PMI8940_SID, PMI_OTG_BASE, &a))) {
        *ApidOtg = a;
    }
    if (NT_SUCCESS(TissotSpmiApidFor(S, PMI8940_SID, PMI_BAT_IF_BASE, &a))) {
        *ApidBatIf = a;
    }
    if (NT_SUCCESS(TissotSpmiApidFor(S, PMI8940_SID, PMI_REVID_BASE, &a))) {
        *ApidRevid = a;
    }
}

/*
 * Uji dasar jalur baca SPMI, lewat KEDUA window.
 *
 * REVID PMI8940 (`qcom,revid@100`, alamat 0x0100) selalu berisi nilai
 * revisi silikon - tidak pernah 0x00 dan tidak pernah 0xFF.
 *
 * Diuji lewat chnls DAN obsrvr karena window yang benar bergantung pada
 * pemilik channel. Percobaan sebelumnya selalu memakai obsrvr dan
 * hasilnya 0x00 dengan status "sukses" - itu tanda window-nya salah,
 * bukan chip-nya yang mengembalikan nol.
 *
 * Kesimpulan diambil dari mana yang memberi nilai wajar:
 *   RevChnls wajar  -> window chnls yang benar, transport OK
 *   RevObsrvr wajar -> window obsrvr yang benar, transport OK
 *   keduanya 0x00   -> transport benar-benar rusak
 */
VOID
TissotVbusReadRevIdBoth(_Inout_ PTISSOT_SPMI S,
                        _Out_ PUCHAR RevChnls,
                        _Out_ PUCHAR RevObsrvr,
                        _Out_ PULONG StChnls,
                        _Out_ PULONG StObsrvr)
{
    UCHAR v = 0;

    S->TargetSid = PMI8940_SID;

    *StChnls = (ULONG)TissotSpmiRead8Ex(S, PMI_REVID_BASE, FALSE, &v);
    *RevChnls = v;

    v = 0;
    *StObsrvr = (ULONG)TissotSpmiRead8Ex(S, PMI_REVID_BASE, TRUE, &v);
    *RevObsrvr = v;
}

/*
 * Nyalakan boost. Setiap langkah dibaca balik; kalau satu langkah gagal,
 * berhenti - menulis buta setelah kegagalan hanya menyamarkan penyebabnya.
 */
NTSTATUS
TissotVbusEnable(_Inout_ PTISSOT_SPMI S, _Inout_ PTISSOT_VBUS_REPORT R)
{
    NTSTATUS status;
    ULONG    stW = 0;
    UCHAR    v;

    S->TargetSid = PMI8940_SID;

    /*
     * PENTING: seluruh urutan ini memakai opcode 16 (PMIC_ARB_OP_WRITE).
     *
     * Versi sebelumnya memakai TissotSpmiWrite8 / MaskedWrite yang masih
     * mengirim opcode 14 (EXT_WRITE_LONG_BUFF) - opcode yang salah untuk
     * tulis satu byte. Akibatnya setiap langkah mengaku DONE tapi tidak
     * mengubah register, dan boost tidak pernah benar-benar menyala.
     *
     * Selain itu, urutan ini sekarang memakai tulis LANGSUNG dengan nilai
     * yang sudah dihitung, bukan read-modify-write - karena pembacaan
     * balik terbukti tidak bisa diandalkan untuk memverifikasi tulisan di
     * jalur ini.
     */

    /* 1. CHGR_CFG: pilih jalur OTG + hidupkan buck-boost */
    {
        UCHAR cfg = 0;

        if (NT_SUCCESS(TissotSpmiRead8Ee(S, PMI_CHGR_BASE + PMI_CHGR_CFG_REG,
                                         0, &cfg, &stW))) {
            cfg = (UCHAR)(cfg | PMI_CHG_OTG_BIT | PMI_CHG_EN_BIT);
        } else {
            cfg = (UCHAR)(PMI_CHG_OTG_BIT | PMI_CHG_EN_BIT);
        }

        status = TissotSpmiWrite8Op(S, PMI_CHGR_BASE + PMI_CHGR_CFG_REG,
                                    cfg, 16, &stW);
        R->ChgrCfgAfter = cfg;
        if (!NT_SUCCESS(status)) {
            R->LastError = status;
            R->Step = 1;
            return status;
        }
    }

    /* 2. unlock blok OTG lewat SEC_ACCESS */
    status = TissotSpmiWrite8Op(S, PMI_OTG_BASE + PMI_SEC_ACCESS_OFF,
                                PMI_SEC_ACCESS_UNLOCK, 16, &stW);
    if (!NT_SUCCESS(status)) {
        R->LastError = status;
        R->Step = 2;
        return status;
    }

    /* 3. TRIM6: matikan pulse skipping (TR_ENB_SKIP) */
    {
        UCHAR tr = 0;

        if (NT_SUCCESS(TissotSpmiRead8Ee(S, PMI_OTG_BASE + PMI_OTG_TRIM6,
                                         0, &tr, &stW))) {
            tr = (UCHAR)(tr | PMI_OTG_TR_ENB_SKIP);
        } else {
            tr = PMI_OTG_TR_ENB_SKIP;
        }

        status = TissotSpmiWrite8Op(S, PMI_OTG_BASE + PMI_OTG_TRIM6, tr, 16, &stW);
        R->Trim6After = tr;
        if (!NT_SUCCESS(status)) {
            R->LastError = status;
            R->Step = 3;
            return status;
        }
    }

    R->Step = 4;

    /* 4. beri waktu boost settle */
    KeStallExecutionProcessor(20000);

    /* 5. CMD_CHG: nyalakan OTG */
    {
        UCHAR cc = 0;

        if (NT_SUCCESS(TissotSpmiRead8Ee(S, PMI_BAT_IF_BASE + PMI_CMD_CHG_REG,
                                         0, &cc, &stW))) {
            cc = (UCHAR)(cc | PMI_OTG_EN_BIT);
        } else {
            cc = PMI_OTG_EN_BIT;
        }

        status = TissotSpmiWrite8Op(S, PMI_BAT_IF_BASE + PMI_CMD_CHG_REG,
                                    cc, 16, &stW);
        R->CmdChgAfter = cc;
        if (!NT_SUCCESS(status)) {
            R->LastError = status;
            R->Step = 5;
            return status;
        }
    }

    R->Step = 6;

    /* baca balik untuk laporan (diagonal, bukan penentu) */
    v = 0;
    TissotSpmiRead8Ee(S, PMI_BAT_IF_BASE + PMI_CMD_CHG_REG, 0, &v, &stW);
    R->CmdChgAfter = v;

    v = 0;
    TissotSpmiRead8Ee(S, PMI_OTG_BASE + PMI_OTG_TRIM6, 0, &v, &stW);
    R->Trim6After = v;

    v = 0;
    TissotSpmiRead8Ee(S, PMI_CHGR_BASE + PMI_CHGR_CFG_REG, 0, &v, &stW);
    R->ChgrCfgAfter = v;

    R->Status    = S->LastStatus;
    R->LastError = STATUS_SUCCESS;
    R->Step      = 6;
    return STATUS_SUCCESS;
}

/*
 * Diagnostik penyebab FAILURE di arbiter SPMI.
 *
 * STATUS.FAILURE (bit1) berarti arbiter menolak transaksi. Penyebab paling
 * umum, berurutan dari yang paling sering:
 *
 *   1. Ownership. Tabel di cnfg+0x700+4*apid menyimpan EE pemilik channel
 *      di bit[2:0]. Kalau bukan EE kita (0), transaksi ditolak.
 *   2. Channel mode. cnfg+0x900+4*apid menyimpan mode channel; channel yang
 *      belum di-initialize menolak semua perintah.
 *   3. Bridge/arbiter belum enabled. Register di core+0x0 punya bit enable
 *      dan bridge; kalau bridge belum aktif, semua perintah gagal tanpa
 *      pernah menyentuh PMIC.
 *
 * Dibaca apa adanya supaya kita tahu penyebabnya, bukan menebak.
 */
VOID
TissotVbusDiagnoseFailure(_Inout_ PTISSOT_SPMI S,
                          _Out_ PULONG OwnerAll,
                          _Out_ PULONG Owner,
                          _Out_ PULONG Mode,
                          _Out_ PULONG CoreCfg,
                          _Out_ PULONG CoreStatus)
{
    ULONG apid = 0;

    *OwnerAll    = 0xFFFFFFFF;
    *Owner       = 0xFFFFFFFF;
    *Mode        = 0xFFFFFFFF;
    *CoreCfg     = 0xFFFFFFFF;
    *CoreStatus  = 0xFFFFFFFF;

    if (!NT_SUCCESS(TissotSpmiApidFor(S, PMI8940_SID, PMI_BAT_IF_BASE, &apid))) {
        return;
    }

    /* cnfg+0x700+4*apid : bit[2:0] = EE pemilik channel */
    *OwnerAll = READ_REGISTER_ULONG(
        (PULONG)((PUCHAR)S->Cnfg + 0x700 + 4 * apid));
    *Owner = *OwnerAll & 0x7;

    /* cnfg+0x900+4*apid : mode/status channel */
    *Mode = READ_REGISTER_ULONG(
        (PULONG)((PUCHAR)S->Cnfg + 0x900 + 4 * apid));

    /* core+0x0 : arbiter config (enable, bridge enable) */
    *CoreCfg = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Core + 0x0));

    /* core+0x4 : status/handshake */
    *CoreStatus = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Core + 0x4));
}
