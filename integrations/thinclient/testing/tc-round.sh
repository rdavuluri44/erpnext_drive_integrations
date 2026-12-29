#!/bin/bash
# The thin-client test harness (P303): builds, the quick check, the full round, single cases. Runs on the build
# machine as root. Every machine-specific value (folders, the profile, the throwaway test key, the older version, the
# private case scripts, image names) comes from the settings file: /etc/thinclient-testing.env, or --config FILE first
# (example: thinclient-testing.env.example). Build once: the image is built ONCE with the release profile's public
# update keys and is what a release signs; the tests run on a test stick made from a copy of its files, with the test
# add-on (../test_addon.py). Private keys are never used here except the throwaway test key's. Prints no secret.
# Written with AI assistance (Claude Code).
#
#   tc-round.sh [--config FILE] image                          build the virtual-PC tools image; prints its name
#   tc-round.sh [--config FILE] build REF [--fresh-base]       VERSION from REF (TC_REPO): the release files (once), the
#                                                              tested set and the scan, then the test stick (a copy, a
#                                                              test-signed list, the test add-on); prints its folder
#   tc-round.sh [--config FILE] addon apply|remove|status DISK the test add-on on a stick or disk image (raw)
#   tc-round.sh [--config FILE] quick VERSION_DIR [--base REF --head REF] [--cases a,b] [--runners N]
#   tc-round.sh [--config FILE] full VERSION_DIR [--skip a,b] [--runners N]   (prints its time against the target)
#   tc-round.sh [--config FILE] run VERSION_DIR [--runners N] CASE...   cases or groups (tc-round.sh list); N runners
#                                                              (default TC_RUNNERS, 2), groups split by recorded time
#   tc-round.sh [--config FILE] results VERSION | list | clean
#   tc-round.sh [--config FILE] install-timer                  the nightly units copied (NOT enabled)
#   tc-round.sh desk-chroot                                    (called by the desk case) the private desk script in a
#                                                              chroot of TC_VERSION_DIR's system image
#   Before deleting a folder on the build machine: ./tc-delete-check FOLDER (what still depends on it; read-only)
set -euo pipefail
umask 077
HERE=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
MODULE=$(dirname "$HERE")
CONFIG=${TC_CONFIG:-/etc/thinclient-testing.env}
if [ "${1:-}" = --config ]; then CONFIG=$(readlink -f "${2:?}"); shift 2; fi
export TC_CONFIG=$CONFIG
die(){ echo "STOP: $*" >&2; exit 1; }
log(){ echo "[$(date -u +%T)] $*"; }
[ "$(id -u)" = 0 ] || die "run as root (the virtual PCs, loop devices and the build need it)"
[ -f "$CONFIG" ] || die "no settings file $CONFIG (copy $HERE/thinclient-testing.env.example)"
# The settings, read by the same parser as the Python half (no commands in the file are run).
eval "$(TC_HERE=$HERE python3 -c 'import os, shlex, sys; sys.path.insert(0, os.environ["TC_HERE"]); import tclib
cfg = tclib.load_config(sys.argv[1])
print("\n".join(f"{k}={shlex.quote(v)}" for k, v in sorted(cfg.items()) if k.startswith("TC_")))' "$CONFIG")"
mkdir -p "$TC_WORK" "$TC_RESULTS" "$TC_LOCK_DIR"; chmod 700 "$TC_WORK"
result(){   # CASE STATUS DETAIL: one line in TC_RESULTS/$v.txt
  python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import tclib
tclib.append_result(sys.argv[2], sys.argv[3], getattr(tclib, sys.argv[4]), sys.argv[5])' "$HERE" "$TC_RESULTS/$v.txt" "$1" "$2" "$3"
}
diskfree(){ local p; p=$(df --output=pcent "$TC_WORK" | tail -1 | tr -dc 0-9); [ "$p" -lt "$TC_DISK_LIMIT" ] || die "disk at ${p}% (limit ${TC_DISK_LIMIT}%)"; }
L="flock $TC_BUILD_LOCK"   # builds only (design 4.3: virtual PCs take a place, tclib.LockPool)

