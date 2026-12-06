#!/bin/bash
# Build the diskless thin-client image (P166): Debian 13 with live-boot, cage and Chromium, packed into one
# squashfs that the thin client loads whole into memory.
#
#   sudo ./build.sh --profile PROFILE.json --out DIR [--version VERSION]
#
# Runs as root on a Debian or Ubuntu host with mmdebstrap, squashfs-tools, python3 and debian-archive-keyring
# (build_in_container.sh runs it in a pinned Debian container instead). Packages come from the Debian snapshot named
# in the profile, so the same profile and commit give the same package versions.
#
# Writes into DIR (mode 700; the image holds the profile's private values, such as printer addresses):
#   VERSION/vmlinuz, initrd.img, filesystem.squashfs, boot.ipxe, packages.txt, build-info.json, SHA256SUMS
#   tftp/undionly.kpxe, tftp/ipxe.efi              (from Debian's ipxe package, same snapshot)
#   server/dnsmasq-thinclient.conf, thinclient-dnsmasq.service, thinclient-http.conf, thinclient-http.service,
#   nginx-thinclient.conf (the same location block for an existing nginx), thinclient-firewall (boot.firewall)
set -euo pipefail

die() { echo "build.sh: $*" >&2; exit 1; }
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
profile='' out='' version=''
while [ $# -gt 0 ]; do
  case "$1" in
    --profile) profile=$2; shift 2 ;;
    --out) out=$2; shift 2 ;;
    --version) version=$2; shift 2 ;;
    *) die "unknown argument $1 (use --profile, --out, --version)" ;;
  esac
done
[ -n "$profile" ] && [ -n "$out" ] || die "usage: build.sh --profile PROFILE.json --out DIR [--version VERSION]"
[ "$(id -u)" = 0 ] || die "run as root (mmdebstrap needs it to build the system)"
for tool in mmdebstrap mksquashfs python3 dpkg-deb sha256sum; do
  command -v "$tool" >/dev/null || die "$tool is missing (apt install mmdebstrap squashfs-tools python3)"
done
if [ -z "$version" ]; then
  commit=$(git -C "$here" rev-parse --short=7 HEAD 2>/dev/null || echo local)
  version="$(date -u +%Y%m%d)-$commit"
fi
if [ -z "${SOURCE_DATE_EPOCH:-}" ]; then
  SOURCE_DATE_EPOCH=$(git -C "$here" log -1 --format=%ct 2>/dev/null || date +%s)
fi
export SOURCE_DATE_EPOCH

started=$(date +%s)
work=$(mktemp -d "${TMPDIR:-/var/tmp}/thinclient.XXXXXX")
chmod 700 "$work"
cleanup() { rm -rf "$work"; }
trap cleanup EXIT

python3 "$here/thinclient.py" render --profile "$profile" --out "$work/render" --version "$version"
# shellcheck disable=SC1091
. "$work/render/build.env"

mapfile -t sources <<< "$TC_SOURCES"
root="$work/root"
echo "== Debian $TC_SUITE system ($(echo "$TC_PACKAGES" | tr ',' '\n' | wc -l) packages asked for)"
mmdebstrap --variant=minbase --mode=root --format=directory \
  --aptopt='Acquire::Check-Valid-Until "false"' \
  --aptopt='APT::Install-Recommends "false"' \
  --aptopt='Acquire::Retries "3"' \
  --dpkgopt='path-exclude=/usr/share/man/*' \
  --dpkgopt='path-exclude=/usr/share/info/*' \
  --dpkgopt='path-exclude=/usr/share/doc/*' \
  --dpkgopt='path-include=/usr/share/doc/*/copyright' \
  --dpkgopt='path-exclude=/usr/share/locale/*' \
  --dpkgopt='path-include=/usr/share/locale/locale.alias' \
  --include="$TC_PACKAGES" \
  --customize-hook="'$here/customize.sh' \"\$1\" '$work'" \
  "$TC_SUITE" "$root" "${sources[@]}"

mkdir -p "$out"
chmod 700 "$out"
dest="$out/$version"
rm -rf "$dest"
mkdir -p "$dest" "$out/tftp" "$out/server"
cp "$root"/boot/vmlinuz-* "$dest/vmlinuz"
cp "$root"/boot/initrd.img-* "$dest/initrd.img"
cp "$work/packages.txt" "$dest/packages.txt"
cp "$work/ipxe/usr/lib/ipxe/undionly.kpxe" "$work/ipxe/usr/lib/ipxe/ipxe.efi" "$out/tftp/"
cp "$work/render/server/http/$version/boot.ipxe" "$dest/boot.ipxe"
# Every boot-server file the profile renders (dnsmasq, nginx, units and, with boot.firewall, the firewall script).
rm -f "$out"/server/*
find "$work/render/server" -maxdepth 1 -type f -exec cp {} "$out/server/" \;
if [ -f "$out/server/thinclient-firewall" ]; then chmod 755 "$out/server/thinclient-firewall"; fi

echo "== squashfs ($TC_SQUASHFS_OPTIONS)"
# shellcheck disable=SC2086
mksquashfs "$root" "$dest/filesystem.squashfs" -noappend -no-progress -quiet $TC_SQUASHFS_OPTIONS \
  -xattrs-exclude '^system[.]posix_acl' -wildcards -e 'boot/*' 'proc/*' 'sys/*' 'dev/*' 'run/*' 'tmp/*'

(cd "$dest" && sha256sum vmlinuz initrd.img filesystem.squashfs boot.ipxe > SHA256SUMS)
python3 - "$dest" "$version" "$TC_SUITE" "$started" "$root" <<'PY'
import json, os, sys, time
dest, version, suite, started, root = sys.argv[1:]
size = lambda name: os.path.getsize(os.path.join(dest, name))
installed = 0
for d, _, files in os.walk(root):
    for f in files:
        p = os.path.join(d, f)
        if not os.path.islink(p):
            installed += os.path.getsize(p)
info = {
    'version': version, 'suite': suite,
    'source_date_epoch': int(os.environ['SOURCE_DATE_EPOCH']),
    'bytes': {n: size(n) for n in ('vmlinuz', 'initrd.img', 'filesystem.squashfs')},
    'installed_bytes': installed,
    'build_seconds': int(time.time()) - int(started),
}
with open(os.path.join(dest, 'build-info.json'), 'w') as fh:
    json.dump(info, fh, indent=2)
mb = lambda b: f'{b / 1e6:.0f} MB'
print('== built', version, '| squashfs', mb(info['bytes']['filesystem.squashfs']), '| initrd',
      mb(info['bytes']['initrd.img']), '| kernel', mb(info['bytes']['vmlinuz']), '| system unpacked', mb(installed),
      '|', info['build_seconds'], 's')
PY
