#!/usr/bin/env python3
"""Add parted + an `msc` helper to the OrangeFox tissot ramdisk.

The stock OrangeFox image has mass_storage support in its recovery binary,
but no `msc` shell command and no parted.  This script repacks the ramdisk
with:
  /sbin/parted  - static ARM parted (from the 4ntonoff guide)
  /sbin/msc     - binds the eMMC as a USB mass-storage LUN

Output is a new boot image; the original is never modified.
"""
import gzip
import os
import struct

SRC = r"C:/Users/Administrator/Downloads/OrangeFox-R12.0-Enchanted-tissot.img"
PARTED = r"C:/Users/Administrator/Desktop/tissot-uefi-backup/04-woa/tools/parted"
OUT = r"C:/Users/Administrator/Downloads/OrangeFox-R12.0-Enchanted-tissot-msc.img"

MSC = b"""#!/system/bin/sh
# Expose the whole eMMC as a USB mass-storage device, keeping ADB alive
# on f1 so the host can still be diagnosed.
#
# Two traps in the stock recovery:
#   1. init.recovery.usb.rc never removes the old f1 symlink, so a
#      `mass_storage` link to f1 fails and the UDC keeps exposing ADB.
#   2. configfs unbinds with an EMPTY string, not with "none".
# Do NOT touch sys.usb.config: setting it to none kills ffs.adb before
# we can re-link it, and adb disappears without a working mass-storage LUN.
mkdir -p /data
mount /dev/block/by-name/userdata /data 2>/dev/null
exec >/data/msc.log 2>&1
set -x
echo -n "" > /config/usb_gadget/g1/UDC
rm -f /config/usb_gadget/g1/configs/b.1/f1
rm -f /config/usb_gadget/g1/configs/b.1/f2
echo 0x05C6 > /config/usb_gadget/g1/idVendor
echo 0x9015 > /config/usb_gadget/g1/idProduct
echo "adb_msc" > /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration
echo 0 > /config/usb_gadget/g1/functions/mass_storage.0/lun.0/cdrom
echo 1 > /config/usb_gadget/g1/functions/mass_storage.0/lun.0/removable
echo 0 > /config/usb_gadget/g1/functions/mass_storage.0/lun.0/ro
echo /dev/block/mmcblk0 > /config/usb_gadget/g1/functions/mass_storage.0/lun.0/file
ln -s /config/usb_gadget/g1/functions/ffs.adb /config/usb_gadget/g1/configs/b.1/f1
ln -s /config/usb_gadget/g1/functions/mass_storage.0 /config/usb_gadget/g1/configs/b.1/f2
echo 7000000.dwc3 > /config/usb_gadget/g1/UDC
sleep 1
echo "UDC=$(cat /config/usb_gadget/g1/UDC)"
echo "LUN=$(cat /config/usb_gadget/g1/functions/mass_storage.0/lun.0/file)"
"""


def parse_cpio(d):
    entries = []
    i = 0
    while i + 110 <= len(d):
        if d[i:i + 6] not in (b"070701", b"070702"):
            break
        f = lambda o: int(d[i + o:i + o + 8], 16)
        ino, mode, uid, gid, nlink, mtime = f(6), f(14), f(22), f(30), f(38), f(46)
        size, nlen = f(54), f(94)
        name = d[i + 110:i + 110 + nlen - 1].decode("utf-8", "replace")
        pad = (4 - ((110 + nlen) % 4)) % 4
        data = d[i + 110 + nlen + pad:i + 110 + nlen + pad + size]
        entries.append(dict(ino=ino, mode=mode, uid=uid, gid=gid, nlink=nlink,
                            mtime=mtime, name=name, data=data))
        i += 110 + nlen + pad + ((size + 3) // 4) * 4
    return entries


def emit_cpio(entries):
    out = bytearray()
    for e in entries:
        name = e["name"].encode() + b"\0"
        hdr = b"070701"
        hdr += b"%08X" % e["ino"]
        hdr += b"%08X" % e["mode"]
        hdr += b"%08X" % e["uid"]
        hdr += b"%08X" % e["gid"]
        hdr += b"%08X" % e["nlink"]
        hdr += b"%08X" % e["mtime"]
        hdr += b"%08X" % len(e["data"])
        hdr += b"%08X" % 0  # devmajor
        hdr += b"%08X" % 0  # devminor
        hdr += b"%08X" % 0  # rdevmajor
        hdr += b"%08X" % 0  # rdevminor
        hdr += b"%08X" % len(name)
        hdr += b"%08X" % 0  # check
        out += hdr + name
        out += b"\0" * ((4 - (len(out) % 4)) % 4)
        out += e["data"]
        out += b"\0" * ((4 - (len(out) % 4)) % 4)
    # trailer
    tr = b"TRAILER!!!\0"
    out += b"070701" + b"%08X" % 0 + b"%08X" % 0 + b"%08X" % 0 + b"%08X" % 0
    out += b"%08X" % 1 + b"%08X" % 0 + b"%08X" % 0
    out += b"%08X" % 0 + b"%08X" % 0 + b"%08X" % 0 + b"%08X" % 0
    out += b"%08X" % len(tr) + b"%08X" % 0
    out += tr
    out += b"\0" * ((4 - (len(out) % 4)) % 4)
    return bytes(out)


def main():
    img = open(SRC, "rb").read()
    u = lambda o: struct.unpack_from("<I", img, o)[0]
    kernel_size, ramdisk_size, page = u(8), u(16), u(36)
    if img[:8] != b"ANDROID!" or u(1628) != 0:
        raise SystemExit("not an Android boot v0 image")

    rd_start = ((kernel_size + page - 1) // page) * page + page
    ramdisk = gzip.decompress(img[rd_start:rd_start + ramdisk_size])
    entries = parse_cpio(ramdisk)
    print("parsed", len(entries), "entries")

    names = {e["name"] for e in entries}
    for required in ("sbin", "sbin/msc", "sbin/parted"):
        if required in names and required != "sbin":
            entries = [e for e in entries if e["name"] != required]

    max_ino = max(e["ino"] for e in entries)
    for name, data, mode in (
        ("sbin/parted", open(PARTED, "rb").read(), 0o100755),
        ("sbin/msc", MSC, 0o100755),
    ):
        max_ino += 1
        entries.append(dict(ino=max_ino, mode=mode, uid=0, gid=0, nlink=1,
                            mtime=0, name=name, data=data))

    new_rd = emit_cpio(entries)
    gz = gzip.compress(new_rd, 9)
    print("new ramdisk", len(new_rd), "gzip", len(gz))

    out = bytearray(img[:page])
    out += img[page:page + kernel_size]
    out += b"\0" * ((page - (len(out) % page)) % page)
    out += gz
    out += b"\0" * ((page - (len(out) % page)) % page)
    struct.pack_into("<I", out, 16, len(gz))

    open(OUT, "wb").write(out)
    print("wrote", OUT, len(out), "bytes")


if __name__ == "__main__":
    main()
