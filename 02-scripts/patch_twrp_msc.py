#!/usr/bin/env python3
"""Copy /sbin/msc from an OrangeFox boot.img into a TWRP boot.img ramdisk.

Keeps the original kernel, header, cmdline and DTB trailer byte-identical;
only the ramdisk is rebuilt with one extra cpio entry.
"""
import argparse, gzip, struct, sys


def align(v, a=4):
    return (v + a - 1) // a * a


def read_boot(path):
    raw = bytearray(open(path, "rb").read())
    assert raw[:8] == b"ANDROID!", "not a boot.img"
    page = struct.unpack_from("<I", raw, 36)[0]
    ks = struct.unpack_from("<I", raw, 8)[0]
    rs = struct.unpack_from("<I", raw, 16)[0]
    ko = page
    ro = page + align(ks, page)
    rend = ro + align(rs, page)
    return raw, page, ks, rs, bytes(raw[ko:ko + ks]), bytes(raw[ro:ro + rs]), bytes(raw[rend:])


def parse_cpio(blob):
    pos = 0
    out = []
    while pos + 110 <= len(blob) and blob[pos:pos + 6] == b"070701":
        h = blob[pos:pos + 110]
        n = int(h[94:102], 16)
        size = int(h[54:62], 16)
        mode = int(h[14:22], 16)
        name = blob[pos + 110:pos + 110 + n - 1].decode("utf8", "replace")
        dpos = align(pos + 110 + n)
        data = bytes(blob[dpos:dpos + size])
        out.append((name, mode, data))
        pos = dpos + align(size)
    return out, pos


def cpio_entry(name, mode, data):
    fields = [
        b"070701", b"00000000", format(mode, "08X").encode(),
        b"00000000", b"00000000", b"00000001", b"00000000",
        format(len(data), "08X").encode(),
        b"00000000", b"00000000", b"00000000", b"00000000",
        format(len(name) + 1, "08X").encode(), b"00000000",
    ]
    h = b"".join(fields)
    assert len(h) == 110
    blob = h + name.encode() + b"\0"
    blob += b"\0" * (align(len(blob)) - len(blob))
    blob += data
    blob += b"\0" * (align(len(blob)) - len(blob))
    return blob


def build_cpio(entries):
    out = bytearray()
    for name, mode, data in entries:
        out += cpio_entry(name, mode, data)
    out += cpio_entry("TRAILER!!!", 0, b"")
    while len(out) % 512:
        out += b"\0"
    return bytes(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("donor")
    ap.add_argument("target")
    ap.add_argument("out")
    a = ap.parse_args()

    _, _, _, _, _, donor_rd, _ = read_boot(a.donor)
    donor_cpio = gzip.decompress(donor_rd)
    ents, _ = parse_cpio(donor_cpio)
    msc = [e for e in ents if e[0] in ("/sbin/msc", "sbin/msc")]
    assert msc, "donor has no /sbin/msc"
    msc_entry = msc[0]
    print("donor /sbin/msc: mode %o, %d B" % (msc_entry[1], len(msc_entry[2])))
    # TWRP 3.3 has /sbin/sh but no /system/bin/sh; fix the shebang.
    data = msc_entry[2]
    assert data.startswith(b"#!/system/bin/sh\n")
    msc_entry = (msc_entry[0], msc_entry[1], b"#!/sbin/sh\n" + data[len("#!/system/bin/sh\n"):])
    print("shebang -> /sbin/sh")

    raw, page, ks, rs, kernel, target_rd, tail = read_boot(a.target)
    tc = gzip.decompress(target_rd)
    tents, tpos = parse_cpio(tc)
    print("target ramdisk: %d B, %d entries, last entry at %d" % (len(tc), len(tents), tpos))
    assert not any(e[0] in ("/sbin/msc", "sbin/msc") for e in tents), "already has msc"

    # insert msc just before TRAILER!!!
    idx = next((i for i, e in enumerate(tents) if e[0] == "TRAILER!!!"), len(tents))
    tents[idx:idx] = [("sbin/msc", msc_entry[1], msc_entry[2])]
    new_cpio = build_cpio(tents)
    new_rd = gzip.compress(new_cpio, 9, mtime=0)
    print("new ramdisk: cpio %d B, gzip %d B (old gzip %d B)" % (len(new_cpio), len(new_rd), rs))

    header = bytearray(raw[:page])
    struct.pack_into("<I", header, 16, len(new_rd))
    out = bytearray(header)
    out += kernel
    out += b"\0" * (align(len(kernel), page) - len(kernel))
    out += new_rd
    out += b"\0" * (align(len(new_rd), page) - len(new_rd))
    out += tail
    open(a.out, "wb").write(out)
    print("wrote", a.out, len(out))


if __name__ == "__main__":
    main()
