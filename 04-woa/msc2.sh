#!/system/bin/sh
exec >/data/msc.log 2>&1
set -x

# Stop adbd first: otherwise init rebinds ffs.adb to the UDC immediately
# after we unbind it, and the mass-storage link never gets a chance.
stop adbd
sleep 1

echo "" > /config/usb_gadget/g1/UDC
sleep 1
rm -f /config/usb_gadget/g1/configs/b.1/f1
rm -f /config/usb_gadget/g1/configs/b.1/f2

echo 0x05C6 > /config/usb_gadget/g1/idVendor
echo 0x9015 > /config/usb_gadget/g1/idProduct
echo "msc" > /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration

echo 0 > /config/usb_gadget/g1/functions/mass_storage.0/lun.0/cdrom
echo 1 > /config/usb_gadget/g1/functions/mass_storage.0/lun.0/removable
echo 0 > /config/usb_gadget/g1/functions/mass_storage.0/lun.0/ro
echo /dev/block/mmcblk0 > /config/usb_gadget/g1/functions/mass_storage.0/lun.0/file

ln -s /config/usb_gadget/g1/functions/mass_storage.0 /config/usb_gadget/g1/configs/b.1/f1
echo 7000000.dwc3 > /config/usb_gadget/g1/UDC
sleep 2
echo "UDC=$(cat /config/usb_gadget/g1/UDC)"
echo "LUN=$(cat /config/usb_gadget/g1/functions/mass_storage.0/lun.0/file)"
