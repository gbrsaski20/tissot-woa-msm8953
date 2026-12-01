#!/system/bin/sh
# Hubungkan LUN mass_storage (seluruh eMMC) ke konfigurasi USB aktif.
#
# Dijalankan lewat `setsid` supaya proses tetap hidup setelah ADB putus.
# Unbind UDC memang mematikan ADB sebentar - itu tidak bisa dihindari,
# karena configfs tidak mengizinkan menambah fungsi ke konfigurasi yang
# sedang terikat.

G=/config/usb_gadget/g1
L=/data/msc_go.log

exec >$L 2>&1
set -x

sleep 1

# 1. lepas ikatan UDC (ADB mati di sini)
echo -n "" > $G/UDC
sleep 1

# 2. pasang ulang kedua fungsi
rm -f $G/configs/b.1/f1 $G/configs/b.1/f2
ln -s $G/functions/ffs.adb        $G/configs/b.1/f1
ln -s $G/functions/mass_storage.0 $G/configs/b.1/f2

# 3. identitas supaya host memakai driver mass-storage
echo 0x05C6 > $G/idVendor
echo 0x9015 > $G/idProduct
echo adb_msc > $G/configs/b.1/strings/0x409/configuration

# 4. LUN: seluruh eMMC, read-write, removable
echo 0 > $G/functions/mass_storage.0/lun.0/cdrom
echo 0 > $G/functions/mass_storage.0/lun.0/ro
echo 1 > $G/functions/mass_storage.0/lun.0/removable
echo /dev/block/mmcblk0 > $G/functions/mass_storage.0/lun.0/file

# 5. ikat lagi
echo 7000000.dwc3 > $G/UDC
sleep 2

echo "=== hasil ==="
ls -la $G/configs/b.1/
echo "UDC=$(cat $G/UDC)"
echo "FILE=$(cat $G/functions/mass_storage.0/lun.0/file)"
