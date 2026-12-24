#!/bin/bash
# Make the USB stick image inside a pinned Debian container (P166), so the build host only needs Docker.
#
#   sudo ./stick_in_container.sh --out DIR --version VERSION [--slot-mb N] [--wifi-name NAME] [--authkey-file FILE]
#                                [--menu-seconds N] [--install-mb N] [--signed-list DIR] [--pmbr-active] [--xz]
#                                [--bundle-only] [--no-xz]
#
# --bundle-only (P303): only the install bundle (install.tar) and the boot set (boot.tar), no stick image: what a
# release needs from this step before its list is signed (about a minute instead of 10 to 15).
# The tools (gdisk, mtools, shim-signed, the signed systemd-boot, GRUB's BIOS files, xz) are installed once into a
# local tools image (tctools.sh, P303) from the same snapshot, so the signed boot files are the same bytes at every
# build of the same snapshot; the image's ID is printed.
#
# The stick image is the one download (P218, owner 10 December 2026): it carries the install bundle for Windows and
# Linux PCs on its TC_INSTALL partition (build_stick.sh runs build_desktop.sh inside the same container).
#
# DIR is build.sh's output folder; VERSION must already be built there. The signed boot files come from the same
# Debian snapshot as the image.
set -euo pipefail
IMAGE='debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0'
die() { echo "stick_in_container.sh: $*" >&2; exit 1; }
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
out='' version='' key='' list='' rest=()
while [ $# -gt 0 ]; do
  case "$1" in
    --out) out=$(readlink -f "$2"); shift 2 ;;
    --version) version=$2; shift 2 ;;
    --slot-mb|--wifi-name|--menu-seconds|--install-mb) rest+=("$1" "$2"); shift 2 ;;
    --authkey-file) key=$(readlink -f "$2"); rest+=(--authkey-file /key); shift 2 ;;
    --signed-list) list=$(readlink -f "$2"); rest+=(--signed-list /list); shift 2 ;;
    --pmbr-active) rest+=(--pmbr-active); shift ;;
    --xz) rest+=(--xz); shift ;;   # P239: also stick.img.xz (always with --signed-list)
    --bundle-only) rest+=(--bundle-only); shift ;;   # P303
    --no-xz) rest+=(--no-xz); shift ;;               # P303: test sticks only
    *) die "unknown argument $1" ;;
  esac
done
[ -d "$out/$version" ] || die "no built image at $out/$version"
mirror=${TC_TOOLS_MIRROR:-http://snapshot.debian.org/archive/debian/20261201T000000Z}
mounts=(-v "$here:/module:ro" -v "$out:/out")
[ -n "$key" ] && mounts+=(-v "$key:/key:ro")
[ -n "$list" ] && mounts+=(-v "$list:/list:ro")
# shellcheck source=tctools.sh
. "$here/tctools.sh"
tools=$(tc_tools_image stick "$IMAGE" "$mirror" gdisk dosfstools mtools e2fsprogs shim-signed \
  systemd-boot-efi-amd64-signed grub-common grub-pc-bin python3-minimal xz-utils ca-certificates)
echo "== stick tools image $tools"
docker run --rm --network host "${mounts[@]}" "$tools" \
  /module/build_stick.sh --out /out --version "$version" "${rest[@]}"