# ------------------------------------------------------------------------------------------------ the test add-on
# TEST ONLY: the test shell, the test key's public part and the software renderer come from the test add-on, a second
# start-up image that only a test stick loads (../test_addon.py; guide section 17). The release files stay as built.
# Here it is built once per version and laid on the test stick; tcpc.py lays it on again before every power-on.
tools(){   # run a command in the virtual-PC tools image with the module (read-only) and the given folders
  local mounts=(-v "$MODULE:/m:ro")
  while [ "${1:-}" = -v ]; do mounts+=(-v "$2"); shift 2; done
  docker run --rm --network none "${mounts[@]}" "$TC_QEMU_IMAGE" "$@"
}
addon(){   # apply|remove|status DISK [ADDON]
  local cmd=${1:?apply|remove|status} disk extra=() mounts=()
  disk=$(readlink -f "${2:?DISK}"); [ -f "$disk" ] || die "no disk image $disk"
  mounts=(-v "$disk:/disk.img")
  if [ "$cmd" = apply ]; then
    [ -f "${3:-}" ] || die "apply needs the add-on file"
    mounts+=(-v "$(readlink -f "$3"):/addon.img:ro"); extra=(--addon /addon.img)
  fi
  tools "${mounts[@]}" python3 -I /m/test_addon.py "$cmd" /disk.img "${extra[@]}"
}

