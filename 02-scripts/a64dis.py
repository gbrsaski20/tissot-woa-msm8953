import struct, sys
from capstone import *

d = open("dxe_fv.bin", "rb").read()

def u16(o): return struct.unpack_from("<H", d, o)[0]
def u32(o): return struct.unpack_from("<I", d, o)[0]

IMG = int(sys.argv[1], 16)          # offset of MZ / image start
start = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0x1000
count = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0x100
BASEREG = 0xC8540000

print("magic at IMG:", d[IMG:IMG+2])
peoff = IMG + u32(IMG + 0x3c)
print("PE sig at", hex(peoff), d[peoff:peoff+4])
coff = peoff + 4
nsec = u16(coff + 2); optsize = u16(coff + 16)
opt = coff + 20
entry = u32(opt + 16); sizeimg = u32(opt + 56)
so = opt + optsize
secs = []
for i in range(nsec):
    s = so + i * 40
    secs.append((d[s:s+8].rstrip(b"\x00").decode(), u32(s+12), u32(s+8), u32(s+20), u32(s+16)))
print("entry", hex(entry), "sizeimg", hex(sizeimg))
for s in secs: print("   ", s[0], "vaddr", hex(s[1]), "vsize", hex(s[2]), "raw", hex(s[3]), hex(s[4]))

def rva2off(rva):
    for name, va, vs, rp, rs in secs:
        if va <= rva < va + max(vs, rs):
            return IMG + rp + (rva - va)
    return None

md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
o = rva2off(start)
for ins in md.disasm(d[o:o+count], BASEREG + start):
    mark = "  <== CRASH" if ins.address == 0xC85412F0 else ""
    print("%08x  %-8s %s%s" % (ins.address, ins.mnemonic, ins.op_str, mark))
