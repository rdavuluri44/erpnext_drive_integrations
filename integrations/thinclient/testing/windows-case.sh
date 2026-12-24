#!/bin/bash
# The Windows 11 PC with BitLocker for the test round (TC_WINDOWS_CMD): a PC made from the snapshot with BitLocker on
# (TPM), the thin client installed from this version's test stick, a restart into Windows, BitLocker on TC_DATA,
# Remove, and Windows back. It drives the Windows test PC tools in winvm/ (see "The Windows test PC" in the harness README).
# Exit 0 pass, 4 not run, else fail. The harness gives TC_VERSION_DIR and TC_RUN_WORK, and the TC_WINVM_* settings.
# Written with AI assistance (Claude).
set -u
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
W=${TC_WINVM_HOME:-}
U=${TC_WINVM_USER:-root}
SNAP=${TC_WINVM_SNAPSHOT:-bl-on-tpm}
[ -n "$W" ] && [ -d "$W" ] || { echo "NOT RUN: TC_WINVM_HOME is not a folder"; exit 4; }
[ -d "$W/snap/$SNAP" ] || { echo "NOT RUN: snapshot $SNAP missing in $W/snap (winvm/install.sh, winvm/make-bl-on.sh)"; exit 4; }
STICK_IMG="${TC_VERSION_DIR:?}/stick.img"
[ -f "$STICK_IMG" ] || { echo "NOT RUN: no stick.img in the version folder"; exit 4; }
export WINVM_HOME=$W
run="tc-$(date -u +%m%dT%H%M%S)"
L="$W/log/round/$run"
out="${TC_RUN_WORK:-/tmp}/windows-$run.txt"
as_user() { if [ "$U" = "$(id -un)" ]; then "$@"; else runuser -u "$U" -- env WINVM_HOME="$W" "$@"; fi; }
# temporary files on disk under $W/run/tmp, not in /tmp: the 6.7 GB stick copy does not fit a /tmp in memory
as_user mkdir -p "$W/run/tmp"
# as the owner of the Windows test PC folder: swtpm started by root drops to its own user and cannot read the
# snapshot's TPM state
tmp=$(as_user mktemp -p "$W/run/tmp" tc-win-XXXXXX)
stick_copy=$(as_user mktemp -p "$W/run/tmp" tc-stick-XXXXXX.img)
cat "$STICK_IMG" | as_user sh -c 'cat > "$1"' sh "$stick_copy"
# one Windows PC at a time on this machine (the harness also holds TC_LOCK_DIR/windows-pc.lock): TC_WINVM_LOCK is the
# machine-wide lock other Windows rounds take
lock=${TC_WINVM_LOCK:-/run/thinclient-testing/windows-pc.lock}
mkdir -p "$(dirname "$lock")"
flock -w 7200 "$lock" runuser -u "$U" -- env WINVM_HOME="$W" sh -c '"$1" "$2" "$3" "$4" > "$5" 2>&1' sh \
  "$HERE/winvm/case-g.sh" "$run" "$SNAP" "$stick_copy" "$tmp"
rc=$?
cat < "$tmp" > "$out"; as_user rm -f "$tmp" "$stick_copy"
echo "case-g exit $rc; log $out; states $L"
tail -n 25 "$out" | cut -c1-200
fail=""
# the disk part of a state file ends where the firmware entries start; the errors log further down names TC_DATA too
disk(){ sed -n '1,/^FIRMWARE ENTRIES/p' "$1" 2>/dev/null; }
[ -s "$L/state-after-install-restart.txt" ] || fail="$fail no state after the install;"
grep -q "Windows did NOT" "$out" && fail="$fail Windows did not come back;"
[ -s "$L/state-final.txt" ] || fail="$fail no final state;"
# TC_DATA is a hidden partition after the install (no label in VOLUMES); the case gives it T: and BitLocker
disk "$L/state-tcdata-encrypted.txt" | grep -aq "label=TC_DATA" || fail="$fail no TC_DATA after the install;"
disk "$L/state-tcdata-encrypted.txt" | grep -aq "^  T: FullyEncrypted protection=On" || fail="$fail TC_DATA not BitLocker-encrypted;"
[ -s "$L/state-after-remove.txt" ] || fail="$fail no state after Remove;"
disk "$L/state-after-remove.txt" | grep -aqE "label=TC_DATA|\[TC_DATA\]" && fail="$fail TC_DATA still there after Remove;"
if [ -n "$fail" ]; then echo "FAIL:$fail"; exit 1; fi
echo "PASS: installed next to Windows with BitLocker, TC_DATA BitLocker-encrypted, removed, Windows back"
exit 0
