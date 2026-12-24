#!/bin/bash
# The build VM's image, inside the build container (P279; build_builder.sh runs it). $1 the output folder, $2 the
# version. The system is one ext4 filesystem made with mkfs.ext4 -d (no loop devices, no partition table), packed as
# a compressed qcow2; the thin client boots it by direct kernel boot with the kernel and start-up image beside it.
set -euo pipefail
out=${1:?output folder} version=${2:?version}
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
lock="$here/builder-lock.json"
die() { echo "build_builder_inside.sh: $*" >&2; exit 1; }
# A value of the lock by its dotted path (a list is joined with commas).
read_lock() { python3 -c 'import json,sys
v = json.load(open(sys.argv[1]))
for part in sys.argv[2].split("."): v = v[part]
print(",".join(v) if isinstance(v, list) else str(v).rstrip("/"))' "$lock" "$1"; }

suite=$(read_lock debian.suite)
base=$(read_lock debian.mirror_base)
snap=$(read_lock debian.snapshot)
kernel=$(read_lock kernel_package)
packages=$(read_lock packages)
system_gb=$(read_lock system_gb)

work=$(mktemp -d /var/tmp/builder.XXXXXX)
trap 'rm -rf "${work:?}"' EXIT
root="$work/root"
target="$out/$version"
[ -e "$target" ] && die "$target is there already: give another --version or move it away"
mkdir -p "$target"

echo "== Debian $suite ($snap) for the build VM"
started=$(date +%s)
mmdebstrap --variant=minbase --mode=root --format=directory \
  --aptopt='Acquire::Check-Valid-Until "false"' \
  --aptopt='APT::Install-Recommends "false"' \
  --aptopt='Acquire::Retries "3"' \
  --dpkgopt='path-exclude=/usr/share/man/*' \
  --dpkgopt='path-exclude=/usr/share/locale/*' \
  --dpkgopt='path-include=/usr/share/locale/locale.alias' \
  --dpkgopt='path-exclude=/usr/share/info/*' \
  --include="$kernel,$packages" \
  --customize-hook="BUILDER_LOCK='$lock' '$here/customize_builder.sh' \"\$1\"" \
  "$suite" "$root" \
  "deb $base/debian/$snap $suite main" \
  "deb $base/debian-security/$snap $suite-security main"

echo "== kernel and start-up image"
kver=$(ls "$root/lib/modules" | sort -V | tail -1)
[ -n "$kver" ] || die "no kernel in the system"
cp "$root/boot/vmlinuz-$kver" "$target/vmlinuz"
cp "$root/boot/initrd.img-$kver" "$target/initrd.img"
for name in "boot/vmlinuz-$kver" "boot/initrd.img-$kver" vmlinuz initrd.img vmlinuz.old initrd.img.old; do
  rm -f "${root:?}/$name"
done
chroot "$root" dpkg-query -W -f '${Package}\t${Version}\n' > "$target/packages.txt"
unpacked=$(du -sb "$root" | cut -f1)

echo "== the system disk (${system_gb} GB, ext4, compressed qcow2)"
truncate -s "${system_gb}G" "$work/system.raw"
mkfs.ext4 -q -L builder-system -m 0 -E root_owner=0:0 -d "$root" "$work/system.raw"
qemu-img convert -c -O qcow2 "$work/system.raw" "$target/system.qcow2"
rm -f "${work:?}/system.raw"

python3 - "$target" "$version" "$snap" "$kver" "$unpacked" "${BUILDER_COMMIT:-local}" "$started" <<'PY'
import json, os, sys, time
target, version, snap, kver, unpacked, commit, started = sys.argv[1:]
info = {'version': version, 'commit': commit, 'debian_snapshot': snap, 'kernel': kver,
        'unpacked_bytes': int(unpacked), 'seconds': int(time.time()) - int(started),
        'files': {n: os.path.getsize(os.path.join(target, n)) for n in ('vmlinuz', 'initrd.img', 'system.qcow2')}}
with open(os.path.join(target, 'build-info.json'), 'w', encoding='utf-8') as handle:
    json.dump(info, handle, indent=2)
    handle.write('\n')
print(json.dumps(info))
PY
(cd "$target" && sha256sum vmlinuz initrd.img system.qcow2 > SHA256SUMS)
echo "== done: $target"
