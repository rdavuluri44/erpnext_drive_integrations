#!/bin/bash
# The nightly full round of the thin client (P303): build the configured ref (TC_NIGHTLY_REF) with a fresh base
# (TC_FRESH_BASE_FLAGS), then every case of the full round on it. Honours both locks (the build lock for the build and
# the big PCs; the virtual-PC places for the cases). One night at a time. Started by thinclient-testing-nightly.timer,
# which `tc-round.sh install-timer` installs but does NOT enable (the schedule is the owner's decision).
# Written with AI assistance (Claude Code).
#   tc-nightly.sh [--config FILE] [REF]
set -euo pipefail
HERE=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
config=${TC_CONFIG:-/etc/thinclient-testing.env}
if [ "${1:-}" = --config ]; then config=$(readlink -f "$2"); shift 2; fi
exec 9>/run/thinclient-testing-nightly.lock
flock -n 9 || { echo "a nightly round is already running"; exit 0; }
setting(){ TC_HERE=$HERE python3 -c 'import os, sys; sys.path.insert(0, os.environ["TC_HERE"]); import tclib
print(tclib.load_config(sys.argv[1]).get(sys.argv[2], ""))' "$config" "$1"; }
ref=${1:-$(setting TC_NIGHTLY_REF)}; ref=${ref:-main}
echo "== nightly $(date -u +%FT%TZ): $ref"
bash "$HERE/tc-round.sh" --config "$config" build "$ref" --fresh-base
dir=$(cat "$(setting TC_WORK)/last-build")
bash "$HERE/tc-round.sh" --config "$config" full "$dir"
echo "== nightly done $(date -u +%FT%TZ)"