# ------------------------------------------------------------------------------------------------ build
build(){   # REF [--fresh-base]
  local ref=${1:?REF} fresh=${2:-} sha src v blog
  [ -n "${TC_REPO:-}" ] && [ -d "$TC_REPO/.git" ] || die "TC_REPO is not a git checkout"
  [ -f "${TC_PROFILE:-}" ] || die "TC_PROFILE missing"
  git -C "$TC_REPO" fetch -q origin
  sha=$(git -C "$TC_REPO" rev-parse --verify "$ref^{commit}" 2>/dev/null || git -C "$TC_REPO" rev-parse --verify "origin/$ref^{commit}") \
    || die "no such commit or branch: $ref"
  v="${TC_VERSION_PREFIX:-$(date -u +%Y%m%d)-}${sha:0:7}"; src=$TC_WORK/src-$sha; blog=$TC_WORK/build-$v.log
  diskfree
  if [ ! -d "$src" ]; then mkdir -p "$src.tmp"; git -C "$TC_REPO" archive "$sha" | tar -x -C "$src.tmp"; mv "$src.tmp" "$src"; fi
  python3 "$src/integrations/thinclient/thinclient.py" check --profile "$TC_PROFILE" >/dev/null && echo "   profile check: ok"
  mkdir -p "$TC_OUT"
  local args=(--profile "$TC_PROFILE" --out "$TC_OUT" --version "$v")
  # the cached base (P303 part A) when this source's build has it: the start-up image is always made again
  if grep -q -- '--cache' "$src/integrations/thinclient/build_in_container.sh"; then
    args+=(--cache "$TC_CACHE"); [ "$fresh" = --fresh-base ] && read -r -a extra <<<"${TC_FRESH_BASE_FLAGS:---rebuild-base}" && args+=("${extra[@]}")
  fi
  log "build $v from ${sha:0:12} (waits for the build lock)"; local t0; t0=$(date +%s)
  (cd "$src" && $L nice -n 5 integrations/thinclient/build_in_container.sh "${args[@]}") > "$blog" 2>&1 < /dev/null \
    || { tail -8 "$blog"; die "build (log $blog)"; }
  log "image built in $(( $(date +%s) - t0 )) s"
  # 28 December 2026: which profile made this image, by its SHA-256 (the profiles on the build machine are plain
  # files, edited by hand; the checksum says which copy was used). Not one of the six tested files.
  local psum; psum=$(sha256sum "$TC_PROFILE" | cut -d' ' -f1)
  python3 -I - "$TC_OUT/$v/build-info.json" "$psum" "${TC_PROFILE##*/}" <<'PY' || die "build-info.json: profile checksum not recorded"
import json, sys
path, digest, name = sys.argv[1:4]
with open(path, encoding='utf-8') as handle:
    info = json.load(handle)
info['profile'] = {'name': name, 'sha256': digest}
with open(path, 'w', encoding='utf-8') as handle:
    json.dump(info, handle, indent=2)
PY
  log "profile ${TC_PROFILE##*/} sha256 $psum (in build-info.json)"
  # 29 December 2026 (review): which live-boot the finished image really has (dpkg in the image: packages.txt is its
  # dpkg-query), since 0031-thinclient-verify replaces live-boot's Verify_checksums, which its 9990-main.sh calls
  log "live-boot in the image: $(awk '$1 == "live-boot" {print $2}' "$TC_OUT/$v/packages.txt" || true)"
  log "install bundle and boot set (install.tar, boot.tar)"
  # P303: only the bundle and the boot set before the list is signed, when this source's stick step has --bundle-only
  local bundle=(); grep -q -- '--bundle-only' "$src/integrations/thinclient/stick_in_container.sh" && bundle=(--bundle-only)
  (cd "$src" && $L integrations/thinclient/stick_in_container.sh --out "$TC_OUT" --version "$v" "${bundle[@]}") > "$TC_WORK/stick-unsigned-$v.log" 2>&1 < /dev/null \
    || die "unsigned stick (log $TC_WORK/stick-unsigned-$v.log)"
  rm -f "$TC_OUT/$v/stick.img" "$TC_OUT/$v/stick.img.sha256" "$TC_OUT/$v/stick.img.xz" "$TC_OUT/$v/stick.img.xz.sha256"
  # the system image's piece index (P240), the sixth release file: written by the list step; the unsigned list itself
  # is not kept (the release signs its own at stage, the test stick gets a test-signed one below)
  python3 "$src/integrations/thinclient/stick_manifest.py" --out "$TC_OUT" --version "$v" >/dev/null
  rm -f "$TC_OUT/latest.json" "$TC_OUT/latest.json.sig"
  # build once (P303 part B): the six release files are now final; their SHA-256 are the tested set, and the scan
  # refuses a test part in them. Nothing below writes the release folder.
  local rel=$TC_OUT/$v sumsf=$TC_WORK/tested-$v.sha256
  python3 -I "$MODULE/release_scan.py" sums "$rel" > "$sumsf"
  log "release scan (the release profile's keys; no test part)"
  local allow=() f
  for f in "$rel"/*; do case "${f##*/}" in vmlinuz|initrd.img|filesystem.squashfs|filesystem.squashfs.chunks|install.tar|boot.tar) ;;
    stick-cmdline.txt|packages.txt|build-info.json|base-key.json|boot-name.txt|SHA256SUMS) allow+=(--allow "${f##*/}") ;; esac; done
  if ! python3 -I "$MODULE/release_scan.py" scan "$rel" --profile "$TC_PROFILE" "${allow[@]}" --record "$TC_WORK/scan-$v.json" > "$TC_WORK/scan-$v.log" 2>&1; then
    sed 's/^/   /' "$TC_WORK/scan-$v.log"; result build-scan FAIL "$rel: $(tr '\n' ' ' < "$TC_WORK/scan-$v.log" | cut -c1-300)"
    die "the release scan refused $rel (log $TC_WORK/scan-$v.log)"
  fi
  sed 's/^/   /' "$TC_WORK/scan-$v.log"
  # the test stick, from a copy (the release folder is only read)
  local T=$TC_WORK/test; local tv=$T/$v
  rm -rf "${tv:?}" "$TC_WORK/list-$v"; mkdir -p "$tv" "$TC_WORK/list-$v"
  # the three system files linked (only read: the stick step reads them, the virtual PCs get the folder read-only;
  # the compare below and at the end of every run proves it); install.tar and boot.tar copied (the stick step writes
  # them again, the same bytes, and must not write through a link into the release folder), the piece index and the
  # build records copied
  for f in "$rel"/*; do case "${f##*/}" in
    vmlinuz|initrd.img|filesystem.squashfs) ln "$f" "$tv/" 2>/dev/null || cp "$f" "$tv/" ;;
    *) cp "$f" "$tv/" ;; esac; done
  log "test-signed list (the throwaway test key), test stick, test add-on"
  GNUPGHOME=$TC_GNUPGHOME python3 "$src/integrations/thinclient/stick_manifest.py" --out "$T" --version "$v" --gpg-key "$TC_GPG_KEY" >/dev/null
  mv "$T/latest.json" "$T/latest.json.sig" "$TC_WORK/list-$v/"
  # P303: a test stick is used raw (no .xz) when this source's stick step has --no-xz
  local raw=(); grep -q -- '--no-xz' "$src/integrations/thinclient/stick_in_container.sh" && raw=(--no-xz)
  (cd "$src" && $L integrations/thinclient/stick_in_container.sh --out "$T" --version "$v" --signed-list "$TC_WORK/list-$v" "${raw[@]}") > "$TC_WORK/stick-$v.log" 2>&1 < /dev/null \
    || die "test stick (log $TC_WORK/stick-$v.log)"
  # a source without --no-xz also packs the stick (not used by a test), and wrote its empty partitions as zeros: the
  # .xz goes, the zeros become holes (the same bytes, a fraction of the disk)
  rm -f "$tv/stick.img.xz" "$tv/stick.img.xz.sha256"; fallocate -d "$tv/stick.img" 2>/dev/null || true
  GNUPGHOME=$TC_GNUPGHOME gpg --batch --export "$TC_GPG_KEY" > "$tv/test-public.gpg"
  python3 -I "$MODULE/test_addon.py" build --test-keyring "$tv/test-public.gpg" --out "$tv/tc-test-addon.img" | sed 's/^/   /'
  addon apply "$tv/stick.img" "$tv/tc-test-addon.img" | sed 's/^/   /'
  # 28 December 2026: the stick as a person gets it, with nothing of the tests on it (the later-starts case): the same
  # release files written with no signed list, so no release mark and no add-on; the release image starts it
  # "unverified" at every start, and its first good start's rewrite of the boot lines changes nothing it needs
  local N=$TC_WORK/nolist; local nv=$N/$v
  log "the stick with no signed list (no test part on it)"
  rm -rf "${nv:?}"; mkdir -p "$nv"
  for f in "$rel"/*; do case "${f##*/}" in
    vmlinuz|initrd.img|filesystem.squashfs) ln "$f" "$nv/" 2>/dev/null || cp "$f" "$nv/" ;;
    *) cp "$f" "$nv/" ;; esac; done
  (cd "$src" && $L integrations/thinclient/stick_in_container.sh --out "$N" --version "$v" "${raw[@]}") > "$TC_WORK/stick-nolist-$v.log" 2>&1 < /dev/null \
    || die "stick with no signed list (log $TC_WORK/stick-nolist-$v.log)"
  fallocate -d "$nv/stick.img" 2>/dev/null || true
  mv "$nv/stick.img" "$tv/stick-nolist.img"; rm -rf "${nv:?}"
  echo "$rel" > "$tv/release-dir"; cp "$sumsf" "$tv/tested.sha256"
  python3 -I "$MODULE/release_scan.py" compare "$rel" "$sumsf" >/dev/null || die "a test step wrote into the release folder $rel"
  echo "$sha" > "$tv/source-sha"
  result build PASS "$v from $sha in $(( $(date +%s) - t0 )) s; profile sha256 $psum; release files $rel (tested set $sumsf, scan clean); test stick $tv"
  df -h "$TC_WORK" | tail -1; log "BUILT $rel; TEST STICK $tv"; echo "$tv" > "$TC_WORK/last-build"
}

