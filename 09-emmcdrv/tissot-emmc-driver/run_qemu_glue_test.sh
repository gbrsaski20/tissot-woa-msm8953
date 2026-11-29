#!/bin/sh
# usage: run_qemu.sh <name>   (uses ./TissotEmmcFake.efi and ./fake.img already embedded)
rm -rf share && mkdir share && cp TissotEmmcFake.efi share/
cat > share/startup.nsh <<'NSH'
@echo -off
echo ===LOAD===
load fs0:\TissotEmmcFake.efi
echo ===MAP===
map -r -f
echo ===END===
reset -s
NSH
cp /usr/share/AAVMF/AAVMF_VARS.fd vars.fd
timeout 240 qemu-system-aarch64 -M virt -cpu cortex-a72 -m 1024 -nographic -net none \
  -drive if=pflash,format=raw,readonly=on,file=/usr/share/AAVMF/AAVMF_CODE.fd \
  -drive if=pflash,format=raw,file=vars.fd \
  -device virtio-gpu-pci \
  -drive file=fat:rw:share,format=raw,if=virtio 2>&1 | tr -d '\r' | sed 's/\x1b\[[0-9;?]*[a-zA-Z]//g' > out_$1.txt
