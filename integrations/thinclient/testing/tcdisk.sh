#!/bin/bash
# Throwaway disks for the virtual PCs of the thin-client test harness (P303). Runs inside the harness's tools container
# (tc-round.sh starts it): /w is the run's work folder, /new the version under test (read-only), /old an older TEST
# version, /oldp296 an installed thin client that already has the staged unit (both read-only, optional). Images
# are only read; every disk is a file under /w/disks or a qcow2 overlay over a stick image. Moved from the December
# 2026 round (its disk step). Written with AI assistance (Claude Code).
#
#   tcdisk.sh NAME KIND
#     blank         40 GB, empty
#     win           GPT: EFI with a stand-in bootmgfw.efi, MSR, NTFS with Windows\System32, 20 GB free
#     mbrwin        MBR, one active NTFS partition (an old BIOS PC with Windows)
#     desktop-grub  an office desktop that starts through GRUB (desktop-grub.cfg) from this stick's own bundle;
#                   its TC_DATA grubenv from GRUBENV="k=v k=v" (written while the PC is off)
#     tcdisk-new | tc-old | tc-p296   the stick layout on the PC's own disk, as an erase-install leaves it (GPT grown
#                   to 40 GB, fresh disk and partition IDs), over /new, /old or /oldp296's stick
#     overlay:BASE  a qcow2 overlay over /w/disks/BASE.qcow2 (a primed tc-new disk)
#     newstick      a qcow2 overlay over the new stick
#     oldstick      8 GB stick with TC_EFI, TC_A, TC_B and nothing in them (an old stick to be written)
#   tcdisk.sh labels NAME   the partition names of a disk (only while no PC uses it)
set -euo pipefail
cd /w/disks
part(){ local first last; first=$(sgdisk -i "$2" "$1" | sed -n 's/^First sector: \([0-9]*\).*/\1/p'); last=$(sgdisk -i "$2" "$1" | sed -n 's/^Last sector: \([0-9]*\).*/\1/p')
        losetup -f --show -o $((first * 512)) --sizelimit $(((last - first + 1) * 512)) "$1"; }
ntfsdir(){ mkdir -p /tmp/nt; mount -t ntfs-3g "$1" /tmp/nt && mkdir -p /tmp/nt/Windows/System32 && umount /tmp/nt; }
tcdisk(){   # $1 qcow2, $2 stick image
  local raw=/w/run/gpt-$$.raw
  rm -f "$1" "$raw"; qemu-img create -q -f qcow2 -b "$2" -F raw "$1" 40G
  local old=$(( $(stat -c %s "$2") / 512 )) new=$(( 40 * 1024 * 1024 * 2 ))
  truncate -s 40G "$raw"
  dd if="$2" of="$raw" bs=512 count=34 conv=notrunc status=none
  dd if="$2" of="$raw" bs=512 skip=$((old - 33)) seek=$((old - 33)) count=33 conv=notrunc status=none
  sgdisk -e "$raw" >/dev/null
  sgdisk -G "$raw" >/dev/null   # fresh IDs: a byte copy would share the plugged stick's IDs and confuse the menu
  dd if="$raw" of="$raw.head" bs=512 count=34 status=none; dd if="$raw" of="$raw.tail" bs=512 skip=$((new - 33)) count=33 status=none
  qemu-io -f qcow2 -c "write -s $raw.head 0 $((34 * 512))" -c "write -s $raw.tail $(((new - 33) * 512)) $((33 * 512))" "$1" >/dev/null
  rm -f "$raw" "$raw.head" "$raw.tail"; }

if [ "${1:-}" = labels ]; then
  d=/w/disks/${2:?}; [ -f "$d.qcow2" ] && d=$d.qcow2 || d=$d.img
  raw=/w/run/lbl-$$.raw; qemu-img convert -O raw "$d" "$raw" 2>/dev/null && sgdisk -p "$raw" | awk '/^ +[0-9]+ /{print $NF}'; rm -f "$raw"; exit 0