# ------------------------------------------------------------------------------------------------ desk (chroot)
desk_chroot(){   # env: TC_VERSION_DIR, TC_DESKCASE (from the settings, private), TC_RESULTS_FILE
  local I=${TC_VERSION_DIR:?} R=${TC_RUN_WORK:?}/deskroot logf   # the run own folder (P306: runs at once never share it)
  [ -f "${TC_DESKCASE:-}" ] || { echo "TC_DESKCASE missing"; exit 4; }
  diskfree; rm -rf "$R"; mkdir -p "$R/w" "$R/slotsrc/live"
  unsquashfs -q -n -d "$R/root" "$I/filesystem.squashfs" >/dev/null
  cp "$I/vmlinuz" "$I/initrd.img" "$R/slotsrc/"; cp "$I/filesystem.squashfs" "$R/slotsrc/live/"; basename "$I" > "$R/slotsrc/version"
  cp "$I/vmlinuz" "$I/initrd.img" "$R/w/"; cp "$I/stick-cmdline.txt" "$R/w/host-cmdline.txt"; cp "$TC_DESKCASE" "$R/w/deskcase.py"
  mke2fs -q -t ext4 -L TC_A -d "$R/slotsrc" "$R/w/slot.img" "$(( $(du -sm "$R/slotsrc" | cut -f1) + 200 ))M"
  mkdir -p "$R/root/w"; logf=$TC_RUN_WORK/deskcase.log
  # own mount namespace, private propagation: nothing of the host's /sys is bound recursively
  unshare -m --propagation private bash -c "
    mount --bind $R/w $R/root/w; mount -t proc proc $R/root/proc; mount -t sysfs sysfs $R/root/sys
    mount -t devtmpfs devtmpfs $R/root/dev 2>/dev/null || mount --bind /dev $R/root/dev
    mount -t tmpfs tmpfs $R/root/run; mount -t tmpfs tmpfs $R/root/tmp
    chroot $R/root python3 /w/deskcase.py" > "$logf" 2>&1 || true
  grep -E '^(CASE|RESULT)' "$logf" || true
  cp "$R/w/result.json" "$TC_RUN_WORK/deskcase.json" 2>/dev/null || true
  rm -rf "$R"
  local fails; fails=$(grep -c ': FAIL' "$logf" || true)
  [ "$fails" = 0 ] && grep -q 'RESULT ALL PASS' "$logf"
}

