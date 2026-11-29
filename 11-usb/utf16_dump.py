import re
import sys

path = sys.argv[1]
data = open(path, "rb").read()
pat = re.compile(rb"(?:[\x20-\x7e]\x00){4,}")
for m in pat.finditer(data):
    s = m.group().decode("utf-16le", errors="ignore")
    print(f"{m.start():08x}  {s}")
