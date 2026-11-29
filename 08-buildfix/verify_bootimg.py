import hashlib, struct, zlib

base = "C:/Users/Administrator/WorkBuddy AI/2026-11-25-21-51-48/tissot-uefi/work/edk2-msm/"
img = base + "boot-tissot.img"
kernel_file = base + "workspace/uefi-tissot-kernel"
fd_path = base + "workspace/Build/tissot/DEBUG_CLANG38/FV/MSM8953_UEFI.fd"
bs_path = base + "workspace/Build/tissot/DEBUG_CLANG38/FV/MSM8953_UEFI.fd-bootshim"

d = open(img, "rb").read()
kernel = d[2048:2048 + struct.unpack_from("<I", d, 8)[0]]
print("kernel_size      :", len(kernel))

kf = open(kernel_file, "rb").read()
print("kernel file size :", len(kf), "same as bootimg kernel:", kf == kernel)

dec = zlib.decompressobj(16 + zlib.MAX_WBITS)
raw = dec.decompress(kernel) + dec.flush()
print("gz payload len   :", hex(len(raw)))
print("gz payload tail  :", len(dec.unused_data), "bytes left")

fd = open(fd_path, "rb").read()
bs = open(bs_path, "rb").read()
print("fd len           :", hex(len(fd)))
print("bootshim file len:", hex(len(bs)))

# BootShim prepends a small header, so the FD sits at a fixed offset.
off = len(raw) - len(fd)
print("fd offset in gz  :", hex(off))
print("FD MATCH         :", raw[off:] == fd)
print("payload==fd-bootshim:", raw == bs)

if dec.unused_data:
    tail = dec.unused_data
    print("tail magic       :", tail[:8].hex())
    print("tail ascii       :", tail[:16])
