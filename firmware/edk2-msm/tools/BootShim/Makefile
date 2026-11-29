ARCH              = arm64
TARGET            = aarch64-linux-gnu
CROSS_COMPILE     = $(TARGET)-
# LOCAL WINDOWS PATCH: portable Make cannot invoke the wrapper script when
# this workspace path contains spaces. Use Zig directly when ZIG is exported.
ifdef ZIG
CC                = "$(ZIG)" cc -target aarch64-linux-gnu
OBJCOPY           = "$(ZIG)" objcopy
else
CC                = $(CROSS_COMPILE)gcc
OBJCOPY           = $(CROSS_COMPILE)objcopy
endif

all: BootShim.elf BootShim.bin BootShim.Dualboot.elf BootShim.Dualboot.bin

BootShim.bin: BootShim.elf
	$(OBJCOPY) -O binary $< $@

BootShim.elf: BootShim.S
	$(CC) -c $< -o $@ -DUEFI_BASE=$(UEFI_BASE) -DUEFI_SIZE=$(UEFI_SIZE)

BootShim.Dualboot.bin: BootShim.Dualboot.elf
	$(OBJCOPY) -O binary $< $@

BootShim.Dualboot.elf: BootShim.Dualboot.S
	$(CC) -c $< -o $@ -DUEFI_BASE=$(UEFI_BASE) -DUEFI_SIZE=$(UEFI_SIZE)

BootShim.S:

BootShim.Dualboot.S: