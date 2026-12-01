param(
    [Parameter(Mandatory = $true)][string]$Evtx,
    [string]$Since = "2026-11-29 21:28",
    [int]$KeepLast = 3000,
    [int]$MaxScan = 200000,
    [string]$OutFile = ""
)

# Membaca System.evtx hasil salinan read-only dari partisi Windows.
# Tidak menyentuh registry, tidak memakai reg.exe.
#
# Kenapa tidak pakai Get-WinEvent: pada hive/evtx tertentu Get-WinEvent gagal
# dengan "The description string for parameter reference (%1) could not be
# found". EventLogQuery + PathType::FilePath membaca record mentah dan hanya
# gagal saat merender pesan, sehingga masih bisa dipakai.

$ErrorActionPreference = "Stop"

if (-not (Test-Path -LiteralPath $Evtx)) {
    throw "evtx tidak ditemukan: $Evtx"
}

$since = [datetime]::Parse($Since)
Write-Host "File   : $Evtx"
Write-Host "Cutoff : $since"
Write-Host ""

$queue = New-Object System.Collections.Generic.Queue[object]
$scanned = 0
$fmtFail = 0

try {
    $q = New-Object System.Diagnostics.Eventing.Reader.EventLogQuery(
        $Evtx, [System.Diagnostics.Eventing.Reader.PathType]::FilePath)
    $q.TolerateQueryErrors = $true
    $r = New-Object System.Diagnostics.Eventing.Reader.EventLogReader($q)

    while ($scanned -lt $MaxScan) {
        $e = $r.ReadEvent()
        if ($null -eq $e) { break }
        $scanned++

        $msg = ""
        try { $msg = $e.FormatDescription() } catch { $fmtFail++; $msg = "" }
        if (-not $msg) { $msg = "(pesan tidak tersedia)" }

        $rec = [pscustomobject]@{
            TimeCreated = $e.TimeCreated
            Id          = $e.Id
            Provider    = $e.ProviderName
            Level       = $e.LevelDisplayName
            Message     = $msg
        }
        $e.Dispose()

        $queue.Enqueue($rec)
        while ($queue.Count -gt $KeepLast) { [void]$queue.Dequeue() }
    }
    $r.Dispose()
}
catch {
    Write-Host "GAGAL membaca evtx: $($_.Exception.Message)"
    Write-Host "Kalau file korup/terpotong, salin ulang dengan mount -o ro,norecover."
    exit 2
}

$all = @($queue)
Write-Host ("Record discan        : {0}" -f $scanned)
Write-Host ("Pesan gagal dirender : {0}" -f $fmtFail)
if ($all.Count -gt 0) {
    Write-Host ("Rentang tersimpan    : {0} .. {1}" -f $all[0].TimeCreated, $all[-1].TimeCreated)
}
Write-Host ""

$inWindow = @($all | Where-Object { $_.TimeCreated -ge $since })

if ($inWindow.Count -eq 0) {
    Write-Host "TIDAK ADA event setelah cutoff."
    Write-Host "Artinya TIDAK INFORMATIF (event log di-flush berkala),"
    Write-Host "BUKAN bukti bahwa tidak ada driver yang start."
    exit 0
}

Write-Host ("=" * 78)
Write-Host ("SEMUA EVENT DALAM JENDELA ({0})" -f $inWindow.Count)
Write-Host ("=" * 78)
$inWindow |
    Select-Object TimeCreated, Id, Provider, Level,
        @{ n = "Pesan"; e = { ($_.Message -split "`r?`n")[0] } } |
    Format-Table -AutoSize -Wrap

$patterns = @(
    @{ Name = "TSC1 (FTTS8719)";   Rx = "FTTS8719|FTTS0000" },
    @{ Name = "IC13 (QCOM0220)";   Rx = "QCOM0220|QCOM0000" },
    @{ Name = "FocalTechTouch";    Rx = "FocalTechTouch" },
    @{ Name = "qci2c / qcgpio";    Rx = "qci2c|qcgpio|SpbCx|GPIOClx" },
    @{ Name = "I2C / SPB";         Rx = "I2C|SPB|Serial Bus" },
    @{ Name = "BugCheck";          Rx = "BugCheck|0x0000|dump" }
)

Write-Host ""
Write-Host ("=" * 78)
Write-Host "YANG MENYEBUT DEVICE / SERVICE TERKAIT"
Write-Host ("=" * 78)
foreach ($p in $patterns) {
    $hits = @($inWindow | Where-Object { $_.Message -match $p.Rx })
    Write-Host ("{0,-22} {1} event" -f $p.Name, $hits.Count)
    foreach ($h in ($hits | Select-Object -First 8)) {
        Write-Host ("   {0}  id={1}  {2}" -f $h.TimeCreated, $h.Id, $h.Provider)
        Write-Host ("      " + (($h.Message -split "`r?`n")[0]))
    }
}

Write-Host ""
Write-Host ("=" * 78)
Write-Host "KERNEL-PNP"
Write-Host ("=" * 78)
$pnp = @($inWindow | Where-Object { $_.Provider -match "Kernel-PnP|^PnP$" })
Write-Host ("jumlah: {0}" -f $pnp.Count)
foreach ($h in ($pnp | Select-Object -First 40)) {
    Write-Host ("{0}  id={1}  {2}" -f $h.TimeCreated, $h.Id, (($h.Message -split "`r?`n")[0]))
}

Write-Host ""
Write-Host ("=" * 78)
Write-Host "SERVICE CONTROL MANAGER"
Write-Host ("=" * 78)
$scm = @($inWindow | Where-Object { $_.Provider -match "Service Control Manager" })
Write-Host ("jumlah: {0}" -f $scm.Count)
foreach ($h in ($scm | Select-Object -First 40)) {
    Write-Host ("{0}  id={1}  {2}" -f $h.TimeCreated, $h.Id, (($h.Message -split "`r?`n")[0]))
}

if ($OutFile -ne "") {
    $inWindow | Export-Csv -LiteralPath $OutFile -NoTypeInformation -Encoding UTF8
    Write-Host ""
    Write-Host "Disimpan: $OutFile"
}

Write-Host ""
Write-Host ("=" * 78)
Write-Host "CARA BACA"
Write-Host ("=" * 78)
Write-Host "Event terakhir jauh sebelum hang   -> kernel berhenti cepat, tidak informatif"
Write-Host "Ada Kernel-PnP untuk FTTS8719      -> TSC1 sempat diproses PnP"
Write-Host "SCM menyebut qci2c/FocalTechTouch  -> driver sempat start sebelum macet"
Write-Host "Tidak ada apa pun setelah cutoff   -> anggap kosong, bukan bukti negatif"
