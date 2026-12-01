#!/usr/bin/env python3
import io
import struct
import zlib

from pyfdt.pyfdt import FdtBlobParse, FdtNode, FdtProperty

IMG = r"C:\Users\Administrator\Desktop\tissot-uefi-backup\03-images\boot-tissot-debug-keyfix55-dsdt-qcom24bf.img"

raw = open(IMG, "rb").read()
page = struct.unpack_from("<I", raw, 36)[0]
ksize = struct.unpack_from("<I", raw, 8)[0]
z = zlib.decompressobj(31)
z.decompress(raw[page:page + ksize])
dtb = z.unused_data
print("DTB bytes", len(dtb), "magic", dtb[:4].hex())

fdt = FdtBlobParse(io.BytesIO(dtb)).to_fdt()
root = fdt.get_rootnode()

want = ("/soc/i2c@78b7000", "/soc/i2c@78b7000/focaltech@38",
        "/soc/i2c@78b7000/focaltech@40")
for path, node in root.walk():
    if path not in want:
        continue
    print("\nNODE", path, type(node).__name__)
    if isinstance(node, FdtNode):
        for item in node:
            if isinstance(item, FdtProperty):
                name = item.get_name()
                if name in ("reg", "interrupts", "interrupt-parent", "interrupt-names",
                            "clock-frequency", "qcom,clk-freq-out", "compatible",
                            "focaltech,reset-gpio", "focaltech,irq-gpio",
                            "focaltech,hard-reset-delay-ms", "status"):
                    print(" ", name, "=", item.dts_represent())
