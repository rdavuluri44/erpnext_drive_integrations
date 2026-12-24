#!/bin/bash
# Build the build VM's own system image (P279) inside the thin client's pinned Debian container, so the build host
# needs only Docker.
#
#   sudo ./build_builder.sh --out DIR [--version VERSION]
#
# Writes DIR/VERSION/{vmlinuz,initrd.img,system.qcow2,packages.txt,build-info.json,SHA256SUMS}. Then
# builder_manifest.py --out DIR --version VERSION --gpg-key KEYID writes the signed list; publish DIR/latest.json,
# DIR/latest.json.sig and DIR/VERSION/ at <update_url>/builder/ (see the thin-client README, "The build VM").
# Runs privileged because mmdebstrap mounts /proc and /dev inside the new system; nothing else is shared with the
# host but this module (read-only) and the output folder. Written with AI assistance (Claude Code).
set -euo pipefail
die() { echo "build_builder.sh: $*" >&2; exit 1; }
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
module=$(dirname "$here")
out='' version=''
while [ $# -gt 0 ]; do
  case "$1" in
    --out) out=$2; shift 2 ;;
    --version) version=$2; shift 2 ;;
    *) die "unknown argument $1 (use --out, --version)" ;;
  esac
done
[ -n "$out" ] || die "usage: build_builder.sh --out DIR [--version VERSION]"
# The same pinned container as the thin-client image (one pin to keep current).
image=$(sed -n "s/^IMAGE='\(.*\)'$/\1/p" "$module/build_in_container.sh")
[ -n "$image" ] || die "the container pin was not found in build_in_container.sh"
commit=$(git -C "$here" rev-parse --short=7 HEAD 2>/dev/null || echo local)
[ -n "$version" ] || version="$(date -u +%Y%m%d)-$commit"
[[ "$version" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]] || die "version: letters, digits, dot, dash, underscore"
epoch=${SOURCE_DATE_EPOCH:-$(git -C "$here" log -1 --format=%ct 2>/dev/null || date +%s)}
mkdir -p "$out" && chmod 700 "$out" && out=$(readlink -f "$out")
snapshot=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1]))["debian"]
print(d["mirror_base"].rstrip("/") + "/debian/" + d["snapshot"])' "$here/builder-lock.json")

docker run --rm --privileged --network host \
  -e SOURCE_DATE_EPOCH="$epoch" -e TC_TOOLS_MIRROR="$snapshot" -e BUILDER_VERSION="$version" \
  -e BUILDER_COMMIT="$commit" \
  -v "$module:/module:ro" -v "$out:/out" \
  "$image" bash -euo pipefail -c '
    rm -f /etc/apt/sources.list.d/debian.sources
    # Plain HTTP for this first step only: the slim image has no CA certificates yet; apt checks the signatures.
    echo "deb [check-valid-until=no] ${TC_TOOLS_MIRROR/#https:/http:} trixie main" > /etc/apt/sources.list
    apt-get -q update >/dev/null
    apt-get -q install -y --no-install-recommends mmdebstrap e2fsprogs qemu-utils python3 ca-certificates \
      debian-archive-keyring unzip >/dev/null
    /module/buildvm/build_builder_inside.sh /out "$BUILDER_VERSION"'
echo "built $out/$version"
