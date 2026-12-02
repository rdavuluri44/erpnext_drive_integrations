#!/bin/bash
# Build the thin-client image inside a pinned Debian container (P166), so the build host only needs Docker.
#
#   sudo ./build_in_container.sh --profile PROFILE.json --out DIR [--version VERSION]
#
# The container's own tools (mmdebstrap, squashfs-tools) come from the same Debian snapshot as the image. It runs
# privileged because mmdebstrap mounts /proc and /dev inside the new system; nothing else is shared with the host
# but this module (read-only), the profile (read-only) and the output folder.
set -euo pipefail
IMAGE='debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0'
die() { echo "build_in_container.sh: $*" >&2; exit 1; }
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
profile='' out='' version=''
while [ $# -gt 0 ]; do
  case "$1" in
    --profile) profile=$(readlink -f "$2"); shift 2 ;;
    --out) out=$2; shift 2 ;;
    --version) version=$2; shift 2 ;;
    *) die "unknown argument $1" ;;
  esac
done
[ -f "$profile" ] && [ -n "$out" ] || die "usage: build_in_container.sh --profile PROFILE.json --out DIR [--version V]"
mkdir -p "$out" && chmod 700 "$out" && out=$(readlink -f "$out")
python3 "$here/thinclient.py" check --profile "$profile" >/dev/null
snapshot=$(python3 -c 'import json,sys; sys.path.insert(0, sys.argv[2]); import thinclient as t
s = t.check_profile(json.load(open(sys.argv[1]))); d = s["debian"]
print(d["mirror_base"].rstrip("/") + "/debian/" + d["snapshot"] if d["snapshot"] else "http://deb.debian.org/debian")' \
  "$profile" "$here")
commit=$(git -C "$here" rev-parse --short=7 HEAD 2>/dev/null || echo local)
[ -n "$version" ] || version="$(date -u +%Y%m%d)-$commit"
epoch=${SOURCE_DATE_EPOCH:-$(git -C "$here" log -1 --format=%ct 2>/dev/null || date +%s)}

docker run --rm --privileged --network host \
  -e SOURCE_DATE_EPOCH="$epoch" -e TC_TOOLS_MIRROR="$snapshot" \
  -v "$here:/module:ro" -v "$profile:/profile.json:ro" -v "$out:/out" \
  "$IMAGE" bash -euo pipefail -c '
    rm -f /etc/apt/sources.list.d/debian.sources
    # Plain HTTP for this first step only: the slim image has no CA certificates yet; apt checks the signatures.
    echo "deb [check-valid-until=no] ${TC_TOOLS_MIRROR/#https:/http:} trixie main" > /etc/apt/sources.list
    apt-get -q update >/dev/null
    apt-get -q install -y --no-install-recommends mmdebstrap squashfs-tools python3 ca-certificates \
      debian-archive-keyring gpg >/dev/null
    /module/build.sh --profile /profile.json --out /out --version "'"$version"'"'