cmd=${1:-}; shift || true
case "$cmd" in
  image)
    h=$( (cat "$HERE/qemu-image.Dockerfile"; echo "$TC_SNAPSHOT") | sha256sum | cut -c1-12); name="tc-qemu:$h"
    if ! docker image inspect "$name" >/dev/null 2>&1; then
      ctx=$(mktemp -d); docker build -q -t "$name" --build-arg SNAPSHOT="$TC_SNAPSHOT" -f "$HERE/qemu-image.Dockerfile" "$ctx" >/dev/null; rmdir "$ctx"
    fi
    echo "TC_QEMU_IMAGE=$name   (put this line in $CONFIG)" ;;
  build) build "$@" ;;
  addon) addon "$@" ;;
  quick|full|run) exec python3 "$HERE/tccases.py" --config "$CONFIG" "$cmd" "$@" ;;
  list) exec python3 "$HERE/tccases.py" list ;;
  results) cat "$TC_RESULTS/${1:?VERSION}.txt" ;;
  desk-chroot) desk_chroot ;;
  install-timer)
    install -m 644 "$HERE/systemd/thinclient-testing-nightly.service" "$HERE/systemd/thinclient-testing-nightly.timer" /etc/systemd/system/
    sed -i "s#@HARNESS@#$HERE#g; s#@CONFIG@#$CONFIG#g" /etc/systemd/system/thinclient-testing-nightly.service
    systemctl daemon-reload
    echo "installed, NOT enabled (the schedule is the owner's decision): systemctl enable --now thinclient-testing-nightly.timer" ;;
  clean)
    docker ps -a --format '{{.Names}}' | grep "^$TC_CONTAINER_PREFIX-" | xargs -r docker rm -f >/dev/null
    find "$TC_WORK/runs" -mindepth 2 -maxdepth 2 -name disks -type d -exec rm -rf {} + 2>/dev/null || true
    df -h "$TC_WORK" | tail -1 ;;
  *) sed -n '2,23p' "$0"; exit 2 ;;
esac
