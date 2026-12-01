/*++
    tissot_spmi.c  -  Klien SPMI PMIC arbiter minimal untuk MSM8953,
                      dipakai untuk MEMERIKSA dan menyalakan boost VBUS OTG
                      pada PMI8940.

Kenapa modul ini ada
--------------------
USB OTG di tissot tidak memberi daya ke perangkat karena VBUS 5 V tidak
pernah dinyalakan. DWC3 tidak punya switch VBUS sendiri; di Android,
qpnp-smbcharger.c menyalakan boost converter di dalam PMI8940 lewat SPMI.

`TissotUsbDxe.c` (DXE, di dalam boot.img) sudah mencoba itu, tapi kita tidak
tahu sampai di mana rantainya putus - diagnostiknya hanya kotak di layar UEFI.
Dan yang menentukan OTG saat Windows berjalan adalah state SPMI SESUDAH
Windows mengambil alih, bukan saat UEFI.

Jadi modul ini melakukan hal yang sama dari dalam Windows dan menulis
hasilnya ke registry, supaya bisa dibaca dari PC tanpa memotret layar.

Seluruh konstanta diverifikasi terhadap stock DTB (13-stock-ref/stock-dtb.dtb):

    /soc/qcom,spmi@200f000
      reg = <0x200F000 0x1000> <0x2400000 0x800000> <0x2C00000 0x800000>
            <0x3800000 0x200000> <0x200A000 0x2100>
      qcom,pmic-arb-ee = 0
    /soc/qcom,spmi@200f000/qcom,pmi8940@2          sid = 2
      qcom,qpnp-smbcharger/qcom,otg@1100           otg_base
      qcom,qpnp-smbcharger/qcom,bat-if@1200        bat_if_base

Struktur mengikuti drivers/spmi/spmi-pmic-arb.c (v2 ops) dan
drivers/power/supply/qcom/qpnp-smbcharger.c.
--*/

#include "tissot_touch.h"

/* --------------------------------------------------------------------- alamat */

#define SPMI_CORE_BASE_PA     0x0200F000UL
#define SPMI_CORE_SIZE        0x00001000UL

#define SPMI_CHNLS_BASE_PA    0x02400000UL
#define SPMI_CHNLS_SIZE       0x00800000UL

#define SPMI_OBSRVR_BASE_PA   0x02C00000UL
#define SPMI_OBSRVR_SIZE      0x00800000UL

#define SPMI_CNFG_BASE_PA     0x0200A000UL
#define SPMI_CNFG_SIZE        0x00002100UL

#define SPMI_EE               0
#define SPMI_MAX_APID         512

/* register di dalam window */
#define SPMI_ARB_CMD          0x00
#define SPMI_ARB_STATUS       0x08
#define SPMI_ARB_WDATA0       0x10
#define SPMI_ARB_RDATA0       0x18

#define SPMI_ARB_STATUS_DONE      (1UL << 0)
#define SPMI_ARB_STATUS_FAILURE   (1UL << 1)
#define SPMI_ARB_STATUS_DENIED    (1UL << 2)
#define SPMI_ARB_STATUS_DROPPED   (1UL << 3)

#define SPMI_ARB_OP_READ      15
#define SPMI_ARB_OP_WRITE     14

#define SPMI_STATUS_ERR_MASK  (SPMI_ARB_STATUS_FAILURE | \
                               SPMI_ARB_STATUS_DENIED  | \
                               SPMI_ARB_STATUS_DROPPED)

/*
 * Window channel = 0x8000 * apid + 0x1000 * ee.
 * Apid maksimum 511, ee 0 -> offset mentok 0x3FF8000, masih di dalam 8 MB.
 */
#define SPMI_CHAN_WINDOW(apid)  (0x8000UL * (ULONG)(apid) + 0x1000UL * SPMI_EE)

/* PPID = (sid << 8) | (alamat peripheral >> 8) */
#define SPMI_PPID(sid, addr)  ((ULONG)(((ULONG)(sid) << 8) | ((ULONG)(addr) >> 8)))

/* ----------------------------------------------------------- PMI8940 (SMB charger) */

#define PMI8940_SID           2
#define PMI_OTG_BASE          0x1100
#define PMI_BAT_IF_BASE       0x1200

#define PMI_SEC_ACCESS_OFF    0xD0
#define PMI_SEC_ACCESS_UNLOCK 0xA5

#define PMI_OTG_TRIM6         0xF6
#define PMI_OTG_TR_ENB_SKIP   (1 << 2)
#define PMI_OTG_ENG_OTG       (1 << 4)   /* OTG engine enable */

#define PMI_CMD_CHG_REG       0x42
#define PMI_OTG_EN_BIT        (1 << 0)

#define PMI_CHGR_CFG_REG      0x12
#define PMI_CHG_EN_BIT        (1 << 7)
#define PMI_CHG_OTG_BIT       (1 << 0)

/* ------------------------------------------------------------------ struktur */

/*
 * TISSOT_SPMI dan PTISSOT_SPMI didefinisikan di tissot_touch.h supaya
 * semua modul memakai satu definisi.
 */

/* --------------------------------------------------------------- akses mentah */

static ULONG
SpmiMapEntry(_In_ PTISSOT_SPMI S, _In_ ULONG Apid)
{
    return READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Core + 0x800 + 4 * Apid));
}

