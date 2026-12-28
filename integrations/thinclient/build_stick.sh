#!/bin/bash
# Make the USB stick image (P166, decided 6 December 2026): a built thin-client system (build.sh's VERSION folder)
# on a stick that boots any PC, with Secure Boot left on.
#
#   sudo ./build_stick.sh --out DIR --version VERSION [--slot-mb 3072] [--wifi-name NAME] [--authkey-file FILE]
#                         [--menu-seconds 5] [--install-mb N] [--signed-list DIR] [--pmbr-active] [--xz]
#                         [--bundle-only] [--no-xz]
#
# --bundle-only (P303, owner, 19 December 2026): write install.tar and boot.tar (with --signed-list: checked against
# the list) and stop, without the stick image. The partitions are copied into the image sparsely (dd conv=sparse):
# the empty slot B and the free space are holes, not gigabytes of zeros; the image's bytes and SHA-256 are the same.
# --no-xz (P303, design 2.6): no stick.img.xz even with --signed-list, for test sticks signed with the test key (a test
# stick is used raw and never published; a release stick keeps its .xz).
#
# --xz (P239; owner, 13 December 2026: "stop the download and do it now / should've done it long ago"): also write
# stick.img.xz and stick.img.xz.sha256 (stick_xz.py: multi-threaded xz, checked by unpacking it again against
# stick.img.sha256). The raw image is 6.7 GB but about 1.5 GB of data, so the .xz is the download; Rufus and
# balenaEtcher write it directly. A release stick (--signed-list) is always compressed.
#
# --authkey-file (P194): a single-use key for the private network, put on the data partition (root-only). The PC
# joins with it at its first start and removes it; the node's state is then kept there, so later starts re-join
# without a key. Make one image per stick when a key is given: each key works once.
#
# --signed-list DIR (P221): the release's signed list of files for this very version (latest.json and latest.json.sig
# from stick_manifest.py, signed with the update key); it goes into slot A, so the stick's first start is checked
# against it. Without it the first slot starts "unverified" until the running system fetches the list (thinclient-stick
# good). Release sticks are made with it: sign the list first, then make the stick. It also marks the stick a release
# stick (owner, 12 December 2026): a file release-stick in TC_EFI's EFI/thinclient/, slot A and slot B, and the list and
# the mark in the install bundle's live/ (an office desktop installed from it is marked the same way), so a slot whose
# signed list is missing is refused at the start instead of started "unverified" (0031-thinclient-verify).
# --pmbr-active (P221): mark the protective MBR's entry active, for an old BIOS that will not start a disk without an
# active entry. Off by default: the UEFI specification wants it clear, and some UEFI firmware may refuse it.
#
# Runs as root on a Debian host with gdisk, dosfstools, mtools, e2fsprogs, shim-signed, systemd-boot-efi-amd64-signed (P223), grub-pc-bin
# (stick_in_container.sh runs it in a pinned Debian container). Writes DIR/VERSION/stick.img (raw, write it to the
# stick with dd), stick.img.sha256 and install.tar (the install bundle without its system files, published with the
# update so sticks in use refresh their TC_INSTALL; stick_manifest.py lists it). The stick image is the one download
# (P218, owner 10 December 2026): the install bundle for Windows and Linux PCs is on it, not handed out separately.
# --menu-seconds: the installed PCs' menu wait when the signed settings do not say (0 to 30; P313: 5, the default, as
# the signed setting's; 0 keeps the menu hidden until Space, Shift or Esc is held).
# With --signed-list (P250), the build stops when the install bundle (install.tar) or the boot set (boot.tar) it has
# just written, or a system file, is not the file the signed list names (stick_manifest.py --check).
# --install-mb: TC_INSTALL's size; default the bundle's size plus a quarter and 64 MB, so a somewhat larger version
# still fits when an update refreshes it (256 to 4096).
# --slot-mb (P222, owner 11 December 2026): each slot's size, 2560 by default (1536 before: a slot holds the system and
# the install bundle, about 1.4 GB in December 2026, and Chromium grows). The whole image must fit an 8 GB stick.
# Item 203 (the plan "a bigger thin client that remembers", 29 December 2026): 3072 by default, TC_DATA 512 MB,
# TC_INSTALL at least 1792 MB; the image (about 8.5 GiB) is for sticks of 16 GB or more, and the stick's first start
# makes the open room (TC_ROOM) in the rest of it (thinclient-room). An 8 GB stick keeps its old layout.
# boot.tar (P222): the stick's boot files as a set (shim, grub, the menus, the first menu file), published with the
# update and kept in the slot, so sticks in use take new boot files once the new version has started well.
#
# Layout (GPT; the Wi-Fi password is never stored; the node's state is only in the vault, partition 5):
#   1 TC_EFI   FAT32  Debian's Microsoft-signed shim and signed systemd-boot (P223: shim's second stage, as
#                     grubx64.efi), systemd-boot's menu (loader/) and each slot's kernel (EFI/thinclient/slots/), the
#                     first GRUB menu file (grub.cfg, P222; read on BIOS PCs), the menu in EFI/thinclient/boot/current/
#                     and the small state file (grubenv)
#   2 TC_A     ext4   slot A: vmlinuz, initrd.img and filesystem.squashfs
#   3 TC_B     ext4   slot B: empty until the first update; the idle slot an update writes into
#   4 TC_DATA  ext4   small: the Wi-Fi name (not secret), the update log, the private-network node's state and,
#                     until the first start uses it, the node's single-use key (root-only)
#   5 TC_VAULT raw    small: left empty here; at the first start the PC makes it a LUKS2 vault sealed to its own
#                     TPM 2.0 and keeps the private-network node's state in it (owner, 7 December 2026), so the
#                     stick, or a copy of it, opens only in that PC
#   7 TC_BIOS  raw    (P221) the gap before partition 1 (sectors 34 to 2047): GRUB's BIOS loader (core.img), which
#                     the start code in the protective MBR loads, so the stick also starts old BIOS (MBR) PCs. It reads
#                     the same grub.cfg and grubenv on TC_EFI as the UEFI way, with GRUB's BIOS modules in
#                     EFI/debian/i386-pc. Numbered 7 so the partitions 1 to 6 keep their numbers. No Secure Boot on
#                     that way: the start-time image check (tc-verify-slot) is the cover.
#   6 TC_INSTALL FAT32 (P218) the install bundle (install.cmd, the Windows and Linux scripts, efi/, live/, SHA256SUMS):
#                     a basic-data partition, so Windows and Linux show it as a drive and the installers run from it;
#                     GPT attribute 60 (read-only) so Windows does not write to it. The thin client never starts from
#                     it or reads it at a normal start; only the stick's install mode and its refresh after an update
#                     touch it. Nothing of the stick's identity is on it (no vault, no node state, no Wi-Fi name).
#   8 TC_ROOM  ext4   (item 203) not in the image: the open room, made by the stick itself at its first start in the
#                     rest of the stick (thinclient-room), for Guest's locked boxes and later uses.
# The PC reads the system from the stick as it runs (no toram since 7 December 2026: a faster start), so the stick
# stays in while the thin client runs; pulling it stops the thin client.
# Slot choice: grubenv says which slot is good ("slot"); an update writes the idle slot and sets "trial" and "tries",
# and the loader falls back to the good slot when the trial slot did not report success within two starts (systemd-boot
# by its own boot counting on UEFI PCs, P223; GRUB by grubenv's tries on BIOS PCs).
set -euo pipefail
die() { echo "build_stick.sh: $*" >&2; exit 1; }
out='' version='' slot_mb=3072 install_set='' wifi='' authkey='' seconds=5 install_mb='' signed_list='' pmbr_active='' xz='' bundle_only='' no_xz=''
while [ $# -gt 0 ]; do
  case "$1" in
    --out) out=$2; shift 2 ;;
    --version) version=$2; shift 2 ;;
    --slot-mb) slot_mb=$2; shift 2 ;;
    --wifi-name) wifi=$2; shift 2 ;;
    --authkey-file) authkey=$2; shift 2 ;;
    --menu-seconds) seconds=$2; shift 2 ;;
    --install-mb) install_mb=$2; install_set=1; shift 2 ;;
    --signed-list) signed_list=$2; shift 2 ;;
    --pmbr-active) pmbr_active=1; shift ;;
    --xz) xz=1; shift ;;
    --bundle-only) bundle_only=1; shift ;;
    --no-xz) no_xz=1; shift ;;
    *) die "unknown argument $1" ;;
  esac
