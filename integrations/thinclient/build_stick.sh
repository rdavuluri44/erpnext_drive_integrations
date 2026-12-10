#!/bin/bash
# Make the USB stick image (P166, decided 6 December 2026): a built thin-client system (build.sh's VERSION folder)
# on a stick that boots any PC, with Secure Boot left on.
#
#   sudo ./build_stick.sh --out DIR --version VERSION [--slot-mb 1536] [--wifi-name NAME] [--authkey-file FILE]
#                         [--menu-seconds 5] [--install-mb N]
#
# --authkey-file (P194): a single-use key for the private network, put on the data partition (root-only). The PC
# joins with it at its first start and removes it; the node's state is then kept there, so later starts re-join
# without a key. Make one image per stick when a key is given: each key works once.
#
# Runs as root on a Debian host with gdisk, dosfstools, mtools, e2fsprogs, shim-signed and grub-efi-amd64-signed
# (stick_in_container.sh runs it in a pinned Debian container). Writes DIR/VERSION/stick.img (raw, write it to the
# stick with dd), stick.img.sha256 and install.tar (the install bundle without its system files, published with the
# update so sticks in use refresh their TC_INSTALL; stick_manifest.py lists it). The stick image is the one download
# (P218, owner 10 December 2026): the install bundle for Windows and Linux PCs is on it, not handed out separately.
# --menu-seconds: the installed PCs' menu wait when the signed settings do not say (1 to 30, default 5).
# --install-mb: TC_INSTALL's size; default the bundle's size plus a quarter and 64 MB, so a somewhat larger version
# still fits when an update refreshes it (256 to 4096).
#
# Layout (GPT; the Wi-Fi password is never stored; the node's state is only in the vault, partition 5):
#   1 TC_EFI   FAT32  Debian's Microsoft-signed shim and signed grub, grub.cfg and its small state file (grubenv)
#   2 TC_A     ext4   slot A: vmlinuz, initrd.img and filesystem.squashfs
#   3 TC_B     ext4   slot B: empty until the first update; the idle slot an update writes into
#   4 TC_DATA  ext4   small: the Wi-Fi name (not secret), the update log, the private-network node's state and,
#                     until the first start uses it, the node's single-use key (root-only)
#   5 TC_VAULT raw    small: left empty here; at the first start the PC makes it a LUKS2 vault sealed to its own
#                     TPM 2.0 and keeps the private-network node's state in it (owner, 7 December 2026), so the
#                     stick, or a copy of it, opens only in that PC
#   6 TC_INSTALL FAT32 (P218) the install bundle (install.cmd, the Windows and Linux scripts, efi/, live/, SHA256SUMS):
#                     a basic-data partition, so Windows and Linux show it as a drive and the installers run from it;
#                     GPT attribute 60 (read-only) so Windows does not write to it. The thin client never starts from
#                     it or reads it at a normal start; only the stick's install mode and its refresh after an update
#                     touch it. Nothing of the stick's identity is on it (no vault, no node state, no Wi-Fi name).
# The PC reads the system from the stick as it runs (no toram since 7 December 2026: a faster start), so the stick
# stays in while the thin client runs; pulling it stops the thin client.
# Slot choice: grubenv says which slot is good ("slot"); an update writes the idle slot and sets "trial" and "tries",
# and grub falls back to the good slot when the trial slot did not report success within two starts.
set -euo pipefail
die() { echo "build_stick.sh: $*" >&2; exit 1; }
out='' version='' slot_mb=1536 wifi='' authkey='' seconds=5 install_mb=''
while [ $# -gt 0 ]; do
  case "$1" in
    --out) out=$2; shift 2 ;;
    --version) version=$2; shift 2 ;;
    --slot-mb) slot_mb=$2; shift 2 ;;
    --wifi-name) wifi=$2; shift 2 ;;
    --authkey-file) authkey=$2; shift 2 ;;
    --menu-seconds) seconds=$2; shift 2 ;;
    --install-mb) install_mb=$2; shift 2 ;;
    *) die "unknown argument $1" ;;
  esac
done
[ -n "$out" ] && [ -n "$version" ] || die "usage: build_stick.sh --out DIR --version VERSION [--slot-mb N] [--wifi-name NAME]"
[ "$(id -u)" = 0 ] || die "run as root"
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
src="$out/$version"
for f in vmlinuz initrd.img filesystem.squashfs stick-cmdline.txt; do [ -f "$src/$f" ] || die "$src/$f is missing (build.sh writes it)"; done
for tool in sgdisk mkfs.vfat mmd mcopy mke2fs grub-editenv tar; do command -v "$tool" >/dev/null || die "$tool is missing"; done
shim=/usr/lib/shim/shimx64.efi.signed; mm=/usr/lib/shim/mmx64.efi.signed; grub=/usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed
for f in "$shim" "$mm" "$grub"; do [ -e "$f" ] || die "$f is missing (apt install shim-signed grub-efi-amd64-signed)"; done
case "$wifi" in *[!A-Za-z0-9._\ -]*) die "--wifi-name: letters, digits, space, dot, dash, underscore" ;; esac