static ULONG
SpmiOwnerEntry(_In_ PTISSOT_SPMI S, _In_ ULONG Apid)
{
    return READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Cnfg + 0x700 + 4 * Apid));
}

/* ------------------------------------------------------- inisialisasi / APID */

NTSTATUS
TissotSpmiInit(_Out_ PTISSOT_SPMI S)
{
    PHYSICAL_ADDRESS pa;

    RtlZeroMemory(S, sizeof(*S));

    pa.QuadPart = SPMI_CORE_BASE_PA;
    S->Core = MmMapIoSpaceEx(pa, SPMI_CORE_SIZE, PAGE_READWRITE | PAGE_NOCACHE);

    pa.QuadPart = SPMI_CHNLS_BASE_PA;
    S->Chnls = MmMapIoSpaceEx(pa, SPMI_CHNLS_SIZE, PAGE_READWRITE | PAGE_NOCACHE);

    pa.QuadPart = SPMI_OBSRVR_BASE_PA;
    S->Obsrvr = MmMapIoSpaceEx(pa, SPMI_OBSRVR_SIZE, PAGE_READWRITE | PAGE_NOCACHE);

    pa.QuadPart = SPMI_CNFG_BASE_PA;
    S->Cnfg = MmMapIoSpaceEx(pa, SPMI_CNFG_SIZE, PAGE_READWRITE | PAGE_NOCACHE);

    if (S->Core == NULL || S->Chnls == NULL ||
        S->Obsrvr == NULL || S->Cnfg == NULL) {
        return STATUS_INSUFFICIENT_RESOURCES;
    }

    return STATUS_SUCCESS;
}

VOID
TissotSpmiDeinit(_Inout_ PTISSOT_SPMI S)
{
    PHYSICAL_ADDRESS pa;

    if (S->Core) {
        pa.QuadPart = SPMI_CORE_BASE_PA;
        MmUnmapIoSpace(S->Core, SPMI_CORE_SIZE);
        S->Core = NULL;
    }
    if (S->Chnls) {
        pa.QuadPart = SPMI_CHNLS_BASE_PA;
        MmUnmapIoSpace(S->Chnls, SPMI_CHNLS_SIZE);
        S->Chnls = NULL;
    }
    if (S->Obsrvr) {
        pa.QuadPart = SPMI_OBSRVR_BASE_PA;
        MmUnmapIoSpace(S->Obsrvr, SPMI_OBSRVR_SIZE);
        S->Obsrvr = NULL;
    }
    if (S->Cnfg) {
        pa.QuadPart = SPMI_CNFG_BASE_PA;
        MmUnmapIoSpace(S->Cnfg, SPMI_CNFG_SIZE);
        S->Cnfg = NULL;
    }
}

/*
 * APID itu PER PERIPHERAL, bukan per PMIC.
 *
 * PMI8940 punya beberapa peripheral di dalamnya: chgr@1000, otg@1100,
 * bat-if@1200, dan seterusnya. Masing-masing punya channel APID sendiri,
 * karena APID menunjuk ke LUN SPMI tertentu.
 *
 * Kesalahan yang pernah terjadi (dan menjelaskan kenapa boost VBUS tidak
 * pernah mau nyala, baik di DXE maupun di percobaan pertama driver ini):
 * APID dicari sekali untuk bat-if, lalu dipakai untuk menulis ke otg dan
 * chgr. Tulisan masuk ke peripheral yang salah, arbiter melaporkan DONE
 * karena transaksinya memang sah - hanya sasarannya keliru - dan register
 * yang kita baca balik tidak berubah.
 *
 * Jadi sekarang setiap alamat diterjemahkan ke APID-nya sendiri.
 */
NTSTATUS
TissotSpmiApidFor(_In_ PTISSOT_SPMI S, _In_ ULONG Sid, _In_ ULONG Addr,
                  _Out_ PULONG Apid)
{
    ULONG ppid = SPMI_PPID(Sid, Addr);
    ULONG apid;
    ULONG val;

    for (apid = 0; apid < SPMI_MAX_APID; apid++) {
        val = SpmiMapEntry(S, apid);
        if (val == 0) {
            continue;
        }
        if (((val >> 8) & 0xFFF) == ppid) {
            *Apid = apid;
            return STATUS_SUCCESS;
        }
    }

    return STATUS_NOT_FOUND;
}

/*
 * Versi lama, dipertahankan supaya pemanggil yang hanya butuh satu
 * peripheral tetap bisa memakai S->Apid (dipakai untuk diagnostik).
 */
NTSTATUS
TissotSpmiFindApid(_Inout_ PTISSOT_SPMI S, _In_ ULONG Sid, _In_ ULONG Addr)
{
    NTSTATUS status;

    status = TissotSpmiApidFor(S, Sid, Addr, &S->Apid);
    S->ApidOk = NT_SUCCESS(status);
    if (!NT_SUCCESS(status)) {
        S->Apid = 0xFFFFFFFF;
    }
    return status;
}

/* ---------------------------------------------------------------- SPMI byte IO */