done
[ -n "$out" ] && [ -n "$version" ] || die "usage: build_stick.sh --out DIR --version VERSION [--slot-mb N] [--wifi-name NAME]"
[ "$(id -u)" = 0 ] || die "run as root"
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
src="$out/$version"
for f in vmlinuz initrd.img filesystem.squashfs stick-cmdline.txt; do [ -f "$src/$f" ] || die "$src/$f is missing (build.sh writes it)"; done
for tool in sgdisk mkfs.vfat mmd mcopy mke2fs grub-editenv tar; do command -v "$tool" >/dev/null || die "$tool is missing"; done
shim=/usr/lib/shim/shimx64.efi.signed; mm=/usr/lib/shim/mmx64.efi.signed
# P223: Debian's signed systemd-boot is shim's second stage on UEFI PCs (GRUB's UEFI loader is no longer on the stick)
sdboot=/usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed
for f in "$shim" "$mm" "$sdboot"; do [ -e "$f" ] || die "$f is missing (apt install shim-signed systemd-boot-efi-amd64-signed)"; done
command -v python3 >/dev/null || die "python3 is missing (it writes systemd-boot's menu)"
sdlib="$here/rootfs/usr/local/lib/thinclient/tcsdboot.py"
pcgrub=/usr/lib/grub/i386-pc   # P221: GRUB's BIOS loader and modules
for f in "$pcgrub/boot.img" "$pcgrub/diskboot.img" "$pcgrub/kernel.img"; do [ -e "$f" ] || die "$f is missing (apt install grub-pc-bin)"; done
command -v grub-mkimage >/dev/null || die "grub-mkimage is missing (apt install grub-common)"
[ -n "$signed_list" ] && xz=1   # P239: a release stick is always shipped compressed
[ -z "$no_xz" ] || xz=''         # P303: a test stick is used raw
if [ -n "$xz" ]; then command -v xz >/dev/null || die "xz is missing (apt install xz-utils)"; fi
if [ -n "$signed_list" ]; then
  for f in latest.json latest.json.sig; do [ -s "$signed_list/$f" ] || die "--signed-list: $signed_list/$f is missing"; done
  grep -q "\"version\": *\"$version\"" "$signed_list/latest.json" || die "--signed-list: the list is not for $version"
  for f in vmlinuz initrd.img filesystem.squashfs; do
    grep -q "$(sha256sum "$src/$f" | cut -d ' ' -f 1)" "$signed_list/latest.json" || die "--signed-list: $f is not the file the list names"
  done
