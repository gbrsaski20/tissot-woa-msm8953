#!/usr/bin/env python3
"""Parse a Windows kernel crash dump (minidump or complete) without WinDbg.

Usage: parse_minidump.py <file.dmp>

Reads DUMP_HEADER64 for the bugcheck code and its four parameters, then walks
the MINIDUMP_HEADER at 0x2000 to recover the loaded module list, so a faulting
address can be attributed to a specific .sys file.

Notes:
  * DUMP_HEADER64: 0x00 Signature, 0x04 ValidDump, 0x08 MajorVersion,
    0x0C MinorVersion, 0x10 DirectoryTableBase, 0x18 PfnDataBase,
    0x20 PsLoadedModuleList, 0x28 PsActiveProcessHead, 0x30 MachineImageType,
    0x34 NumberProcessors, 0x38 BugCheckCode, 0x40..0x58 BugCheckParameter1..4
  * MINIDUMP_HEADER sits at 0x2000: 'MDMP', ULONG Version, ULONG
    NumberOfStreams, RVA StreamDirectoryRva
  * ModuleListStream = type 4; each MINIDUMP_MODULE is 108 bytes, with
    BaseOfImage at +0, SizeOfImage at +8, ModuleNameRva at +20
"""
import struct
import sys

MINIDUMP_SIGNATURE = b"MDMP"
MODULE_LIST_STREAM = 4
MODULE_ENTRY_SIZE = 108


def read_string(d, rva):
    if rva <= 0 or rva + 4 > len(d):
        return "<bad rva>"
    n = struct.unpack_from("<I", d, rva)[0]
    raw = d[rva + 4:rva + 4 + n]
    try:
        return raw.decode("utf-16-le", "replace").rstrip("\x00")
    except Exception:
        return raw.decode("latin-1", "replace")


def parse_header(d):
    sig = d[:4]
    valid = d[4:8]
    print("signature      : %r  valid %r" % (sig, valid))
    if sig not in (b"PAGE",):
        print("  warning: not a Windows dump header")
    major, minor = struct.unpack_from("<II", d, 8)
    machine, ncpu = struct.unpack_from("<II", d, 0x30)
    code = struct.unpack_from("<I", d, 0x38)[0]
    p = struct.unpack_from("<QQQQ", d, 0x40)
    print("version        : %d.%d" % (major, minor))
    print("machine type   : %#x" % machine)
    print("processors     : %d" % ncpu)
    print("bugcheck code  : %#010x  (%d)" % (code, code))
    for i, v in enumerate(p, 1):
        print("  parameter %d  : %#018x" % (i, v))
    return code, p


def parse_modules(d):
    off = 0x2000
    if d[off:off + 4] != MINIDUMP_SIGNATURE:
        print("\nno MINIDUMP_HEADER at 0x2000 (signature %r) - cannot list modules"
              % d[off:off + 4])
        return []
    n_streams, dir_rva = struct.unpack_from("<II", d, off + 8)
    print("\nminidump streams: %d, directory at %#x" % (n_streams, dir_rva))
    modules = []
    for i in range(n_streams):
        st, size, rva = struct.unpack_from("<III", d, dir_rva + i * 12)
        if st != MODULE_LIST_STREAM:
            continue
        n_mod = struct.unpack_from("<I", d, rva)[0]
        print("module list stream: %d modules" % n_mod)
        for j in range(n_mod):
            base = rva + 4 + j * MODULE_ENTRY_SIZE
            if base + MODULE_ENTRY_SIZE > len(d):
                break
            image_base, image_size = struct.unpack_from("<QI", d, base)
            name_rva = struct.unpack_from("<I", d, base + 20)[0]
            name = read_string(d, name_rva)
            modules.append((image_base, image_size, name))
        break
    return modules


def attribute(modules, addr):
    for base, size, name in modules:
        if base <= addr < base + size:
            return "%s + %#x" % (name, addr - base)
    return None


def main():
    path = sys.argv[1]
    d = open(path, "rb").read()
    print("file           : %s (%d B)" % (path, len(d)))
    code, params = parse_header(d)
    modules = parse_modules(d)
    if modules:
        print("\nmodules (%d):" % len(modules))
        for base, size, name in modules:
            print("  %#012x  %8d  %s" % (base, size, name))
        print("\nattribution:")
        for i, v in enumerate(params, 1):
            hit = attribute(modules, v)
            if hit:
                print("  parameter %d  %#x  ->  %s" % (i, v, hit))


if __name__ == "__main__":
    main()