/*
 * Baca satu byte lewat window tertentu.
 *
 * KENAPA HARUS BISA MEMILIH WINDOW
 *
 * SPMI arbiter v2 punya dua window untuk transaksi: "chnls" dan "obsrvr".
 * Yang benar dipakai bergantung pada SIAPA PEMILIK channel:
 *
 *   - channel milik EE kita    -> pakai chnls
 *   - channel milik EE lain    -> pakai obsrvr (kita hanya "mengamati")
 *
 * Ini persis yang dilakukan qpnp_pmic_arb_read_cmd() di
 * drivers/spmi/spmi-pmic-arb.c:
 *
 *     ee = pmic_arb_get_ee(pa, apid);
 *     base = (ee == pa->ee) ? pa->chnls_addr : pa->obsrvr_addr;
 *
 * Driver ini awalnya SELALU memakai obsrvr. Untuk channel milik kita
 * sendiri (owner = 0), obsrvr mengembalikan 0x00 tanpa error - dan itu
 * yang membuat REVID terbaca 0x00 padahal status "sukses", serta membuat
 * semua register charger tampak tidak berubah setelah ditulis.
 *
 * Karena itu fungsi ini menerima parameter UseObsrvr, supaya kita bisa
 * menguji keduanya dan mendapatkan fakta, bukan asumsi.
 */
static NTSTATUS
SpmiRead8Via(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr,
             _In_ BOOLEAN UseObsrvr, _Out_ PUCHAR Value)
{
    ULONG    offset;
    ULONG    cmd;
    ULONG    status = 0;
    ULONG    i;
    ULONG    apid;
    PUCHAR   win;
    NTSTATUS st;

    st = TissotSpmiApidFor(S, S->TargetSid, Addr, &apid);
    if (!NT_SUCCESS(st)) {
        return st;
    }

    /* chnls juga dipakai untuk baca kalau kita pemilik channel */
    win    = UseObsrvr ? (PUCHAR)S->Obsrvr : (PUCHAR)S->Chnls;
    offset = SPMI_CHAN_WINDOW(apid);
    cmd    = ((ULONG)SPMI_ARB_OP_READ << 27) | (((ULONG)Addr & 0xFF) << 4);

    S->LastCmd = cmd;

    WRITE_REGISTER_ULONG((PULONG)(win + offset + SPMI_ARB_CMD), cmd);

    for (i = 0; i < 400; i++) {
        status = READ_REGISTER_ULONG((PULONG)(win + offset + SPMI_ARB_STATUS));
        if (status & SPMI_ARB_STATUS_DONE) {
            break;
        }
        KeStallExecutionProcessor(50);
    }

    S->LastStatus = status;

    if (!(status & SPMI_ARB_STATUS_DONE)) {
        return STATUS_TIMEOUT;
    }
    if (status & SPMI_STATUS_ERR_MASK) {
        S->ErrorCount++;
        return STATUS_IO_DEVICE_ERROR;
    }

    *Value = (UCHAR)(READ_REGISTER_ULONG((PULONG)(win + offset + SPMI_ARB_RDATA0)) & 0xFF);
    return STATUS_SUCCESS;
}

NTSTATUS
TissotSpmiRead8Ex(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr,
                  _In_ BOOLEAN UseObsrvr, _Out_ PUCHAR Value)
{
    return SpmiRead8Via(S, Addr, UseObsrvr, Value);
}

NTSTATUS
TissotSpmiRead8(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _Out_ PUCHAR Value)
{
    ULONG    apid;
    BOOLEAN  useObsrvr = TRUE;
    NTSTATUS st;

    /*
     * Pilih window sesuai pemilik channel. Kalau pencarian APID gagal,
     * pakai obsrvr seperti sebelumnya.
     */
    if (NT_SUCCESS(TissotSpmiApidFor(S, S->TargetSid, Addr, &apid))) {
        ULONG owner = READ_REGISTER_ULONG(
            (PULONG)((PUCHAR)S->Cnfg + 0x700 + 4 * apid)) & 0x7;

        /* owner == EE kita -> chnls */
        useObsrvr = (owner != SPMI_EE);
    }

    return SpmiRead8Via(S, Addr, useObsrvr, Value);
}

NTSTATUS
TissotSpmiWrite8(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ UCHAR Value)
{
    ULONG    offset;
    ULONG    cmd;
    ULONG    status = 0;
    ULONG    i;
    ULONG    apid;
    NTSTATUS st;

    st = TissotSpmiApidFor(S, S->TargetSid, Addr, &apid);
    if (!NT_SUCCESS(st)) {
        return st;
    }

    offset = SPMI_CHAN_WINDOW(apid);
    cmd    = ((ULONG)SPMI_ARB_OP_WRITE << 27) | (((ULONG)Addr & 0xFF) << 4);
    S->LastCmd = cmd;
    S->WriteCount++;

    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_WDATA0), (ULONG)Value);
    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_CMD), cmd);

    for (i = 0; i < 400; i++) {
        status = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_STATUS));
        if (status & SPMI_ARB_STATUS_DONE) {
            break;
        }
        KeStallExecutionProcessor(50);
    }

    S->LastStatus = status;

    if (!(status & SPMI_ARB_STATUS_DONE)) {
        return STATUS_TIMEOUT;
    }
    if (status & SPMI_STATUS_ERR_MASK) {
        S->ErrorCount++;
        return STATUS_IO_DEVICE_ERROR;
    }

    return STATUS_SUCCESS;
}