fi
case "$wifi" in *[!A-Za-z0-9._\ -]*) die "--wifi-name: letters, digits, space, dot, dash, underscore" ;; esac

work=$(mktemp -d "${TMPDIR:-/var/tmp}/stick.XXXXXX"); trap 'rm -rf "$work"' EXIT
cmdline=$(cat "$src/stick-cmdline.txt")
# The boot menu's name: always "Thin Client" (owner, 15 December 2026), whatever the build's boot-name.txt says
# (P206 named it by the profile's brand_name until then).
boot_name='Thin Client'
printf '%s' "$boot_name" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,31}$' || die "boot-name.txt: not a boot name"
# The install bundle (P218): made here, in this work folder, by the same script that made the separate download before.
"$here/build_desktop.sh" --out "$out" --version "$version" --menu-seconds "$seconds" --dest "$work/install"
# install.tar: the bundle without live/ (the stick copies those from its slot), the same bytes at every build.
( cd "$work/install" && find . -path ./live -prune -o -type f -print | sed 's|^\./||' | LC_ALL=C sort > "$work/install.list" &&
  tar --format=ustar --owner=0 --group=0 --numeric-owner --mtime=@315532800 -cf "$src/install.tar" -T "$work/install.list" )
bundle_mb=$(du -sm "$work/install" | cut -f1)
if [ -z "$install_mb" ]; then install_mb=$(( (bundle_mb * 5 / 4 + 64 + 63) / 64 * 64 )); fi
# item 203: TC_EFI and TC_INSTALL about 2 GB together (room for a bundle twice today's size), as thinclient-make-stick
if [ -z "$install_set" ] && [ "$install_mb" -lt 1792 ]; then install_mb=1792; fi
case "$install_mb" in ''|*[!0-9]*) die "--install-mb: a whole number from 256 to 4096" ;; esac
[ "$install_mb" -ge 256 ] && [ "$install_mb" -le 4096 ] || die "--install-mb: 256 to 4096"
[ "$install_mb" -ge $((bundle_mb + 16)) ] || die "--install-mb: the bundle needs $((bundle_mb + 16)) MB"
# item 203 (the plan "a bigger thin client that remembers", 29 December 2026): TC_DATA 512 MB for logs and reports
efi_mb=200 data_mb=512 vault_mb=64
img="$src/stick.img"
[ -z "$bundle_only" ] || img="$work/stick.img"   # P303: no stick image in the version folder (an earlier one stays)
case "$slot_mb" in ''|*[!0-9]*) die "--slot-mb: a whole number from 1024 to 4096" ;; esac
[ "$slot_mb" -ge 1024 ] && [ "$slot_mb" -le 4096 ] || die "--slot-mb: 1024 to 4096"
total=$((1 + efi_mb + 2 * slot_mb + data_mb + vault_mb + install_mb + 2))
# Item 203: the image is for sticks of 16 GB or more (at least 14,000,000,000 bytes, 13351 MiB); at least 1 GB of it
# stays free for the open room, which the stick makes at its first start (thinclient-room).
[ "$total" -le 12327 ] || die "the image needs $total MiB: a 16 GB stick would keep no open room (lower --slot-mb or --install-mb)"
rm -f "$img" "$img.sha256" "$img.xz" "$img.xz.sha256" "$img.xz.part"; truncate -s "${total}M" "$img"
sgdisk -o -n "1:1M:+${efi_mb}M" -t 1:ef00 -c 1:TC_EFI \
       -n "2:0:+${slot_mb}M" -t 2:8300 -c 2:TC_A \
       -n "3:0:+${slot_mb}M" -t 3:8300 -c 3:TC_B \
       -n "4:0:+${data_mb}M" -t 4:8300 -c 4:TC_DATA        -n "5:0:+${vault_mb}M" -t 5:8309 -c 5:TC_VAULT \
       -n "6:0:+${install_mb}M" -t 6:0700 -c 6:TC_INSTALL -A 6:set:60 "$img" >/dev/null
