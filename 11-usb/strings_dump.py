import re
import sys

path = sys.argv[1]
data = open(path, "rb").read()
pat = re.compile(rb"[\x20-\x7e]{5,}")
for m in pat.finditer(data):
    s = m.group().decode("latin1")
    if re.search(r"(?i)usb|host|reg|system|control|device|mode|xhci|qcom|parameter", s):
        print(f"{m.start():08x}  {s}")
