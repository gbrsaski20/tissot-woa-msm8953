#!/usr/bin/env python3
"""Extract named files from the ramdisk of an Android boot.img.

Usage: extract_bootimg_file.py BOOTIMG OUTDIR NAME [NAME ...]
"""

import gzip
import os
import struct
import sys


def align(value, page):
    return (value + page - 1) // page * page


def read_boot_image(path):
    with open(path, "rb") as handle:
        head = handle.read(4096)
    if head[:8] != b"ANDROID!":
        raise ValueError("not an Android boot image")
    words = struct.unpack_from("<8I", head, 8)
    kernel_size, _kernel_addr, ramdisk_size, _ramdisk_addr = words[:4]
    plausible = {512, 1024, 2048, 4096, 8192, 16384, 32768, 65536}
    if words[7] in plausible:
        page = words[7]
    elif words[6] in plausible:
        page = words[6]
    else:
        raise ValueError("cannot determine page size: %d / %d" % (words[6], words[7]))
    ramdisk_offset = page + align(kernel_size, page)
    with open(path, "rb") as handle:
        handle.seek(ramdisk_offset)
        blob = handle.read(ramdisk_size)
    if blob[:2] == b"\x1f\x8b":
        blob = gzip.decompress(blob)
    return blob


def cpio_entries(blob):
    pos = 0
    while pos + 110 <= len(blob):
        if blob[pos:pos + 6] != b"070701":
            break
        raw = blob[pos + 6:pos + 110].decode("ascii")
        fields = [raw[i:i + 8] for i in range(0, 104, 8)]
        if len(fields) != 13:
            break
        name_size = int(fields[11], 16)
        file_size = int(fields[6], 16)
        name_start = pos + 110
        data_start = align(name_start + name_size, 4)
        name = blob[name_start:name_start + name_size - 1].decode("utf-8", "replace")
        yield name, blob[data_start:data_start + file_size]
        pos = align(data_start + file_size, 4)
        if name == "TRAILER!!!":
            break


def main():
    image, outdir, *names = sys.argv[1:]
    blob = read_boot_image(image)
    wanted = set(names)
    found = set()
    os.makedirs(outdir, exist_ok=True)
    for name, data in cpio_entries(blob):
        base = name.lstrip("./")
        if base not in wanted:
            continue
        target = os.path.join(outdir, os.path.basename(base))
        with open(target, "wb") as handle:
            handle.write(data)
        os.chmod(target, 0o755 if data[:4] == b"\x7fELF" else 0o644)
        found.add(base)
        print("%s -> %s (%d bytes)" % (base, target, len(data)))
    missing = wanted - found
    if missing:
        print("NOT FOUND: %s" % ", ".join(sorted(missing)), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