NTSTATUS
TissotSpmiMaskedWrite(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr,
                      _In_ UCHAR Mask, _In_ UCHAR Value, _Out_opt_ PUCHAR OldOut)
{
    NTSTATUS status;
    UCHAR    old = 0;

    status = TissotSpmiRead8(S, Addr, &old);
    if (OldOut != NULL) {
        *OldOut = old;
    }
    if (!NT_SUCCESS(status)) {
        return status;
    }

    return TissotSpmiWrite8(S, Addr, (UCHAR)((old & ~Mask) | (Value & Mask)));
}

/*
 * Baca byte dengan perilaku SAMA seperti TissotKeyDxe.c, yang TERBUKTI
 * bekerja di perangkat ini (tombol volume dibaca lewat SPMI di UEFI).
 *
 * Perbedaan penting dari Read8 biasa:
 *
 *   TissotKeyDxe hanya menunggu DONE, lalu membaca RDATA0 - ia TIDAK
 *   memeriksa bit FAILURE sama sekali. Driver ini sebaliknya: begitu
 *   FAILURE terlihat, langsung mengembalikan error tanpa membaca RDATA0.
 *
 * Kalau ternyata data tetap valid walau FAILURE terpasang (mis. bit itu
 * menandakan hal lain pada revisi arbiter ini), maka pemeriksaan saya
 * itulah yang membuang data yang sebenarnya ada.
 *
 * Fungsi ini mengembalikan RDATA0 apa pun status bit-nya, plus status
 * mentah supaya bisa dibandingkan.
 */
NTSTATUS
TissotSpmiRead8Lenient(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr,
                       _Out_ PUCHAR Value, _Out_ PULONG RawStatus)
{
    ULONG    offset;
    ULONG    cmd;
    ULONG    status = 0;
    ULONG    i;
    ULONG    apid;
    NTSTATUS st;

    *Value     = 0;
    *RawStatus = 0;

    st = TissotSpmiApidFor(S, S->TargetSid, Addr, &apid);
    if (!NT_SUCCESS(st)) {
        return st;
    }

    offset = SPMI_CHAN_WINDOW(apid);
    cmd    = ((ULONG)SPMI_ARB_OP_READ << 27) | (((ULONG)Addr & 0xFF) << 4);

    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Obsrvr + offset + SPMI_ARB_CMD), cmd);

    for (i = 0; i < 400; i++) {
        status = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Obsrvr + offset + SPMI_ARB_STATUS));
        if (status & SPMI_ARB_STATUS_DONE) {
            break;
        }
        KeStallExecutionProcessor(50);
    }

    *RawStatus = status;

    if (!(status & SPMI_ARB_STATUS_DONE)) {
        return STATUS_TIMEOUT;
    }

    /* baca RDATA0 tanpa peduli bit FAILURE - persis seperti TissotKeyDxe */
    *Value = (UCHAR)(READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Obsrvr + offset + SPMI_ARB_RDATA0)) & 0xFF);
    return STATUS_SUCCESS;
}

/*
 * Cari APID yang channel-nya BENAR-BENAR milik EE kita.
 *
 * TissotFindPonApid() di TissotKeyDxe.c melakukan ini dan berhasil di
 * perangkat ini:
 *
 *     if (((Reg >> 8) & 0xFFF) == PON_PERIPH) {
 *         if ((MmioRead32 (SPMI_OWNER_REG (Apid)) & 0x7) == 0) {
 *             return Apid;   // owned by EE0
 *         }
 *     }
 *
 * Versi awal di driver ini hanya mencocokkan PPID tanpa memeriksa owner.
 * Kalau ada beberapa channel dengan PPID sama (satu per EE, atau satu
 * per mode), kita bisa memilih yang bukan milik kita - dan arbiter akan
 * menjawab DONE + FAILURE pada setiap transaksi.
 *
 * Di sini setiap kandidat dicatat, supaya kalau tetap gagal kita bisa
 * melihat apakah memang ada lebih dari satu channel.
 */
NTSTATUS
TissotSpmiApidForOwned(_In_ PTISSOT_SPMI S, _In_ ULONG Sid, _In_ ULONG Addr,
                       _Out_ PULONG Apid, _Out_ PULONG CandCount,
                       _Out_ PULONG CandOwners)
{
    ULONG ppid = SPMI_PPID(Sid, Addr);
    ULONG apid;
    ULONG val;
    ULONG n = 0;

    *CandCount = 0;
    if (CandOwners != NULL) {
        CandOwners[0] = 0xFFFFFFFF;
        CandOwners[1] = 0xFFFFFFFF;
        CandOwners[2] = 0xFFFFFFFF;
        CandOwners[3] = 0xFFFFFFFF;
    }

    for (apid = 0; apid < SPMI_MAX_APID; apid++) {
        val = SpmiMapEntry(S, apid);
        if (val == 0) {
            continue;
        }
        if (((val >> 8) & 0xFFF) != ppid) {
            continue;
        }

        /* kandidat ditemukan */
        if (CandOwners != NULL && n < 4) {
            CandOwners[n] = apid;
        }
        n++;

        /* ambil yang ownernya EE0 */
        if ((SpmiOwnerEntry(S, apid) & 0x7) == SPMI_EE) {
            *Apid      = apid;
            *CandCount = n;
            return STATUS_SUCCESS;
        }
    }

    *CandCount = n;
    return (n == 0) ? STATUS_NOT_FOUND : STATUS_ACCESS_DENIED;
}