work=$(mktemp -d "${TMPDIR:-/var/tmp}/stick.XXXXXX"); trap 'rm -rf "$work"' EXIT
cmdline=$(cat "$src/stick-cmdline.txt")
# The boot menu's name (brand_name in the profile, P206); a build made before it has none: ours.
boot_name=$(head -n1 "$src/boot-name.txt" 2>/dev/null || true); boot_name=${boot_name:-Unformat}
printf '%s' "$boot_name" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,31}$' || die "boot-name.txt: not a boot name"
# The install bundle (P218): made here, in this work folder, by the same script that made the separate download before.
"$here/build_desktop.sh" --out "$out" --version "$version" --menu-seconds "$seconds" --dest "$work/install"
# install.tar: the bundle without live/ (the stick copies those from its slot), the same bytes at every build.
( cd "$work/install" && find . -path ./live -prune -o -type f -print | sed 's|^\./||' | LC_ALL=C sort > "$work/install.list" &&
  tar --format=ustar --owner=0 --group=0 --numeric-owner --mtime=@315532800 -cf "$src/install.tar" -T "$work/install.list" )
bundle_mb=$(du -sm "$work/install" | cut -f1)
if [ -z "$install_mb" ]; then install_mb=$(( (bundle_mb * 5 / 4 + 64 + 63) / 64 * 64 )); fi
case "$install_mb" in ''|*[!0-9]*) die "--install-mb: a whole number from 256 to 4096" ;; esac
[ "$install_mb" -ge 256 ] && [ "$install_mb" -le 4096 ] || die "--install-mb: 256 to 4096"
[ "$install_mb" -ge $((bundle_mb + 16)) ] || die "--install-mb: the bundle needs $((bundle_mb + 16)) MB"
efi_mb=200 data_mb=64 vault_mb=64
img="$src/stick.img"
total=$((1 + efi_mb + 2 * slot_mb + data_mb + vault_mb + install_mb + 2))
rm -f "$img"; truncate -s "${total}M" "$img"
sgdisk -o -n "1:1M:+${efi_mb}M" -t 1:ef00 -c 1:TC_EFI \
       -n "2:0:+${slot_mb}M" -t 2:8300 -c 2:TC_A \
       -n "3:0:+${slot_mb}M" -t 3:8300 -c 3:TC_B \
       -n "4:0:+${data_mb}M" -t 4:8300 -c 4:TC_DATA        -n "5:0:+${vault_mb}M" -t 5:8309 -c 5:TC_VAULT \
       -n "6:0:+${install_mb}M" -t 6:0700 -c 6:TC_INSTALL -A 6:set:60 "$img" >/dev/null
# Each partition is made as a file and copied in at its offset: no loop devices, so this also runs unprivileged.
start() { sgdisk -i "$1" "$img" | awk '/First sector/ {print $3}'; }
size() { sgdisk -i "$1" "$img" | awk '/Partition size/ {print $3}'; }
put() { dd if="$work/p$1.img" of="$img" bs=512 seek="$(start "$1")" conv=notrunc status=none; }

# 1: EFI system partition. Debian's signed grub reads grub.cfg from EFI/debian; shim looks for grubx64.efi beside itself.
truncate -s "$(( $(size 1) * 512 ))" "$work/p1.img"
mkfs.vfat -F 32 -n TC_EFI "$work/p1.img" >/dev/null
mmd -i "$work/p1.img" ::EFI ::EFI/BOOT ::EFI/debian
mcopy -i "$work/p1.img" "$shim" ::EFI/BOOT/BOOTX64.EFI
mcopy -i "$work/p1.img" "$mm" ::EFI/BOOT/mmx64.efi
mcopy -i "$work/p1.img" "$grub" ::EFI/BOOT/grubx64.efi
sed -e "s|@CMDLINE@|$cmdline|" -e "s|@NAME@|$boot_name|" "$here/templates/stick-grub.cfg" > "$work/grub.cfg"
mcopy -i "$work/p1.img" "$work/grub.cfg" ::EFI/debian/grub.cfg
mcopy -i "$work/p1.img" "$work/grub.cfg" ::EFI/BOOT/grub.cfg
rm -f "$work/grubenv"; grub-editenv "$work/grubenv" create
grub-editenv "$work/grubenv" set slot=A trial= tries=0 version_a="$version" version_b=
mcopy -i "$work/p1.img" "$work/grubenv" ::EFI/debian/grubenv
put 1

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
cp "$src/install.tar" "$work/a/install.tar"   # the slot's own install files: TC_INSTALL is refreshed from the good slot
mkslot 2 TC_A "$work/a"
mkslot 3 TC_B ""
mkdir -p "$work/d"; printf '%s\n' "$wifi" > "$work/d/wifi-name"
if [ -n "$authkey" ]; then
  [ -s "$authkey" ] || die "--authkey-file: $authkey is empty or missing"
  install -m 600 "$authkey" "$work/d/tailnet-authkey"   # never printed
fi
mkslot 4 TC_DATA "$work/d"

# 6: the install drive (P218). FAT32, so Windows reads it; filled from the bundle as it is.
truncate -s "$(( $(size 6) * 512 ))" "$work/p6.img"
mkfs.vfat -F 32 -n TC_INSTALL "$work/p6.img" >/dev/null
mcopy -s -i "$work/p6.img" "$work/install/"* ::/
put 6

( cd "$src" && sha256sum stick.img > stick.img.sha256 )
echo "== stick image $(du -h "$img" | cut -f1) at $img (slot A = $version; TC_INSTALL ${install_mb} MB, bundle ${bundle_mb} MB)"
