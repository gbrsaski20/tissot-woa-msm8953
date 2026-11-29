#!/usr/bin/env python3
"""Independent structural verification of a keyfix51 image (no reliance on the builder)."""
import hashlib, lzma, struct, sys, uuid, zlib

FV_IMAGE_GUID = "9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
DRV_GUID = "b7a41e2c-5d93-4c18-9f06-3a8e2d7c1b50"
ok = True


def chk(c, msg):
    global ok
    print(("PASS " if c else "FAIL ") + msg)
    ok &= bool(c)


def find_fv(d, start=0):
    return d.find(b"_FVH", start) - 0x28


def iter_ffs(d, b, l):
    p = b + struct.unpack_from("<H", d, b + 0x30)[0]
    e = b + l
    while p + 24 <= e:
        n = d[p:p + 16]; t = d[p + 18]; s = struct.unpack_from("<I", d, p + 20)[0] & 0xFFFFFF
        if s < 24 or p + s > e:
            return
        if not (n == b"\xff" * 16 and t == 0xFF):
            yield p, str(uuid.UUID(bytes_le=bytes(n))), t, s
        p = (p + s + 7) & ~7


def fv_ok(d, b, l, name):
    hl = struct.unpack_from("<H", d, b + 0x30)[0]
    t = sum(struct.unpack_from("<H", d, b + i)[0] for i in range(0, hl, 2))
    chk((t & 0xFFFF) == 0, f"{name}: FV header checksum")
    chk(struct.unpack_from("<Q", d, b + 0x20)[0] == l, f"{name}: FvLength == {l:#x}")
    ents = list(iter_ffs(d, b, l))
    bad = [g for p, g, ty, s in ents
           if (sum(d[p:p + 24]) - d[p + 23] - d[p + 17]) & 255]
    chk(not bad, f"{name}: {len(ents)} FFS header checksums")
    last = ents[-1]
    lend = (last[0] + last[3] + 7) & ~7
    tail = bytes(d[lend:min(b + l, len(d))])
    chk(lend <= b + l, f"{name}: last file inside FV")
    chk(tail.strip(b"\xff") == b"", f"{name}: {len(tail)} B free space after last file is all 0xFF")
    return ents


raw = open(sys.argv[1], "rb").read()
chk(raw[:8] == b"ANDROID!", "android header magic")
page = struct.unpack_from("<I", raw, 36)[0]
ks = struct.unpack_from("<I", raw, 8)[0]
rs = struct.unpack_from("<I", raw, 16)[0]
chk(len(raw) % page == 0, "image page aligned")
z = zlib.decompressobj(31)
payload = z.decompress(raw[page:page + ks]) + z.flush()
chk(len(payload) == 0x2000090, "payload length 0x2000090")
chk(len(z.unused_data) == 269968, "DTB trailer intact (269968 B)")

fd = bytearray(payload[0x90:0x90 + 0x2000000])
cb = find_fv(fd); cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]
ce = fv_ok(fd, cb, cl, "compact")

lz = None
for o, g, t, s in ce:
    if g == FV_IMAGE_GUID:
        body = o + 24
        sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
        lz = (body + 24, sec - 0x18)
lstart, budget = lz
usize = struct.unpack_from("<Q", fd, lstart + 5)[0]
fv = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE)
               .decompress(bytes(fd[lstart:lstart + budget]), max_length=usize))
chk(len(fv) == usize, f"LZMA decodes to declared size {usize:#x}")
mb = find_fv(fv); ml = struct.unpack_from("<Q", fv, mb + 0x20)[0]
chk(ml == len(fv), "FvMain FvLength == buffer")
ents = fv_ok(fv, mb, ml, "FvMain")

drv = [e for e in ents if e[1] == DRV_GUID]
chk(len(drv) == 1, "exactly one TissotEmmcDxe")
p, g, t, s = drv[0]
chk(t == 0x07, "TissotEmmcDxe FFS type = DXE_DRIVER")
body = p + 24
kinds = []
pe = None
ui = None
while body < p + s:
    n = struct.unpack_from("<I", fv, body)[0] & 0xFFFFFF
    kind = fv[body + 3]
    kinds.append(hex(kind))
    data = bytes(fv[body + 4:body + n])
    if kind == 0x10:
        pe = data
    if kind == 0x15:
        ui = data.decode("utf-16-le").rstrip("\x00")
    body += (n + 3) & ~3
chk(set(kinds) == {"0x13", "0x10", "0x15"}, f"sections {kinds}")
chk(ui == "TissotEmmcDxe", f"UI name {ui!r}")
built = bytearray(open(sys.argv[2], "rb").read())
boff = struct.unpack_from("<I", built, 0x3C)[0]
struct.pack_into("<H", built, boff + 24 + 70, 0)      # builder zeroes DllCharacteristics, as GenFw does
peoff = struct.unpack_from("<I", pe, 0x3C)[0]
chk(pe == bytes(built), "embedded PE == built PE (DllCharacteristics=0)")
chk(struct.unpack_from("<H", pe, peoff + 4)[0] == 0xAA64, "PE machine AA64")
chk(struct.unpack_from("<H", pe, peoff + 24 + 70)[0] == 0, "DllCharacteristics == 0")
sub = struct.unpack_from("<H", pe, peoff + 24 + 68)[0]
chk(sub == 0x0B, f"subsystem EFI_BOOT_SERVICE_DRIVER ({sub:#x})")
chk(any(e[1] == "a1b2c3d4-1111-2222-3333-444455556666" for e in ents), "startup.nsh present")
for dead in ("8e325979-3fe1-4927-aae2-8f5c4bd2af0d", "2145f72f-e6f1-4440-a828-59dc9aab5f89",
             "9f2c1b6d-4a85-4e31-9d77-0c1f2a3b4e55"):
    chk(all(e[1] != dead for e in ents), f"dead driver {dead[:8]} absent")
print("\nRESULT:", "ALL CHECKS PASSED" if ok else "FAILURES PRESENT")
print("sha256", hashlib.sha256(raw).hexdigest())