/*
 * Baca/tulis dengan suku EE EKSPLISIT pada offset window.
 *
 * Ini dugaan terkuat yang tersisa. Di drivers/spmi/spmi-pmic-arb.c:
 *
 *     offset = pa->channel_stride * apid + pa->ee_stride * ee;
 *     data   = base_read(pa->rd_base + offset);
 *
 * `ee` di situ adalah **EE pemilik channel** (dari tabel ownership), bukan
 * EE kita. channel_stride = 0x8000, ee_stride = 0x1000.
 *
 * Driver ini selalu memakai ee = 0. Untuk channel yang ownernya 0 (seperti
 * PON, dan mungkin bat-if) itu kebetulan benar - itulah sebabnya
 * TissotKeyDxe.c berhasil membaca tombol volume tanpa suku EE.
 *
 * Tapi REVID ownernya BUKAN 0 (terbukti: ApidForOwned -> ACCESS_DENIED).
 * Jadi offset kita salah, dan arbiter menjawab FAILURE.
 *
 * Fungsi ini membiarkan pemanggil mencoba suku EE mana pun, supaya kita
 * mendapat fakta dari perangkat, bukan tebakan dari ingatan.
 */
NTSTATUS
TissotSpmiRead8Ee(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ ULONG EeTerm,
                  _Out_ PUCHAR Value, _Out_ PULONG RawStatus)
{
    ULONG    offset;
    ULONG    cmd;
    ULONG    status = 0;
    ULONG    i;
    ULONG    apid;
    NTSTATUS st;

    *Value     = 0;
    *RawStatus = 0;

    st = TissotSpmiApidFor(S, S->TargetSid, Addr, &apid);
    if (!NT_SUCCESS(st)) {
        return st;
    }

    offset = 0x8000UL * apid + 0x1000UL * EeTerm;
    cmd    = ((ULONG)SPMI_ARB_OP_READ << 27) | (((ULONG)Addr & 0xFF) << 4);

    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Obsrvr + offset + SPMI_ARB_CMD), cmd);

    for (i = 0; i < 200; i++) {
        status = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Obsrvr + offset + SPMI_ARB_STATUS));
        if (status & SPMI_ARB_STATUS_DONE) {
            break;
        }
        KeStallExecutionProcessor(50);
    }

    *RawStatus = status;

    if (!(status & SPMI_ARB_STATUS_DONE)) {
        return STATUS_TIMEOUT;
    }

    *Value = (UCHAR)(READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Obsrvr + offset + SPMI_ARB_RDATA0)) & 0xFF);
    return STATUS_SUCCESS;
}

/* Tabel ownership untuk ketiga EE pada APID tertentu. */
VOID
TissotSpmiOwnerTable(_In_ PTISSOT_SPMI S, _In_ ULONG Apid,
                     _Out_ PULONG Own0, _Out_ PULONG Own1, _Out_ PULONG Own2)
{
    *Own0 = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Cnfg + 0x700 + 4 * Apid));
    *Own1 = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Cnfg + 0x800 + 4 * Apid));
    *Own2 = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Cnfg + 0x900 + 4 * Apid));
}

/*
 * Baca dengan retry untuk mengatasi "first read after idle = 0".
 *
 * TEMUAN DARI PERANGKAT (v18):
 *
 *   PON peripheral+0x00 (PERPH_TYPE) -> 0x00   (dibaca pertama)
 *   PON peripheral+0x01 (PERPH_SUBTYPE) -> 0x04 (dibaca kedua)
 *
 * PERPH_TYPE PON PM8953 seharusnya 0x01, bukan 0x00. Dan PERPH_SUBTYPE
 * = 0x04 memang nilai yang benar untuk PON. Jadi register KEDUA terbaca
 * benar sementara yang PERTAMA salah - bukan karena bus-nya rusak,
 * tapi karena transaksi pertama setelah idle mengembalikan nol.
 *
 * Pola yang sama muncul di seluruh percobaan hari ini: revidvalue,
 * cmdchgbefore, chgrcfgbefore, ponrtsts, ponperphtype - semuanya nol
 * pada pembacaan pertama, sementara pembacaan berikutnya masuk akal.
 *
 * Karena itu setiap pembacaan diulang sampai 3 kali dan nilai non-nol
 * pertama yang dipakai. Kalau semuanya nol, memang nol.
 *
 * Ini bukan tambalan buta: nilainya diverifikasi terhadap data perangkat
 * (subtype 0x04 yang benar vs type 0x00 yang salah pada posisi pertama).
 */
NTSTATUS
TissotSpmiRead8Retry(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr,
                     _Out_ PUCHAR Value, _Out_ PULONG Status)
{
    UCHAR v = 0;
    ULONG st = 0;
    ULONG i;
    NTSTATUS lastErr = STATUS_SUCCESS;

    *Value = 0;
    if (Status != NULL) {
        *Status = 0;
    }

    for (i = 0; i < 3; i++) {
        v = 0;
        st = 0;
        lastErr = TissotSpmiRead8Lenient(S, Addr, &v, &st);

        if (Status != NULL) {
            *Status = st;
        }

        if (NT_SUCCESS(lastErr) && v != 0) {
            *Value = v;
            return STATUS_SUCCESS;
        }
    }

    /* semua nol: kembalikan apa adanya, jangan mengarang */
    *Value = v;
    return NT_SUCCESS(lastErr) ? STATUS_SUCCESS : lastErr;
}

