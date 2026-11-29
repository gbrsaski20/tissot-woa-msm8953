import lzma
import struct
import uuid

FV_DIR = ("C:/Users/Administrator/WorkBuddy AI/2026-11-25-21-51-48/tissot-uefi/"
          "work/edk2-msm/workspace/Build/tissot/DEBUG_CLANG38/FV/")
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"

DRIVERS = {
    "TissotKeyDxe": "8f6b2d41-0c7e-4a35-9d18-5f2a6b1c0e77",
    "TissotSdccDxe": "9f2c1b6d-4a85-4e31-9d77-0c1f2a3b4e55",
    "NonDiscoverablePciDeviceDxe": "71fd84cd-353b-464d-b7a4-6ea7b96995cb",
    "SdMmcPciHcDxe": "8e325979-3fe1-4927-aae2-8f5c4bd2af0d",
    "EmmcDxe": "2145f72f-e6f1-4440-a828-59dc9aab5f89",
}


def guid_le(g):
    return uuid.UUID(g).bytes_le


def iter_ffs(data, fv_off):
    hdr_len = struct.unpack_from("<H", data, fv_off + 0x30)[0]
    fv_len = struct.unpack_from("<Q", data, fv_off + 0x20)[0]
    p = fv_off + hdr_len
    end = fv_off + fv_len
    while p + 24 <= end:
        name = data[p:p + 16]
        ftype = data[p + 18]
        size = struct.unpack_from("<I", data, p + 20)[0] & 0xFFFFFF
        if size < 24 or p + size > end:
            return
        if not (name == b"\xff" * 16 and ftype == 0xFF):
            yield p, name, ftype, size
        p += size
        p = (p + 7) & ~7


fd = open(FV_DIR + "MSM8953_UEFI.fd", "rb").read()
fvm = open(FV_DIR + "FVMAIN.Fv", "rb").read()

# 1. every driver GUID must exist inside the real (uncompressed) FvMain
print("== drivers present in FVMAIN.Fv ==")
for name, g in DRIVERS.items():
    print(f"  {name:30s} {fvm.find(guid_le(g)) != -1}")

# 2. the FD's LZMA section must decompress to exactly FVMAIN.Fv
print("== compressed payload ==")
blob = None
for off, name, ftype, size in iter_ffs(fd, 0):
    if str(uuid.UUID(bytes_le=bytes(name))).lower() == "9e21fd93-9c72-4c15-8c4b-e77f1db2d792":
        body = off + 24
        sec_size = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
        sec_type = fd[body + 3]
        if sec_type == 0x02 and sec_size >= 24:
            g = str(uuid.UUID(bytes_le=fd[body + 4:body + 20])).lower()
            print("  guided section guid:", g)
            if g == LZMA_GUID:
                blob = body + 24
        break

if blob is None:
    print("  LZMA section NOT found")
else:
    props = fd[blob:blob + 5]
    usize = struct.unpack_from("<Q", fd, blob + 5)[0]
    print("  lzma props:", props.hex(), "declared size:", hex(usize))
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
    out = dec.decompress(fd[blob:blob + usize + 5], max_length=usize)
    print("  decompressed:", hex(len(out)))
    print("  equals FVMAIN.Fv:", out == fvm)
