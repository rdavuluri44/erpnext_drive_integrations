#!/bin/bash
# Make the install bundle (P195, owner 7 December 2026; built into the stick since P218, owner 10 December 2026: "we'll
# not have a separate efi folder for download now. i'll get just a usb stick image and thats it"). build_stick.sh runs
# this and puts the bundle on the stick's TC_INSTALL partition, where Windows and Linux see it as a drive; it is no
# longer handed out on its own.
#
#   sudo ./build_desktop.sh --out DIR --version VERSION [--menu-seconds 5] [--dest FOLDER]
#
# Writes FOLDER (default DIR/VERSION/desktop/): efi/ (Debian's Microsoft-signed shim, signed grub, the boot menu), live/
# (kernel, start-up image, system image), install.cmd, install-thinclient.ps1, uninstall-thinclient.ps1, README.txt,
# boot-guard.ps1 and tcdisk.cs (P305),
# linux/ and SHA256SUMS. No key and no secret: the first join of each desktop is approved by an administrator with the
# code it shows (approve-thinclient.sh).
# --menu-seconds: how long the menu waits before the thin client starts (0 to 30) when the signed settings do not say
# (boot_menu.seconds); every other system the PC has gets a line in the menu. P313 (owner, 20 December 2026): 5, the
# default (as the signed setting's), so the PC's list shows from its first start; 0 keeps it hidden until Space.
# Runs as root on a Debian host with shim-signed and grub-efi-amd64-signed (stick_in_container.sh runs it, through
# build_stick.sh, in a pinned Debian container).
set -euo pipefail
die() { echo "build_desktop.sh: $*" >&2; exit 1; }
out='' version='' seconds=5 dest=''
while [ $# -gt 0 ]; do
  case "$1" in
    --out) out=$2; shift 2 ;;
    --version) version=$2; shift 2 ;;
    --menu-seconds) seconds=$2; shift 2 ;;
    --dest) dest=$2; shift 2 ;;
    *) die "unknown argument $1" ;;
  esac
done
[ -n "$out" ] && [ -n "$version" ] || die "usage: build_desktop.sh --out DIR --version VERSION [--menu-seconds N] [--dest FOLDER]"
case "$seconds" in ''|*[!0-9]*) die "--menu-seconds: a whole number from 0 to 30" ;; esac
[ "$seconds" -ge 0 ] && [ "$seconds" -le 30 ] || die "--menu-seconds: 0 to 30"
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
src="$out/$version"
for f in vmlinuz initrd.img filesystem.squashfs stick-cmdline.txt; do [ -f "$src/$f" ] || die "$src/$f is missing (build.sh writes it)"; done
shim=/usr/lib/shim/shimx64.efi.signed; mm=/usr/lib/shim/mmx64.efi.signed
# P223: shim's second stage (grubx64.efi, the name shim starts) is Debian's signed systemd-boot
sdboot=/usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed
for f in "$shim" "$mm" "$sdboot"; do [ -e "$f" ] || die "$f is missing (apt install shim-signed systemd-boot-efi-amd64-signed)"; done
command -v python3 >/dev/null || die "python3 is missing (it writes systemd-boot's menu)"

dest=${dest:-$src/desktop}
rm -rf "$dest"; mkdir -p "$dest/efi" "$dest/live"
cp "$shim" "$dest/efi/shimx64.efi"; cp "$mm" "$dest/efi/mmx64.efi"; cp "$sdboot" "$dest/efi/grubx64.efi"
# The menu names its own slot folder (live-media-path=/live or /live-b), so the stick's folder is taken out here.
cmdline=$(sed -e 's/ *live-media-path=[^ ]*//g' "$src/stick-cmdline.txt")
# The boot menu's name: always "Thin Client" (owner, 15 December 2026), whatever the build's boot-name.txt says
# (P206 named it by the profile's brand_name until then).
boot_name='Thin Client'
printf '%s' "$boot_name" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,31}$' || die "boot-name.txt: not a boot name"
sed -e "s|@CMDLINE@|$cmdline|" -e "s|@SECONDS@|$seconds|" -e "s|@NAME@|$boot_name|" "$here/templates/desktop-grub.cfg" \
  > "$dest/efi/grub.cfg"