/*
 * Enumerasi SEMUA APID yang cocok dengan sebuah PPID, beserta owner-nya.
 *
 * Kembalikan jumlah kandidat dan isi array (maks 8). Untuk tiap kandidat,
 * apid[i] dan own[i] diisi.
 *
 * Kenapa perlu: PON (PPID 0x008) memberi status bersih (0x01) sementara
 * bat-if (PPID 0x212) selalu FAILURE (0x03). REVID (PPID 0x201) juga
 * bersih. Jadi masalahnya bukan transport, tapi APID yang dipilih untuk
 * bat-if - mungkin ada beberapa channel dengan PPID sama.
 */
ULONG
TissotSpmiEnumApid(_In_ PTISSOT_SPMI S, _In_ ULONG Sid, _In_ ULONG Addr,
                   _Out_ PULONG ApidArr, _Out_ PULONG OwnArr, _In_ ULONG Max)
{
    ULONG ppid = SPMI_PPID(Sid, Addr);
    ULONG apid;
    ULONG val;
    ULONG n = 0;

    for (apid = 0; apid < SPMI_MAX_APID && n < Max; apid++) {
        val = SpmiMapEntry(S, apid);
        if (val == 0) {
            continue;
        }
        if (((val >> 8) & 0xFFF) != ppid) {
            continue;
        }
        ApidArr[n] = apid;
        OwnArr[n]  = SpmiOwnerEntry(S, apid) & 0x7;
        n++;
    }

    return n;
}

/*
 * Tulis dengan opcode YANG BISA DIPILIH.
 *
 * Kenapa ini penting:
 *
 * Enum opcode di drivers/spmi/spmi-pmic-arb.c:
 *
 *     PMIC_ARB_OP_EXT_WRITE_LONG_BUFF = 14
 *     PMIC_ARB_OP_READ               = 15
 *     PMIC_ARB_OP_WRITE              = 16   <-- tulis biasa
 *
 * Driver ini memakai 14 sebagai "write". Itu opcode untuk extended write
 * long buff, bukan write satu byte. Pembacaan memakai 15 (benar), sehingga
 * baca berhasil sementara tulis selalu FAILURE.
 *
 * Itu cocok persis dengan data perangkat: REVID/PON (baca) bersih,
 * sementara setiap percobaan tulis ke PMI8940 memberi FAILURE.
 *
 * Catatan: TissotKeyDxe.c hanya pernah MEMBACA SPMI (tidak ada satu pun
 * write), jadi jalur tulis memang belum pernah tervalidasi di proyek ini.
 *
 * Opcode 16 mengisi bit 31 (0x80000000), masih muat di field 5 bit [31:27].
 */
NTSTATUS
TissotSpmiWrite8Op(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ UCHAR Value,
                   _In_ ULONG Opc, _Out_ PULONG StatusOut)
{
    ULONG    offset;
    ULONG    cmd;
    ULONG    status = 0;
    ULONG    i;
    ULONG    apid;
    NTSTATUS st;

    if (StatusOut != NULL) {
        *StatusOut = 0;
    }

    st = TissotSpmiApidFor(S, S->TargetSid, Addr, &apid);
    if (!NT_SUCCESS(st)) {
        return st;
    }

    offset = SPMI_CHAN_WINDOW(apid);
    cmd    = ((ULONG)Opc << 27) | (((ULONG)Addr & 0xFF) << 4);

    S->LastCmd = cmd;
    S->WriteCount++;

    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_WDATA0), (ULONG)Value);
    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_CMD), cmd);

    for (i = 0; i < 400; i++) {
        status = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_STATUS));
        if (status & SPMI_ARB_STATUS_DONE) {
            break;
        }
        KeStallExecutionProcessor(50);
    }

    S->LastStatus = status;

    if (StatusOut != NULL) {
        *StatusOut = status;
    }

    if (!(status & SPMI_ARB_STATUS_DONE)) {
        return STATUS_TIMEOUT;
    }
    if (status & SPMI_STATUS_ERR_MASK) {
        S->ErrorCount++;
        return STATUS_IO_DEVICE_ERROR;
    }

    return STATUS_SUCCESS;
}

/*
 * Tulis dengan pembersihan status lebih dulu.
 *
 * GEJALA YANG MEMBUAT INI PERLU:
 *
 *   semua tulis -> status 0x01 (DONE) hampir seketika
 *   semua register tetap 0x00, termasuk SEC_ACCESS yang baru ditulis 0xA5
 *   sementara BACA tetap benar (Manufacturer ID 0x51 terbaca)
 *
 * Kalau DONE datang seketika dan tidak ada efek, kemungkinan besar yang
 * kita baca adalah bit DONE BASI dari transaksi sebelumnya - register
 * status bersifat sticky. Polling langsung melihat DONE=1 lalu
 * menyimpulkan "selesai", padahal perintah baru belum dijalankan.
 *
 * Jadi sebelum mengirim perintah:
 *   1. baca status
 *   2. kalau DONE terpasang, tulis 1 ke bit DONE untuk membersihkannya
 *   3. beri jeda singkat
 *   4. baru kirim perintah, lalu poll DONE
 *
 * Ini juga mencatat status awal (StaleStatus) supaya bisa dibuktikan.
 */