# 7 (P221): GRUB's BIOS loader in the gap before partition 1; its own call, so the layout above stays as it was.
sgdisk -n 7:34:2047 -t 7:ef02 -c 7:TC_BIOS "$img" >/dev/null
# Each partition is made as a file and copied in at its offset: no loop devices, so this also runs unprivileged.
start() { sgdisk -i "$1" "$img" | awk '/First sector/ {print $3}'; }
size() { sgdisk -i "$1" "$img" | awk '/Partition size/ {print $3}'; }
# conv=sparse (P303): blocks of zeros are skipped, so they stay holes of the truncated image (same bytes when read).
# 4 MB blocks at a byte offset: the same bytes as 512-byte blocks, much faster.
put() { dd if="$work/p$1.img" of="$img" bs=4M seek="$(( $(start "$1") * 512 ))" oflag=seek_bytes conv=notrunc,sparse status=none; }

# 7 (P221): the BIOS loader, made before the boot set so updates carry it (P222's boot.tar, i386-pc/). core.img finds
# TC_EFI on the disk the BIOS started (P274; before, by its label) and reads the same grub.cfg as the UEFI way. It is written into the gap (below) and the start
# code into the protective MBR by hand (what grub-bios-setup does, which needs a real disk): the MBR's start code gets core.img's first sector (offset 0x5c) and "use the drive the BIOS started"
# (0x64 = 0xff, and the floppy check at 0x66 turned off); the first sector of core.img (diskboot) gets the list of its
# other sectors (one run, loaded at segment 0x820).
# P274: TC_EFI of the disk the BIOS started (GRUB's first root: that disk, partition 1 on every stick and erase-installed
# disk), never a namesake on another disk; by its name only when that disk has no menu there.
# P296 follow-up (owner, 19 December 2026: "go, add both fixes to this update"): no "configfile" here. GRUB runs this file before
# its normal mode, and normal mode reads $prefix/grub.cfg by itself; "configfile" read it once more first, as a menu
# inside a menu. A menu opened by Shift or Esc was then that inner one, and Esc on it ("ESC to return previous menu")
# left it: normal mode read the menu again, hidden, and the thin client started a second later (an old BIOS PC, 19
# December 2026: "it showed the menu for a split second and booted normally"). Now the menu is read once, as GRUB's
# top menu: opened by a key it stays until a line is chosen (Esc does nothing there). "clear" blanks the screen as
# configfile did.
cat > "$work/early.cfg" <<'EARLY'
set tcboot=""
regexp --set=1:tcboot '^([^,]*)' "$root"
if [ -n "$tcboot" -a -f ($tcboot,gpt1)/EFI/debian/grub.cfg ]; then
  set root=$tcboot,gpt1