# @DATA_UUID@ stays in the bundle's menu: the installer writes in the ID of the partition it made (or found).
grep -q '@DATA_UUID@' "$dest/efi/grub.cfg" || die "the menu template has no @DATA_UUID@"
# P223: systemd-boot's menu for the desktop: efi/loader.conf (to the EFI partition's \loader\) and efi/entries/ (to
# TC_DATA's \loader\entries\, systemd-boot's XBOOTLDR partition); the installers put in this PC's TC_DATA ID.
# P249: efi/esp-entries/ (lines for the EFI partition's \loader\entries\): since P313 Windows' own line again
# (tc-ow-windows; systemd-boot leaves it out where Windows is not there), so the first start's list shows "Windows".
printf '%s\n' "$cmdline" > "$dest/efi/cmdline"
TC_MENU_SECONDS=$seconds python3 "$here/rootfs/usr/local/lib/thinclient/tcsdboot.py" desktop "$dest/efi/sd" "$version" "$boot_name" "$dest/efi/cmdline"
mv "$dest/efi/sd/loader/loader.conf" "$dest/efi/loader.conf"; mv "$dest/efi/sd/loader/entries" "$dest/efi/entries"
mv "$dest/efi/sd/esp-entries" "$dest/efi/esp-entries"; rm -rf "$dest/efi/sd" "$dest/efi/cmdline"
grep -q '@DATA_UUID@' "$dest/efi/entries/tc-z1-good-A.conf" || die "systemd-boot's entry has no @DATA_UUID@"
cp "$src/vmlinuz" "$src/initrd.img" "$src/filesystem.squashfs" "$dest/live/"
# P296 follow-up: the short number the start menu shows (v1.N, or "v1.N test"), beside the system
python3 "$here/rootfs/usr/local/lib/thinclient/tcshort.py" show "$version" --list "$here/versions.txt" > "$dest/live/short-version"
cp "$here/windows/install-thinclient.ps1" "$here/windows/uninstall-thinclient.ps1" "$here/windows/README.txt" "$dest/"
cp "$here/windows/boot-guard.ps1" "$here/windows/tcdisk.cs" "$dest/"   # P305: the start-order guard and TC_DATA's disk helper
cp -r "$here/linux" "$dest/linux"   # the Linux PC's install and uninstall scripts and README (run from the bundle folder)
printf '%s\n' "$version" > "$dest/version"
printf '%s\n' "$boot_name" > "$dest/boot-name"   # the installers name the PC's boot entry with it (P206)
# live/short-version is not listed (20 December 2026): an online update brings no such file into a slot, and a stick
# fills TC_INSTALL's live/ from its slot; the screens take the number from the signed list first (tcshort.of_folder).
( cd "$dest" && find efi live version boot-name -type f ! -path live/short-version | sort | xargs sha256sum > SHA256SUMS )
# One click on Windows (owner, 8 December 2026): install.cmd runs the installer as administrator with this build's
# fingerprint (the SHA-256 of SHA256SUMS). It is not in SHA256SUMS itself; the fingerprint is also printed here and
# goes into the release record and the message to the administrator, the copy that proves a bundle unchanged.
sums=$(sha256sum "$dest/SHA256SUMS" | cut -d' ' -f1)
sed "s/@SUMS@/$sums/" "$here/windows/install.cmd" | sed 's/$/\r/' > "$dest/install.cmd"
echo "== install bundle fingerprint (SHA-256 of SHA256SUMS): $sums"
echo "== install bundle $(du -sh "$dest" | cut -f1) at $dest (version $version, menu $seconds s)"