fi
n=${1:?name}; k=${2:?kind}; rm -f "$n.img" "$n.qcow2"
case $k in
  blank) truncate -s 40G "$n.img" ;;
  win)
    truncate -s 40G "$n.img"
    sgdisk -o -n 1:1M:+260M -t 1:ef00 -c 1:"EFI system partition" -n 2:0:+16M -t 2:0c01 -c 2:"Microsoft reserved partition" \
      -n 3:0:+20G -t 3:0700 -c 3:"Basic data partition" "$n.img" >/dev/null
    lo=$(part "$n.img" 1); mkfs.vfat -F 32 -n SYSTEM "$lo" >/dev/null; mkdir -p /tmp/m; mount "$lo" /tmp/m
    mkdir -p /tmp/m/EFI/Microsoft/Boot; echo stand-in > /tmp/m/EFI/Microsoft/Boot/bootmgfw.efi; umount /tmp/m; losetup -d "$lo"
    lo=$(part "$n.img" 3); mkntfs -Q -F -L Windows "$lo" >/dev/null; ntfsdir "$lo"; losetup -d "$lo" ;;
  mbrwin)
    truncate -s 40G "$n.img"
    python3 -c 'import struct,sys; f=open(sys.argv[1],"r+b"); e=struct.pack("<B3sB3sII",0x80,b"\xfe\xff\xff",0x07,b"\xfe\xff\xff",2048,20*2**21); f.seek(446); f.write(e+bytes(48)+b"\x55\xaa")' "$n.img"
    lo=$(losetup -f --show -o $((2048 * 512)) --sizelimit $((20 * 1024 * 1024 * 1024)) "$n.img"); mkntfs -Q -F -p 2048 -S 63 -H 255 -L Windows "$lo" >/dev/null; ntfsdir "$lo"; losetup -d "$lo" ;;
  desktop-grub)
    truncate -s 40G "$n.img"
    sgdisk -o -n 1:1M:+260M -t 1:ef00 -c 1:"EFI system partition" -n 2:0:+16M -t 2:0c01 -c 2:"Microsoft reserved partition" \
      -n 3:0:+20G -t 3:0700 -c 3:"Basic data partition" -n 4:0:+4G -t 4:0700 -c 4:TC_DATA "$n.img" >/dev/null
    lo=$(part "$n.img" 3); mkntfs -Q -F -L Windows "$lo" >/dev/null; ntfsdir "$lo"; losetup -d "$lo"
    mkdir -p /tmp/ti /tmp/m
    ti=$(part /new/stick.img "$(sgdisk -p /new/stick.img | awk '$NF=="TC_INSTALL"{print $1}')"); mount -o ro "$ti" /tmp/ti
    id=$(printf '%04X%04X' $((RANDOM)) $((RANDOM)))
    lo=$(part "$n.img" 4); mkfs.vfat -F 32 -n TC_DATA -i "$id" "$lo" >/dev/null; mount "$lo" /tmp/m
    mkdir -p /tmp/m/live; cp /tmp/ti/live/vmlinuz /tmp/ti/live/initrd.img /tmp/ti/live/filesystem.squashfs /tmp/m/live/
    # shellcheck disable=SC2086
    python3 /t/tclib.py grubenv /tmp/m/grubenv ${GRUBENV:-slot=A}
    umount /tmp/m; losetup -d "$lo"
    uuid="${id:0:4}-${id:4:4}"
    lo=$(part "$n.img" 1); mkfs.vfat -F 32 -n SYSTEM "$lo" >/dev/null; mount "$lo" /tmp/m
    mkdir -p /tmp/m/EFI/Microsoft/Boot /tmp/m/EFI/thinclient /tmp/m/EFI/debian /tmp/m/EFI/BOOT
    echo stand-in > /tmp/m/EFI/Microsoft/Boot/bootmgfw.efi
    # since P223 the bundle's grubx64.efi is systemd-boot; a desktop that still starts through GRUB has Debian's
    # signed GRUB from an older bundle: here Debian trixie's grub-efi-amd64-signed (prefix \EFI\debian), in the image
    g=/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed; [ -s $g ] || { echo "STOP: no signed GRUB in the tools image"; exit 1; }
    cp /tmp/ti/efi/shimx64.efi /tmp/m/EFI/thinclient/; cp $g /tmp/m/EFI/thinclient/grubx64.efi
    cp /tmp/ti/efi/shimx64.efi /tmp/m/EFI/BOOT/BOOTX64.EFI; cp $g /tmp/m/EFI/BOOT/grubx64.efi
    sed "s/@DATA_UUID@/$uuid/g" /tmp/ti/efi/grub.cfg > /tmp/m/EFI/debian/grub.cfg
    umount /tmp/m; losetup -d "$lo"; umount /tmp/ti; losetup -d "$ti" ;;
  tcdisk-new) tcdisk "$n.qcow2" /new/stick.img ;;
  tc-old) [ -f /old/stick.img ] || { echo "MISSING: TC_OLD_VERSION_DIR (no older version)"; exit 4; }; tcdisk "$n.qcow2" /old/stick.img ;;
  tc-p296) [ -f /oldp296/stick.img ] || { echo "MISSING: TC_OLD_P296_VERSION_DIR (no version with the staged unit)"; exit 4; }; tcdisk "$n.qcow2" /oldp296/stick.img ;;
  overlay:*) qemu-img create -q -f qcow2 -b "/w/disks/${k#overlay:}.qcow2" -F qcow2 "$n.qcow2" ;;
  newstick) qemu-img create -q -f qcow2 -b /new/stick.img -F raw "$n.qcow2" ;;
  oldstick) truncate -s 8000000000 "$n.img"
    sgdisk -o -n 1:1M:+200M -t 1:ef00 -c 1:TC_EFI -n 2:0:+2560M -c 2:TC_A -n 3:0:+2560M -c 3:TC_B "$n.img" >/dev/null ;;
  *) echo "unknown disk kind $k"; exit 2 ;;
esac
ls /w/disks/"$n".* | sed 's/^/   disk: /'