else
  search --no-floppy --label --set=root TC_EFI
fi
set prefix=($root)/EFI/debian
clear
EARLY
grub-mkimage -O i386-pc -d "$pcgrub" -o "$work/core.img" -c "$work/early.cfg" -p /EFI/debian \
  biosdisk part_gpt part_msdos fat ext2 search search_label search_fs_uuid configfile normal loadenv linux echo \
  test sleep reboot halt chain drivemap keystatus regexp probe
core_start=34
core_sectors=$(( ($(stat -c %s "$work/core.img") + 511) / 512 ))
[ "$core_sectors" -le $((2047 - core_start + 1)) ] || die "the BIOS loader ($core_sectors sectors) does not fit the gap"
le() { # VALUE BYTES: little-endian bytes on standard output
  local v=$1 n=$2 i
  for ((i = 0; i < n; i++)); do printf "\\$(printf '%03o' $(( (v >> (8 * i)) & 255 )))"; done
}
at() { dd of="$1" bs=1 seek="$2" conv=notrunc status=none; }   # FILE OFFSET: write standard input there
le $((core_start + 1)) 8 | at "$work/core.img" $((512 - 12))           # blocklist: start
le $((core_sectors - 1)) 2 | at "$work/core.img" $((512 - 4))          # blocklist: number of sectors
le $((0x820)) 2 | at "$work/core.img" $((512 - 2))                     # blocklist: load segment
le 0 12 | at "$work/core.img" $((512 - 24))                            # end of the list

# The start code for the protective MBR (GRUB's boot.img: core.img's first sector, "use the drive the BIOS started" and
# the floppy check turned off). Made here so the boot set carries it too (P226: a thin client that makes a new stick
# writes it from the set).
cp "$pcgrub/boot.img" "$work/boot.img"
le "$core_start" 8 | at "$work/boot.img" $((0x5c))
printf '\377' | at "$work/boot.img" $((0x64))
printf '\220\220' | at "$work/boot.img" $((0x66))