NTSTATUS
TissotSpmiWrite8Clean(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ UCHAR Value,
                      _In_ ULONG Opc, _Out_ PULONG StaleStatus,
                      _Out_ PULONG FinalStatus)
{
    ULONG    offset;
    ULONG    cmd;
    ULONG    status = 0;
    ULONG    stale = 0;
    ULONG    i;
    ULONG    apid;
    NTSTATUS st;

    *StaleStatus = 0;
    *FinalStatus = 0;

    st = TissotSpmiApidFor(S, S->TargetSid, Addr, &apid);
    if (!NT_SUCCESS(st)) {
        return st;
    }

    offset = SPMI_CHAN_WINDOW(apid);

    /* 1. baca status, catat, lalu bersihkan kalau DONE masih terpasang */
    stale = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_STATUS));
    *StaleStatus = stale;

    if (stale & SPMI_ARB_STATUS_DONE) {
        /* W1C: tulis 1 ke bit DONE untuk menghapusnya */
        WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_STATUS),
                             SPMI_ARB_STATUS_DONE);
    }

    /* 2. jeda supaya status benar-benar bersih sebelum perintah baru */
    KeStallExecutionProcessor(50);

    /* 3. kirim perintah */
    cmd = ((ULONG)Opc << 27) | (((ULONG)Addr & 0xFF) << 4);

    S->LastCmd = cmd;
    S->WriteCount++;

    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_WDATA0), (ULONG)Value);
    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_CMD), cmd);

    /* 4. poll DONE yang BARU */
    for (i = 0; i < 400; i++) {
        status = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_STATUS));
        if (status & SPMI_ARB_STATUS_DONE) {
            break;
        }
        KeStallExecutionProcessor(50);
    }

    S->LastStatus = status;
    *FinalStatus = status;

    if (!(status & SPMI_ARB_STATUS_DONE)) {
        return STATUS_TIMEOUT;
    }
    if (status & SPMI_STATUS_ERR_MASK) {
        S->ErrorCount++;
        return STATUS_IO_DEVICE_ERROR;
    }

    return STATUS_SUCCESS;
}

/*
 * Tulis dengan offset dan CONFIG yang bisa dikendalikan.
 *
 * Dua variabel yang belum pernah diuji untuk jalur TULIS:
 *
 * 1. SUKU EE pada offset window.
 *    Baca terbukti bekerja dengan 0x8000*apid + 0x1000*0. Tapi baca dan
 *    tulis memakai base berbeda (obsrvr vs chnls), dan tidak ada jaminan
 *    suku EE-nya sama. Diuji ee 0..7.
 *
 * 2. REGISTER CONFIG (offset 0x04) di dalam window channel.
 *    Di layout arbiter ada PMIC_ARB_CONFIG di 0x04 yang belum pernah kita
 *    sentuh. Pada beberapa revisi register ini menyimpan jumlah byte
 *    transaksi; kalau dibiarkan 0, perintah tulis bisa diterima (DONE)
 *    tapi tidak mengirim data apa pun - persis gejala kita.
 *
 * Fungsi ini menulis CONFIG lebih dulu (kalau Cfg != 0xFFFFFFFF), lalu
 * WDATA0, lalu CMD.
 */
NTSTATUS
TissotSpmiWrite8Full(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ UCHAR Value,
                     _In_ ULONG Opc, _In_ ULONG EeTerm, _In_ ULONG Cfg,
                     _Out_ PULONG FinalStatus)
{
    ULONG    offset;
    ULONG    cmd;
    ULONG    status = 0;
    ULONG    i;
    ULONG    apid;
    NTSTATUS st;

    *FinalStatus = 0;

    st = TissotSpmiApidFor(S, S->TargetSid, Addr, &apid);
    if (!NT_SUCCESS(st)) {
        return st;
    }

    offset = 0x8000UL * apid + 0x1000UL * EeTerm;

    /* bersihkan DONE yang mungkin tersisa */
    status = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_STATUS));
    if (status & SPMI_ARB_STATUS_DONE) {
        WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_STATUS),
                             SPMI_ARB_STATUS_DONE);
    }
    KeStallExecutionProcessor(50);

    /* CONFIG dulu, kalau diminta */
    if (Cfg != 0xFFFFFFFF) {
        WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + 0x04), Cfg);
    }

    cmd = ((ULONG)Opc << 27) | (((ULONG)Addr & 0xFF) << 4);

    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_WDATA0), (ULONG)Value);
    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_CMD), cmd);

    for (i = 0; i < 400; i++) {
        status = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offset + SPMI_ARB_STATUS));
        if (status & SPMI_ARB_STATUS_DONE) {
            break;
        }
        KeStallExecutionProcessor(50);
    }

    S->LastStatus = status;
    *FinalStatus = status;

    if (!(status & SPMI_ARB_STATUS_DONE)) {
        return STATUS_TIMEOUT;
    }
    if (status & SPMI_STATUS_ERR_MASK) {
        S->ErrorCount++;
        return STATUS_IO_DEVICE_ERROR;
    }

    return STATUS_SUCCESS;
}

