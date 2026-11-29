#!/bin/sh
set -e
cd /work/drv
INC="-I/work/src/edk2/MdePkg/Include -I/work/src/edk2/MdePkg/Include/AArch64"
clang --target=aarch64-unknown-windows-msvc -fno-ms-extensions -fno-ms-compatibility -ffreestanding -fno-builtin \
  -fno-stack-protector -fshort-wchar -mno-outline-atomics -mgeneral-regs-only -fno-jump-tables -fno-unwind-tables -fno-asynchronous-unwind-tables \
  -O2 -Wall -Wno-unused-function -Wno-unused-variable $INC -c TissotEmmcDxe.c -o TissotEmmcDxe.obj
lld-link /subsystem:efi_boot_service_driver /entry:EfiMain /nodefaultlib /dll /base:0 /align:4096 /filealign:512 /dynamicbase /fixed:no \
  /opt:ref /ignore:4108 TissotEmmcDxe.obj /out:TissotEmmcDxe.efi 2>&1 | grep -v "warning: /align" || true
ls -la TissotEmmcDxe.efi