# The boot files as one set (P222): what this stick starts with, and what an update carries (boot.tar), so a stick in
# use takes newer boot files (a new shim, grub or menu) without being written again. The same bytes at every build.
mkdir -p "$work/boot"
# grubx64.efi is the name shim starts as its second stage: since P223 it is systemd-boot
cp "$shim" "$work/boot/shimx64.efi"; cp "$mm" "$work/boot/mmx64.efi"; cp "$sdboot" "$work/boot/grubx64.efi"
printf '%s\n' "$cmdline" > "$work/boot/cmdline"; printf '%s\n' "$boot_name" > "$work/boot/name"   # P223: for systemd-boot's entries
sed -e "s|@CMDLINE@|$cmdline|" -e "s|@NAME@|$boot_name|" "$here/templates/stick-grub.cfg" > "$work/boot/menu.cfg"
cp "$here/templates/stick-loader.cfg" "$work/boot/loader.cfg"
cp "$here/templates/desktop-loader.cfg" "$work/boot/desktop-loader.cfg"
cp "$work/install/efi/grub.cfg" "$work/boot/desktop-menu.cfg"   # rendered by build_desktop.sh; the PC puts in its own ID
printf '%s\n' "$version" > "$work/boot/version"
# P221: the BIOS loader (already carrying its sector list) and its modules ride in the set too, so an update that
# brings a newer GRUB refreshes the BIOS way as well (thinclient-stick's bios_loader).
mkdir -p "$work/boot/i386-pc"
cp "$work/core.img" "$work/boot/i386-pc/core.img"
cp "$work/boot.img" "$work/boot/i386-pc/boot.img"   # P226
cp "$pcgrub"/*.mod "$pcgrub"/*.lst "$work/boot/i386-pc/"
boot_files="shimx64.efi mmx64.efi grubx64.efi menu.cfg loader.cfg desktop-loader.cfg desktop-menu.cfg version cmdline name $(cd "$work/boot" && LC_ALL=C ls -1 i386-pc/* | tr '\n' ' ')"
# shellcheck disable=SC2086
( cd "$work/boot" && LC_ALL=C sha256sum $boot_files > SHA256SUMS &&
  tar --format=ustar --owner=0 --group=0 --numeric-owner --mtime=@315532800 -cf "$src/boot.tar" SHA256SUMS $boot_files )
# P250 (owner, 14 December 2026): a release stick carries exactly what the update's signed list names, install.tar
# and boot.tar (written again just above) included; the build stops here otherwise.
if [ -n "$signed_list" ]; then
  python3 "$here/stick_manifest.py" --out "$out" --version "$version" --check "$signed_list" ||
    die "--signed-list: this build's files are not the files the signed list names (see above)"
fi
if [ -n "$bundle_only" ]; then
  echo "== install bundle and boot set only (--bundle-only): $src/install.tar, $src/boot.tar (no stick image)"
  exit 0
fi

# 1: EFI system partition. shim looks for grubx64.efi beside itself: systemd-boot since P223, which reads loader/.
# GRUB's BIOS loader reads grub.cfg from EFI/debian.
# grub.cfg is the first menu file (P222); the menu is the boot set's, in EFI/thinclient/boot/current/.
truncate -s "$(( $(size 1) * 512 ))" "$work/p1.img"
mkfs.vfat -F 32 -n TC_EFI "$work/p1.img" >/dev/null
mmd -i "$work/p1.img" ::EFI ::EFI/BOOT ::EFI/debian ::EFI/thinclient ::EFI/thinclient/boot ::EFI/thinclient/boot/current
mcopy -i "$work/p1.img" "$work/boot/shimx64.efi" ::EFI/BOOT/BOOTX64.EFI
mcopy -i "$work/p1.img" "$work/boot/mmx64.efi" ::EFI/BOOT/mmx64.efi
mcopy -i "$work/p1.img" "$work/boot/grubx64.efi" ::EFI/BOOT/grubx64.efi
mcopy -i "$work/p1.img" "$work/boot/loader.cfg" ::EFI/debian/grub.cfg
mcopy -i "$work/p1.img" "$work/boot/loader.cfg" ::EFI/BOOT/grub.cfg
for f in menu.cfg version SHA256SUMS; do mcopy -i "$work/p1.img" "$work/boot/$f" "::EFI/thinclient/boot/current/$f"; done
rm -f "$work/grubenv"; grub-editenv "$work/grubenv" create
grub-editenv "$work/grubenv" set slot=A trial= tries=0 version_a="$version" version_b= boot_trial= boot_tries=0 sdboot=on
mcopy -i "$work/p1.img" "$work/grubenv" ::EFI/debian/grubenv
# P223: systemd-boot's menu (loader/loader.conf, loader/entries/) and slot A's kernel and start-up image beside it
mkdir -p "$work/sd"; python3 "$sdlib" stick "$work/sd" "$version" "$boot_name" "$work/boot/cmdline"
mmd -i "$work/p1.img" ::loader ::loader/entries ::EFI/thinclient/slots ::EFI/thinclient/slots/A
mcopy -i "$work/p1.img" "$work/sd/loader/loader.conf" ::loader/loader.conf
for f in "$work/sd/loader/entries/"*.conf; do mcopy -i "$work/p1.img" "$f" "::loader/entries/$(basename "$f")"; done
mcopy -i "$work/p1.img" "$src/vmlinuz" "$src/initrd.img" ::EFI/thinclient/slots/A/
# P221: GRUB's BIOS modules, for what the BIOS loader does not carry itself (it loads them from its prefix).
mmd -i "$work/p1.img" ::EFI/debian/i386-pc
mcopy -i "$work/p1.img" "$pcgrub"/*.mod "$pcgrub"/*.lst ::EFI/debian/i386-pc/
if [ -n "$signed_list" ]; then   # the release-stick mark, one of three (see --signed-list)
  printf 'release stick, made with the signed list of %s\n' "$version" > "$work/release-stick"
  mcopy -i "$work/p1.img" "$work/release-stick" ::EFI/thinclient/release-stick
fi
put 1

# 7 (P221): core.img into the gap and the start code into the protective MBR.
dd if="$work/core.img" of="$img" bs=512 seek="$core_start" conv=notrunc status=none
dd if="$work/boot.img" of="$img" bs=1 count=440 conv=notrunc status=none   # the start code only: the table stays
if [ -n "$pmbr_active" ]; then printf '\200' | at "$img" 446; fi

# 2: slot A. 3: slot B, empty. 4: data.
mkslot() { # number label populate-dir-or-empty
  truncate -s "$(( $(size "$1") * 512 ))" "$work/p$1.img"
  if [ -n "$3" ]; then mke2fs -q -t ext4 -L "$2" -d "$3" -E root_owner=0:0 "$work/p$1.img"
  else mke2fs -q -t ext4 -L "$2" "$work/p$1.img"; fi
  put "$1"
}
mkdir -p "$work/a/live"
cp "$src/vmlinuz" "$src/initrd.img" "$work/a/"
cp "$src/filesystem.squashfs" "$work/a/live/"
printf '%s\n' "$version" > "$work/a/version"
# P296 follow-up (owner, 20 December 2026): the short number the start menu shows (v1.N, or "v1.N test" for a build
# that is not in versions.txt), beside the build ID
python3 "$here/rootfs/usr/local/lib/thinclient/tcshort.py" show "$version" --list "$here/versions.txt" > "$work/a/short-version"
cp "$src/install.tar" "$work/a/install.tar"   # the slot's own install files: TC_INSTALL is refreshed from the good slot
cp "$src/boot.tar" "$work/a/boot.tar"         # the slot's own boot files (P222), as an update brings them
if [ -n "$signed_list" ]; then cp "$signed_list/latest.json" "$signed_list/latest.json.sig" "$work/a/"; fi   # P221
mkdir -p "$work/b"
if [ -n "$signed_list" ]; then cp "$work/release-stick" "$work/a/"; cp "$work/release-stick" "$work/b/"; fi
mkslot 2 TC_A "$work/a"
if [ -n "$signed_list" ]; then mkslot 3 TC_B "$work/b"; else mkslot 3 TC_B ""; fi
mkdir -p "$work/d"; printf '%s\n' "$wifi" > "$work/d/wifi-name"
if [ -n "$authkey" ]; then
  [ -s "$authkey" ] || die "--authkey-file: $authkey is empty or missing"
  install -m 600 "$authkey" "$work/d/tailnet-authkey"   # never printed
fi
mkslot 4 TC_DATA "$work/d"

# 6: the install drive (P218). FAT32, so Windows reads it; filled from the bundle as it is. A release stick's bundle
# carries the signed list and the mark in live/, beside the system files the installers copy.
if [ -n "$signed_list" ]; then
  cp "$signed_list/latest.json" "$signed_list/latest.json.sig" "$work/release-stick" "$work/install/live/"
fi
truncate -s "$(( $(size 6) * 512 ))" "$work/p6.img"
mkfs.vfat -F 32 -n TC_INSTALL "$work/p6.img" >/dev/null
mcopy -s -i "$work/p6.img" "$work/install/"* ::/
put 6

( cd "$src" && sha256sum stick.img > stick.img.sha256 )
# P239: the download, compressed; stick_xz.py keeps it only when it unpacks to the image just written.
if [ -n "$xz" ]; then python3 "$here/stick_xz.py" compress "$src" || die "stick.img.xz was not made"; fi
echo "== stick image $(du -h "$img" | cut -f1) at $img (slot A = $version; TC_INSTALL ${install_mb} MB, bundle ${bundle_mb} MB; BIOS loader ${core_sectors} sectors; slot A $([ -n "$signed_list" ] && echo "with its signed list" || echo "without a signed list: unverified until its first good start online"))"