/*
 * Tulis mentah dengan BASE dan STRIDE yang bisa dipilih.
 *
 * Semua percobaan tulis sejauh ini memakai:
 *   base = chnls (0x02400000), offset = 0x8000 * apid
 * dan tidak satu pun mengubah register - sementara BACA dengan
 * base = obsrvr (0x02C00000), offset = 0x8000 * apid berhasil sempurna
 * (Manufacturer ID 0x51 terbaca di dua SID).
 *
 * Asimetri itu belum pernah diuji dari sisi tulis. Mungkin:
 *   - tulis harus lewat obsrvr (bukan chnls)
 *   - stride-nya bukan 0x8000
 *
 * Karena itu fungsi ini menerima base dan stride eksplisit, supaya keempat
 * kombinasi bisa dibandingkan langsung di perangkat.
 *
 * StrideMode: 0 = 0x8000 * apid (seperti baca), 1 = 0x1000 * apid
 */
NTSTATUS
TissotSpmiWrite8Raw(_Inout_ PTISSOT_SPMI S, _In_ ULONG Addr, _In_ UCHAR Value,
                    _In_ ULONG Opc, _In_ BOOLEAN UseObsrvr, _In_ ULONG StrideMode,
                    _Out_ PULONG FinalStatus)
{
    ULONG    offset;
    ULONG    cmd;
    ULONG    status = 0;
    ULONG    i;
    ULONG    apid;
    PUCHAR   base;
    NTSTATUS st;

    *FinalStatus = 0;

    st = TissotSpmiApidFor(S, S->TargetSid, Addr, &apid);
    if (!NT_SUCCESS(st)) {
        return st;
    }

    base   = UseObsrvr ? (PUCHAR)S->Obsrvr : (PUCHAR)S->Chnls;
    offset = (StrideMode == 0) ? (0x8000UL * apid) : (0x1000UL * apid);

    status = READ_REGISTER_ULONG((PULONG)(base + offset + SPMI_ARB_STATUS));
    if (status & SPMI_ARB_STATUS_DONE) {
        WRITE_REGISTER_ULONG((PULONG)(base + offset + SPMI_ARB_STATUS),
                             SPMI_ARB_STATUS_DONE);
    }
    KeStallExecutionProcessor(50);

    cmd = ((ULONG)Opc << 27) | (((ULONG)Addr & 0xFF) << 4);

    WRITE_REGISTER_ULONG((PULONG)(base + offset + SPMI_ARB_WDATA0), (ULONG)Value);
    WRITE_REGISTER_ULONG((PULONG)(base + offset + SPMI_ARB_CMD), cmd);

    for (i = 0; i < 200; i++) {
        status = READ_REGISTER_ULONG((PULONG)(base + offset + SPMI_ARB_STATUS));
        if (status & SPMI_ARB_STATUS_DONE) {
            break;
        }
        KeStallExecutionProcessor(50);
    }

    *FinalStatus = status;
    return (status & SPMI_ARB_STATUS_DONE) ? STATUS_SUCCESS : STATUS_TIMEOUT;
}

/*
 * UJI PALING DASAR: apakah window chnls bisa ditulis sama sekali?
 *
 * Semua percobaan tulis sejauh ini tidak pernah mengubah satu register pun,
 * padahal BACA (lewat obsrvr) selalu berhasil sempurna.
 *
 * Sebelum menyalahkan encoding perintah, protokol, atau PMIC, kita harus
 * memastikan dulu bahwa tulis MMIO ke window chnls benar-benar mendarat di
 * register. Caranya: tulis nilai penanda ke WDATA0 lalu baca balik dari
 * alamat yang sama.
 *
 *   WdRb == nilai yang ditulis  -> MMIO tulis BEKERJA, masalah di perintah
 *   WdRb == 0x00                -> MMIO tulis tidak mendarat sama sekali
 *
 * Ini juga menguji dua kemungkinan offset channel:
 *   mode 0 : 0x8000 * apid  (dipakai selama ini)
 *   mode 1 : 0x1000 * apid
 */
VOID
TissotSpmiProbeWritable(_Inout_ PTISSOT_SPMI S)
{
    ULONG  apid = 0;
    ULONG  offA, offB;
    ULONG  before, after;
    ULONG  mark = 0x5A5A5A5A;

    if (!NT_SUCCESS(TissotSpmiApidFor(S, 2, 0x1000, &apid))) {
        return;
    }

    offA = 0x8000UL * apid;
    offB = 0x1000UL * apid;

    /* --- mode 0 --- */
    before = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offA + SPMI_ARB_WDATA0));
    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offA + SPMI_ARB_WDATA0), mark);
    after  = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offA + SPMI_ARB_WDATA0));
    S->ProbeBefore0 = before;
    S->ProbeAfter0  = after;

    /* --- mode 1 --- */
    before = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offB + SPMI_ARB_WDATA0));
    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offB + SPMI_ARB_WDATA0), mark);
    after  = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offB + SPMI_ARB_WDATA0));
    S->ProbeBefore1 = before;
    S->ProbeAfter1  = after;

    /* --- status di kedua offset, sebelum dan sesudah W1C --- */
    S->StatusA0 = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offA + SPMI_ARB_STATUS));
    WRITE_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offA + SPMI_ARB_STATUS), 0xF);
    S->StatusA1 = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offA + SPMI_ARB_STATUS));

    S->StatusB0 = READ_REGISTER_ULONG((PULONG)((PUCHAR)S->Chnls + offB + SPMI_ARB_STATUS));
}
