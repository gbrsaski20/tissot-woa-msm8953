#!/usr/bin/env python3
"""Dissect an Android boot.img UEFI payload: DTB, FV, selected FFS sections."""
import argparse
import hashlib
import struct
import sys
import uuid

sys.path.insert(0, r"C:\Users\Administrator\Desktop\tissot-uefi-backup\02-scripts")
import patch_dsdt_qcom24bf as p


def sections(d, off, end):
    out = []
    while off + 4 <= end:
        sz = struct.unpack_from("<I", d, off)[0] & 0xFFFFFF
        if sz < 4 or off + sz > end:
            break
        out.append((off, sz, d[off + 3], bytes(d[off + 4:off + sz])))
        off = (off + sz + 3) & ~3
    return out


def guid_at(b, o):
    return str(uuid.UUID(bytes_le=bytes(b[o:o + 16])))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("img")
    a = ap.parse_args()
    raw = bytearray(open(a.img, "rb").read())
    page = struct.unpack_from("<I", raw, 36)[0]
    ksize = struct.unpack_from("<I", raw, 8)[0]
    rsize = struct.unpack_from("<I", raw, 16)[0]
    print("page", hex(page), "kernel", hex(ksize), "ramdisk", hex(rsize))
    k = bytes(raw[page:page + ksize])
    # gzip FD + DTB trailer
    import zlib
    z = zlib.decompressobj(31)
    pl = z.decompress(k) + z.flush()
    dt = z.unused_data
    print("payload", hex(len(pl)), "dtb", len(dt), "sha256", hashlib.sha256(dt).hexdigest())
    print("dtb magic", dt[:4].hex(), "totalsize", struct.unpack_from(">I", dt, 4)[0] if len(dt) > 8 else None)
    open(a.img + ".dtb", "wb").write(dt)
    if len(pl) < 0x90:
        return
    fd = bytearray(pl[0x90:0x90 + 0x2000000]) if len(pl) >= 0x90 + 0x2000000 else bytearray(pl[0x90:])
    cb = fvh = p.fvh(fd)
    cl = struct.unpack_from("<Q", fd, cb + 0x20)[0]
    print("FD len", hex(cl), "FV count", len(list(p.iter_ffs(fd, cb, cl))))
    # find inner LZMA FV like the tissue image
    for o, g, t, s in p.iter_ffs(fd, cb, cl):
        if g == p.FV_IMAGE_GUID:
            body = o + 24
            sec = struct.unpack_from("<I", fd, body)[0] & 0xFFFFFF
            print("FV_IMAGE FFS", hex(o), hex(s), "section", hex(sec))
            start = body + 24
            budget = sec - 0x18
            usize = struct.unpack_from("<Q", fd, start + 5)[0]
            fv = bytearray(p.lzma.LZMADecompressor(format=p.lzma.FORMAT_ALONE)
                           .decompress(bytes(fd[start:start + budget]), max_length=usize))
            mb = p.fvh(fv)
            ml = struct.unpack_from("<Q", fv, mb + 0x20)[0]
            print("inner FV len", hex(ml))
            for fo, fg, ft, fs in p.iter_ffs(fv, mb, ml):
                name = ""
                for so, ss, st, sb in sections(fv, fo + 24, fo + fs):
                    if st == 0x15:
                        name = sb.decode("utf-16le", "replace").rstrip("\x00")
                        break
                if name in ("ResetSystemRuntimeDxe", "RealTimeClock", "PmicDxe", "SPMI", "DALSys",
                            "ClockDxe", "ArmCpuDxe", "ArmGicDxe", "RuntimeDxe"):
                    print("\nFFS", name, hex(fo), hex(fs), "type", hex(ft), "guid", fg)
                    for so, ss, st, sb in sections(fv, fo + 24, fo + fs):
                        print("  sec", hex(so - fo - 24), "size", hex(ss), "type", hex(st),
                              "head", sb[:24].hex())
                        if st == 0x13:  # DXE_DEPEX
                            bb = sb
                            print("    DEPEX bytes:", bb.hex())
                            for i in range(0, len(bb) - 15, 16):
                                try:
                                    print("    GUID", guid_at(bb, i))
                                except Exception:
                                    pass
            break


if __name__ == "__main__":
    main()
