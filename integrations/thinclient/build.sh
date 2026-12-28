#!/bin/bash
# Build the thin-client system image (P166): Debian 13 with live-boot, cage and Chromium, packed into one
# squashfs that the thin client loads whole into memory from its USB stick or its desktop-option partition
# (build_stick.sh and build_desktop.sh pack it; network boot was retired on 7 December 2026).
#
#   sudo ./build.sh --profile PROFILE.json --out DIR [--version VERSION] [--cache DIR [--rebuild-base]]
#
# Three steps since P303 (owner, 19 December 2026):
#   base      mmdebstrap and stage 1 (customize-base.sh): the installed Debian system, package-only work. With --cache
#             it is kept in DIR/base/KEY/ (tcbase.py key) and reused by every build with the same key, after a check
#             against its file manifest; it is made again when the key changes, when it is older than 7 days, and with
#             --rebuild-base (every full test round). Without --cache it is made in the work folder, as before.
#   assemble  a copy of the base, then stage 2 (customize.sh: our files, users, services, keyrings, the start-up
#             image), which may not change packages (checked against the base's record)
#   pack      the squashfs, as before
#
# Runs as root on a Debian or Ubuntu host with mmdebstrap, squashfs-tools, python3 and debian-archive-keyring
# (build_in_container.sh runs it in a pinned Debian container instead). Packages come from the Debian snapshot named
# in the profile, so the same profile and commit give the same package versions.
#
# Writes into DIR (mode 700; the image holds the profile's private values, such as printer addresses):
#   VERSION/vmlinuz, initrd.img, filesystem.squashfs, stick-cmdline.txt, boot-name.txt, packages.txt, build-info.json, SHA256SUMS
set -euo pipefail

die() { echo "build.sh: $*" >&2; exit 1; }
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
profile='' out='' version='' cache='' rebuild_base=''
while [ $# -gt 0 ]; do
  case "$1" in
    --profile) profile=$2; shift 2 ;;
    --out) out=$2; shift 2 ;;
    --version) version=$2; shift 2 ;;
    --cache) cache=$2; shift 2 ;;
    --rebuild-base) rebuild_base=1; shift ;;
    *) die "unknown argument $1 (use --profile, --out, --version, --cache, --rebuild-base)" ;;
  esac
done
[ -n "$profile" ] && [ -n "$out" ] || die "usage: build.sh --profile PROFILE.json --out DIR [--version VERSION]"
[ "$(id -u)" = 0 ] || die "run as root (mmdebstrap needs it to build the system)"
[ -z "$rebuild_base" ] || [ -n "$cache" ] || die "--rebuild-base needs --cache"
for tool in mmdebstrap mksquashfs python3 dpkg-deb sha256sum unshare; do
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
# P236: the personal profile's block list (adult, gambling, malware), from the pinned release, each file checked.
python3 "$here/blocklist.py" build --dest "$work/render/rootfs/usr/share/thinclient/personal/blocklist"
# Bitwarden in Personal (owner, 28 December 2026): the extension's open-source build from the pinned release, checked,
# packed for Chromium's policy install from the image (TC_BITWARDEN_FROM: a folder with the two files already fetched).
python3 "$here/bitwarden.py" build --dest "$work/render/rootfs/usr/share/thinclient/personal/bitwarden" \
  ${TC_BITWARDEN_FROM:+--from "$TC_BITWARDEN_FROM"}
# shellcheck disable=SC1091
. "$work/render/build.env"

mapfile -t sources <<< "$TC_SOURCES"
root="$work/root"
echo "== Debian $TC_SUITE system ($(echo "$TC_PACKAGES" | tr ',' '\n' | wc -l) packages asked for)"
# The base's key: everything that goes into it (tcbase.py key_document). base.env holds the only values stage 1 reads.
mkdir -p "$work/basework"; chmod 700 "$work/basework"
key=$(python3 "$here/tcbase.py" key --env "$work/render/build.env" --base-script "$here/customize-base.sh" \
  --builder "${TC_BUILDER_IMAGE:-host}" --tools-mirror "${TC_TOOLS_MIRROR:-}" --epoch "$SOURCE_DATE_EPOCH" \
  --out "$work/key.json" --base-env "$work/basework/base.env")
base_epoch=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["document"]["base_epoch"])' "$work/key.json")
mapfile -d '' -t mmopts < <(python3 "$here/tcbase.py" mmopts)
if [ -n "$cache" ]; then
  mkdir -p "$cache/base"; chmod 700 "$cache" "$cache/base"
  base="$cache/base/$key"
else
  base="$work/base"
fi
echo "== base $key"
use_base=''
if [ -n "$cache" ] && [ -z "$rebuild_base" ] && [ -f "$base/base.json" ] && [ ! -e "$base/BAD" ]; then
  verified=0; python3 "$here/tcbase.py" verify --base "$base" || verified=$?
  case "$verified" in
    0) use_base=1; echo "== base: cached, checked (built $(date -u -d "@$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["built_at"])' "$base/base.json")" +%FT%TZ))" ;;
    4) echo "== base: older than 7 days, made again" ;;
    *) die "the cached base $key is not its record (marked bad); run again to make a new one" ;;
  esac
