# TISSOT keyfix49 - read-only eMMC check. Run it from the "UEFI Shell" entry of the boot menu.
# FS0/FS1 are the two firmware volumes; FS2 and up are partitions found on the eMMC.
# (map -f lists file systems only, so the output fits one screen even with ~30 Android partitions)
@echo -off
echo ==TISSOT-EMMC-49==
map -r -f
echo ==END==
