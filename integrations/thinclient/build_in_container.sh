#!/bin/bash
# Build the thin-client image inside a pinned Debian container (P166), so the build host only needs Docker.
#
#   sudo ./build_in_container.sh --profile PROFILE.json --out DIR [--version VERSION] [--cache DIR [--rebuild-base]]
#
# --cache DIR (P303): keep the installed Debian base in DIR (root-only; on the build VM /srv/tc-cache) and reuse it
# while its key is unchanged (build.sh); --rebuild-base makes it again from scratch (every full test round).
#
# The container's own tools (mmdebstrap, squashfs-tools) come from the same Debian snapshot as the image, installed
# once into a local tools image (tctools.sh, P303) instead of at every run. It runs
# privileged because mmdebstrap mounts /proc and /dev inside the new system; nothing else is shared with the host
# but this module (read-only), the profile (read-only) and the output folder.
set -euo pipefail
IMAGE='debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0'
die() { echo "build_in_container.sh: $*" >&2; exit 1; }
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
profile='' out='' version='' cache='' rebuild=()
while [ $# -gt 0 ]; do
  case "$1" in
    --profile) profile=$(readlink -f "$2"); shift 2 ;;
    --out) out=$2; shift 2 ;;
    --version) version=$2; shift 2 ;;
    --cache) cache=$2; shift 2 ;;
    --rebuild-base) rebuild=(--rebuild-base); shift ;;
    *) die "unknown argument $1" ;;
  esac
done
[ -f "$profile" ] && [ -n "$out" ] || die "usage: build_in_container.sh --profile PROFILE.json --out DIR [--version V] [--cache DIR [--rebuild-base]]"
[ ${#rebuild[@]} = 0 ] || [ -n "$cache" ] || die "--rebuild-base needs --cache"
mkdir -p "$out" && chmod 700 "$out" && out=$(readlink -f "$out")
python3 "$here/thinclient.py" check --profile "$profile" >/dev/null
snapshot=$(python3 -c 'import json,sys; sys.path.insert(0, sys.argv[2]); import thinclient as t
s = t.check_profile(json.load(open(sys.argv[1]))); d = s["debian"]
print(d["mirror_base"].rstrip("/") + "/debian/" + d["snapshot"] if d["snapshot"] else "http://deb.debian.org/debian")' \
  "$profile" "$here")
commit=$(git -C "$here" rev-parse --short=7 HEAD 2>/dev/null || echo local)
[ -n "$version" ] || version="$(date -u +%Y%m%d)-$commit"
epoch=${SOURCE_DATE_EPOCH:-$(git -C "$here" log -1 --format=%ct 2>/dev/null || date +%s)}

# The deployment's logo (start_screen.logo_file, built in since 10 December 2026) is found next to the profile, as
# sign_settings.py finds it; only that one file is mounted, at the same place next to the container's profile.
logo=$(python3 -c 'import json,sys; print((json.load(open(sys.argv[1])).get("start_screen") or {}).get("logo_file") or "")' "$profile")
logo_mount=()
if [ -n "$logo" ]; then
  case "$logo" in /*) die "start_screen.logo_file: give it relative to the profile for a container build" ;; esac
  logo_src=$(readlink -f "$(dirname "$profile")/$logo")
  logo_dst=$(realpath -m "/p/$logo")
  [ -f "$logo_src" ] || die "start_screen.logo_file not found: $logo"
  case "$logo_dst" in /p/*) ;; *) die "start_screen.logo_file must stay in or below the profile's folder" ;; esac
  logo_mount=(-v "$logo_src:$logo_dst:ro")
fi

# P374: the never-allowed hosts the ERP writes (outside this module, so mounted on their own). A missing or empty file
# stops the build (thinclient.py render), unless TC_WEB_NEVER_ALLOW_EMPTY=1 for a test build, passed on here.
never_src=$(readlink -f "$here/../../erpnext_drive_integrations/thinclient_sessions/web_never.json" 2>/dev/null || true)
never_mount=()
if [ -n "$never_src" ] && [ -f "$never_src" ]; then
  never_mount=(-v "$never_src:/p/web_never.json:ro" -e TC_WEB_NEVER=/p/web_never.json)
elif [ "${TC_WEB_NEVER_ALLOW_EMPTY:-}" != 1 ]; then
  die "web_never.json was not found: the image needs the never-allowed hosts (a test build only: TC_WEB_NEVER_ALLOW_EMPTY=1)"
fi
[ "${TC_WEB_NEVER_ALLOW_EMPTY:-}" != 1 ] || never_mount+=(-e TC_WEB_NEVER_ALLOW_EMPTY=1)

cache_mount=() cache_args=()
if [ -n "$cache" ]; then
  mkdir -p "$cache" && chmod 700 "$cache" && cache=$(readlink -f "$cache")
  cache_mount=(-v "$cache:/cache"); cache_args=(--cache /cache "${rebuild[@]}")
fi
# shellcheck source=tctools.sh
. "$here/tctools.sh"
TOOLS='mmdebstrap squashfs-tools python3 ca-certificates debian-archive-keyring gpg'
tools=$(tc_tools_image builder "$IMAGE" "$snapshot" $TOOLS)

docker run --rm --privileged --network host \
  -e SOURCE_DATE_EPOCH="$epoch" -e TC_TOOLS_MIRROR="$snapshot" -e TC_BUILDER_IMAGE="$IMAGE tools: $TOOLS" \
  -v "$here:/module:ro" -v "$profile:/p/profile.json:ro" "${logo_mount[@]}" "${never_mount[@]}" -v "$out:/out" \
  "${cache_mount[@]}" \
  "$tools" /module/build.sh --profile /p/profile.json --out /out --version "$version" "${cache_args[@]}"