fi
if [ -z "$use_base" ]; then
  previous=''
  [ -f "$base/base.json" ] && [ ! -e "$base/BAD" ] && previous=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["manifest_sha256"])' "$base/base.json")
  rm -rf "$base.tmp"; mkdir -p "$base.tmp"; chmod 700 "$base.tmp"
  base_started=$(date +%s)
  # Our own Debian packages (thinclient.py OWN_DEBS) go to stage 1 through basework; it checks each SHA-256.
  mkdir -p "$work/basework/debs"
  while read -r _ path; do
    [ -z "$path" ] || cp "$here/$path" "$work/basework/debs/"
  done <<< "$TC_OWN_DEBS"
  # Stage 1 sees only base.env: its environment holds nothing else, and our files (render/) are hidden behind an
  # empty folder in a private mount namespace while it runs.
  env -i PATH="$PATH" HOME=/root LANG=C.UTF-8 SOURCE_DATE_EPOCH="$base_epoch" TMPDIR="${TMPDIR:-/var/tmp}" \
    unshare --mount --propagation private bash -euo pipefail -c '
      mount -t tmpfs -o size=1m,mode=700 none "$1"; shift
      exec "$@"' _ "$work/render" \
    mmdebstrap "${mmopts[@]}" --include="$TC_PACKAGES" \
      --customize-hook="'$here/customize-base.sh' \"\$1\" '$work/basework'" \
      "$TC_SUITE" "$base.tmp/root" "${sources[@]}"
  python3 "$here/tcbase.py" record --base "$base.tmp" --key-json "$work/key.json" --seconds $(( $(date +%s) - base_started ))
  if [ -n "$previous" ]; then
    now=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["manifest_sha256"])' "$base.tmp/base.json")
    if [ "$now" = "$previous" ]; then echo "== base: made again with the same key: same manifest as before"
    else echo "== base: WARNING made again with the same key but a different manifest (the snapshot or a download is not as pinned)"; fi
  fi
  rm -rf "$base"; mv "$base.tmp" "$base"
fi
if [ -n "$cache" ]; then python3 "$here/tcbase.py" prune --cache "$cache" --keep "$key"; fi

echo "== assemble: a copy of the base, then our part (stage 2)"
cp -a --reflink=auto "$base/root" "$root"
# What mmdebstrap gives its hooks: /proc, /sys and /dev in the system, here in a private mount namespace (gone with it).
unshare --mount --propagation private bash -euo pipefail -c '
  r=$1; shift
  mount -t proc proc "$r/proc"; mount -t sysfs sysfs "$r/sys"; mount --bind /dev "$r/dev"
  exec "$@"' _ "$root" "$here/customize.sh" "$root" "$work"
python3 "$here/tcbase.py" same-packages --base "$base" --root "$root"

mkdir -p "$out"
chmod 700 "$out"
dest="$out/$version"
rm -rf "$dest"
mkdir -p "$dest"
cp "$root"/boot/vmlinuz-* "$dest/vmlinuz"
cp "$root"/boot/initrd.img-* "$dest/initrd.img"
cp "$work/packages.txt" "$dest/packages.txt"
cp "$work/render/stick-cmdline.txt" "$dest/stick-cmdline.txt"
cp "$work/render/boot-name.txt" "$dest/boot-name.txt"   # the boot menus' name (brand_name, P206)

echo "== squashfs ($TC_SQUASHFS_OPTIONS)"
# shellcheck disable=SC2086
mksquashfs "$root" "$dest/filesystem.squashfs" -noappend -no-progress -quiet $TC_SQUASHFS_OPTIONS \
  -xattrs-exclude '^system[.]posix_acl' -wildcards -e 'boot/*' 'proc/*' 'sys/*' 'dev/*' 'run/*' 'tmp/*'

cp "$work/key.json" "$dest/base-key.json"   # P303: the base's key document (no secret: packages, sources, pins)
(cd "$dest" && sha256sum vmlinuz initrd.img filesystem.squashfs > SHA256SUMS)
python3 - "$dest" "$version" "$TC_SUITE" "$started" "$root" "$base/base.json" "$([ -n "$use_base" ] && echo cached || echo made)" <<'PY'
import json, os, sys, time
dest, version, suite, started, root, base_record, base_how = sys.argv[1:]
base = json.load(open(base_record))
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
    # P303: the base this image was assembled on; anyone can make it again from the repository and the snapshot
    # and compare the manifest hash.
    'base': {'key': base['key'], 'manifest_sha256': base['manifest_sha256'], 'how': base_how,
             'built_at': base['built_at'], 'build_seconds': base.get('build_seconds')},
}
with open(os.path.join(dest, 'build-info.json'), 'w') as fh:
    json.dump(info, fh, indent=2)
mb = lambda b: f'{b / 1e6:.0f} MB'
print('== built', version, '| squashfs', mb(info['bytes']['filesystem.squashfs']), '| initrd',
      mb(info['bytes']['initrd.img']), '| kernel', mb(info['bytes']['vmlinuz']), '| system unpacked', mb(installed),
      '|', info['build_seconds'], 's | base', base['key'][:12], base_how)
PY
