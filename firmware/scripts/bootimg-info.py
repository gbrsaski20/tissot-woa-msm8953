#!/usr/bin/env python3
"""Read-only Android boot.img header inspector.

Layout notes:
  v0: magic(8), kernel_size, kernel_addr, ramdisk_size, ramdisk_addr,
      second_size, tags_addr, page_size, name[16], cmdline[1024]
  v1+: an extra second_addr is inserted after second_size, then tags_addr,
      page_size, header_version, ...

There is no header_version field in v0, so the layout is detected by checking
which page-size candidate is a plausible power of two. If neither is plausible
the script refuses to guess.

Usage: python3 scripts/bootimg-info.py stock-boot.img [--json]
"""

import argparse
import json
import struct
import sys

PLAUSIBLE_PAGE_SIZES = {512, 1024, 2048, 4096, 8192, 16384, 32768, 65536}


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def parse(path):
    with open(path, "rb") as handle:
        head = handle.read(4096)

    if len(head) < 40 or head[:8] != b"ANDROID!":
        raise ValueError("not an Android boot image (bad magic or truncated header)")

    words = struct.unpack_from("<8I", head, 8)
    # mkbootimg.py writes second_addr/tags_addr/page_size/header_version even
    # when header_version is 0, so the header_version field cannot be used to
    # pick the layout. Detect by page size instead.
    # words[5] = second_addr (extended) or tags_addr (classic v0)
    # words[6] = tags_addr   (extended) or page_size  (classic v0)
    # words[7] = page_size   (extended) or name[0:4]  (classic v0)
    header_version = u32(head, 40)

    if words[7] in PLAUSIBLE_PAGE_SIZES:
        page_size = words[7]
        packed = u32(head, 44)
        os_version = packed >> 11
        patch = packed & 0x7FF
        os_major = os_version >> 14
        os_minor = (os_version >> 7) & 0x7F
        os_patch = os_version & 0x7F
        patch_year = (patch >> 4) + 2000
        patch_month = patch & 0xF
        fields = {
            "header_version_field": header_version,
            "kernel_size": words[0],
            "kernel_addr": words[1],
            "ramdisk_size": words[2],
            "ramdisk_addr": words[3],
            "second_size": words[4],
            "second_addr": words[5],
            "tags_addr": words[6],
            "board": head[48:64].split(b"\x00")[0].decode("ascii", "replace"),
            "os_version": "%d.%d.%d" % (os_major, os_minor, os_patch)
            if os_version else None,
            "os_patch_level": "%04d-%02d" % (patch_year, patch_month)
            if patch else None,
        }
    elif words[6] in PLAUSIBLE_PAGE_SIZES:
        header_version = 0
        page_size = words[6]
        fields = {
            "header_version_field": 0,
            "kernel_size": words[0],
            "kernel_addr": words[1],
            "ramdisk_size": words[2],
            "ramdisk_addr": words[3],
            "second_size": words[4],
            "second_addr": None,
            "tags_addr": words[5],
            "board": head[36:52].split(b"\x00")[0].decode("ascii", "replace"),
            "os_version": None,
            "os_patch_level": None,
        }
    else:
        raise ValueError(
            "cannot determine header layout: page-size candidates were "
            "0x%08x and 0x%08x" % (words[6], words[7])
        )

    version = header_version
    result = {"header_version": version, "page_size": page_size}
    result.update(fields)

    strings = []
    for chunk in head[:page_size].split(b"\x00"):
        try:
            text = chunk.decode("ascii")
        except UnicodeDecodeError:
            continue
        text = text.strip()
        if len(text) >= 8 and all(0x20 <= ord(c) < 0x7F for c in text):
            strings.append(text)

    cmdline = None
    for hint in ("androidboot.", "console=", "root=", "init="):
        for text in strings:
            if hint in text:
                cmdline = text
                break
        if cmdline:
            break
    if cmdline is None and strings:
        cmdline = max(strings, key=len)

    result.update({
        "file": path,
        "cmdline": cmdline,
        "cmdline_candidates": strings[:8],
    })
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="stock boot.img (read only)")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args()

    try:
        info = parse(args.image)
    except (OSError, ValueError, struct.error) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(info, indent=2))
        return 0

    print("boot image      : %s" % info["file"])
    print("header version  : %d" % info["header_version"])
    print("page size       : %d (0x%x)" % (info["page_size"], info["page_size"]))
    print("board           : %s" % (info["board"] or "<empty>"))
    print("os version      : %s" % (info["os_version"] or "<none>"))
    print("patch level     : %s" % (info["os_patch_level"] or "<none>"))
    for key in ("kernel_size", "kernel_addr", "ramdisk_size", "ramdisk_addr",
                "tags_addr", "second_size", "second_addr"):
        value = info[key]
        print("%-16s : %s" % (key, "n/a" if value is None else "0x%08x (%d)" % (value, value)))
    print("cmdline         : %s" % (info["cmdline"] or "<not found>"))
    if len(info["cmdline_candidates"]) > 1:
        print("other strings   : %s" % ", ".join(info["cmdline_candidates"][:5]))
    print("")
    print("Copy kernel_addr / ramdisk_addr / tags_addr / page_size / header_version")
    print("into the tissot bootimg hook. Verify OS version and patch level separately.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
