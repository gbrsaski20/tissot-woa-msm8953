import struct, sys

p = r'D:\backup mia1 penting\tissot_images_V10.0.24.0.PDHMIXM_20200810.0000.00_9.0_49f16fd30d\tissot_images_V10.0.24.0.PDHMIXM_9.0\images\boot.img'
d = open(p, 'rb').read()
ks = struct.unpack_from('<I', d, 8)[0]
kern = d[0x800:0x800+ks]
off = 0x926311
dtb = kern[off:]
tot = struct.unpack_from('>I', dtb, 4)[0]
dtb = dtb[:tot]
open('tissot.dtb', 'wb').write(dtb)
print("dtb size", tot, hex(tot), "load addr if untouched:", hex(0x80008000+off))

magic, totalsize, off_struct, off_strings, off_rsv, version, lastcomp, bootcpu, size_strings, size_struct = struct.unpack_from('>10I', dtb, 0)
print("version", version, "lastcomp", lastcomp)

def getstr(o):
    e = dtb.index(b'\x00', o)
    return dtb[o:e].decode()

def walk(o, depth, path=""):
    while True:
        tag = struct.unpack_from('>I', dtb, o)[0]
        if tag == 1:
            name = getstr(o+4)
            o = (o + 4 + len(name) + 1 + 3) & ~3
            p2 = path + "/" + name if name else path
            # print node if interesting
            print("  " * depth + "[" + p2 + "]")
            o = walk(o, depth+1, p2)
        elif tag == 2:
            return o + 4
        elif tag == 3:
            ln = struct.unpack_from('>I', dtb, o+4)[0]
            nameoff = struct.unpack_from('>I', dtb, o+8)[0]
            name = getstr(off_strings + nameoff)
            val = dtb[o+12:o+12+ln]
            if depth <= 2 or any(k in path for k in ("memory", "reserved-memory", "chosen", "splash", "framebuffer")):
                if ln == 4:
                    v = "0x%x" % struct.unpack('>I', val)[0]
                elif ln == 8:
                    v = "0x%x" % struct.unpack('>Q', val)[0]
                elif ln % 4 == 0 and ln <= 64:
                    v = " ".join("0x%x" % x for x in struct.unpack('>%dI' % (ln//4), val))
                else:
                    v = repr(val[:64])
                print("  " * depth + "%s = %s" % (name, v))
            o = (o + 12 + ln + 3) & ~3
        elif tag == 4:
            return o + 4
        elif tag == 9:
            return o + 4
        else:
            print("bad tag", tag, "at", hex(o))
            return o + 4

walk(off_struct, 0)
