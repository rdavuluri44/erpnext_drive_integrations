#!/bin/bash
# TEST ONLY: the shared sound's cases (docs/guides/thin-clients.md, "The shared sound") in one virtual PC kept on, on the
# build machine as root. The PC starts from a built version's test stick; this checkout's sound files are laid on in
# the PC's memory and checked there (the gate) before any case. Each case has a variant that should fail.
#
#   sound-run.sh --config tc.conf --work DIR --stick VERSION_TEST_DIR --tools TESTING_DIR_WITH_TCEND_TRY \
#                --build-lock FILE --vm-lock FILE [--wait FILE] [--box NAME] CASE...
#
#   CASE: sound     1 a Desk call while a ticked site plays; 2 lock and unlock during the call; 3 a ticked site records
#                   alone, an unticked site is refused, the Desk again afterwards; then the bare-device variant of 1, 2
#         unticked  4 a video with sound on an unticked site: with no site ticked, then with site a ticked
#         desks     5 ALSA's default as desk 1's QEMU user (tcdesk1: plays and records, beside the Desk) and as desk 2's
#                   (tcdesk2, not in the group audio: refused); variant: tcdesk2 given the group audio
#         clear     6 a microphone key left behind holds the Desk's microphone; the kiosk's start removes it
#
# Takes the build lock first (the build machine then gets its memory), then the virtual-PC lock, after --wait FILE
# exists; holds both for at most 40 minutes; the PC goes down at the end in every case. One log: WORK/sound-STAMP.log.
# Written with AI assistance (Claude Code).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../../.." && pwd)
CONF= WORK= STICK= TOOLS= BLOCK= VLOCK= WAIT= BOX=tcd-snd-try CASES=
while [ $# -gt 0 ]; do
  case "$1" in
    --config) CONF=$2; shift 2 ;; --work) WORK=$2; shift 2 ;; --stick) STICK=$2; shift 2 ;;
    --tools) TOOLS=$2; shift 2 ;; --build-lock) BLOCK=$2; shift 2 ;; --vm-lock) VLOCK=$2; shift 2 ;;
    --wait) WAIT=$2; shift 2 ;; --box) BOX=$2; shift 2 ;; *) CASES="$CASES $1"; shift ;;
  esac
done
for v in CONF WORK STICK TOOLS BLOCK VLOCK; do [ -n "${!v}" ] || { sed -n 5,16p "$0"; exit 2; }; done
[ -n "$CASES" ] || CASES=" sound"
mkdir -p "$WORK"
LOG=$WORK/sound-$(date -u +%m%dT%H%M).log
exec > "$LOG" 2>&1
say() { echo "== $(date -u +%T) $*"; }
has() { case " $CASES " in *" $1 "*) return 0 ;; esac; return 1; }
if [ -n "$WAIT" ]; then
  say "waiting for $WAIT"
  for i in $(seq 1 2880); do [ -e "$WAIT" ] && break; sleep 30; done
  [ -e "$WAIT" ] || { say "gave up: $WAIT not there after 24 h"; exit 1; }
fi
say "taking the build lock, then the virtual-PC lock"
exec 8>>"$BLOCK"; flock 8
exec 9>>"$VLOCK"; flock 9
for i in $(seq 1 30); do
  avail=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo); [ "$avail" -ge 5000 ] && break; sleep 5
done
say "memory ${avail} MB"
[ "$avail" -ge 5000 ] || { say "gave up: no memory under both locks"; exit 1; }
T="timeout 900 python3 $HERE/tcsound_try.py --tools $TOOLS --box $BOX --config $CONF --work $WORK"
S() { $T sh "$*"; }
D="bash /run/tc-test/snd/sndpc.sh"
finish() { kill $WATCH 2>/dev/null; say "down"; $T down; say "both locks given back"; }
trap finish EXIT
trap "exit 1" TERM
( exec 8>&- 9>&-; sleep 2400; say "40 minutes: stopping"; kill -TERM $$ ) &
WATCH=$!

say "the PC starts"
$T up "$STICK"
S "$D install"
HEAD_REF=$(git -C "$ROOT" rev-parse --short=9 HEAD)
say "GATE: the laid-on sound files read inside the running PC, against this checkout ($HEAD_REF)"
bad=0
for rel in etc/alsa/conf.d/60-thinclient-shared.conf usr/local/lib/thinclient/tcsound.py usr/local/sbin/thinclient-sound \
           etc/systemd/system/thinclient-sound.service etc/systemd/system/thinclient-kiosk.service \
           usr/local/sbin/thinclient-profile-ctl; do
  want=$(sha256sum "$ROOT/integrations/thinclient/rootfs/$rel" | cut -d' ' -f1)
  got=$(S "sha256sum /$rel" | grep -o -E '^[0-9a-f]{64}')
  [ "$want" = "$got" ] && echo "same: /$rel" || { echo "DIFFERENT: /$rel (checkout $want, PC ${got:-none})"; bad=1; }
done
[ $bad = 0 ] || { say "GATE $HEAD_REF: DIFFERENT, stopping (this run does not count)"; exit 1; }
say "GATE $HEAD_REF: all files the same in the PC"
S "$D cert"
S "$D setup a"
sleep 5
S "$D deskcheck" | tee "$WORK/deskcheck.txt"
grep -q "DESK ANSWERS" "$WORK/deskcheck.txt" || { say "the stand-in Desk does not answer: stopping"; exit 1; }
desk_up() {
  say "$1: Work picked on the start page, until the Desk loads"
  for i in $(seq 1 36); do
    S "python3 /run/tc-test/tcb.py targets 9223" | grep -q '"url": "https://desk.tcdesk.example' && break
    S "$D work" | tail -1; sleep 5
  done
  S "$D picked"
  S "python3 /run/tc-test/tcb.py targets 9223" | cut -c1-200
}
web_up() {
  S "$D show $1"
  for i in $(seq 1 30); do S "python3 /run/tc-test/tcb.py targets 9222" | grep -q "tcsite" && break; sleep 5; done
}
state() { S "$D state 9223 desk.tcdesk.example"; S "$D state 9222 tcsite"; S "$D hw"; }
desk_up branch

if has unticked; then
  say "CASE 4 [no site ticked]: site b, not ticked, plays a video with sound; the Desk plays nothing"
  S "$D setup none"; sleep 70          # P374: a tick taken away reaches the Web window within a minute
  web_up site-b
  S "systemctl show -p DeviceAllow --value thinclient-web"
  S "$D video 9222 www.tcsiteb.example"; sleep 8
  S "$D vstate 9222 www.tcsiteb.example"; S "$D hw"
  S "journalctl -q -b -u thinclient-web --no-pager -o cat | grep -i -E 'alsa|audio|pcm' | tail -4"
  say "CASE 4 [site a ticked]: the same video on site b while site a has the tick"
  S "$D setup a"; sleep 70
  web_up site-b
  S "systemctl show -p DeviceAllow --value thinclient-web"
  S "$D video 9222 www.tcsiteb.example"; sleep 8
  S "$D vstate 9222 www.tcsiteb.example"; S "$D hw"
  S "journalctl -q -b -u thinclient-web --no-pager -o cat | grep -i -E 'alsa|audio|pcm' | tail -4"
fi

if has sound; then
  web_up site-a
  S "systemctl show -p DeviceAllow --value thinclient-web; systemctl is-active thinclient-web"
  say "CASE 1 [branch]: a Desk call with the microphone while the Web window plays (ticked site a)"
  S "$D tone 9222 www.tcsitea.example 880"; S "$D call 9223 desk.tcdesk.example 440"; sleep 15; state
  $T shot call-and-web
  say "CASE 2 [branch]: locked and unlocked during the Desk call; then a new microphone"
  S "python3 /run/tc-test/tcend_pc.py lockon"; sleep 15; $T shot locked; state
  S "python3 /run/tc-test/tcend_pc.py unlockstub desk"; sleep 12; $T shot unlocked; state
  S "$D call 9223 desk.tcdesk.example 440"; sleep 10; state
  say "CASE 3 [branch]: ticked site a records alone (the Desk's calls ended); the Desk meanwhile is refused"
  S "$D hang 9223 desk.tcdesk.example"; sleep 2
  S "$D call 9222 www.tcsitea.example 880"; sleep 10; S "$D state 9222 www.tcsitea.example"
  S "$D call 9223 desk.tcdesk.example 440"; sleep 10; S "$D state 9223 desk.tcdesk.example"; S "$D hw"
  $T shot desk-refused
  S "$D hang 9222 www.tcsitea.example"; S "$D hang 9223 desk.tcdesk.example"
  say "CASE 3 [branch, unticked]: site b (not ticked) asks for the microphone: refused"
  web_up site-b
  S "$D call 9222 www.tcsiteb.example 660"; sleep 10; S "$D state 9222 www.tcsiteb.example"
  say "CASE 3 [branch]: after the site, the Desk records again"
  S "$D call 9223 desk.tcdesk.example 440"; sleep 10; S "$D state 9223 desk.tcdesk.example"; S "$D hw"
  S "$D hang 9223 desk.tcdesk.example"
fi

if has desks; then
  say "CASE 5 is a STAND-IN for desk 1's QEMU: its users open ALSA's default as QEMU's ALSA sound does; no desk runs"
  say "CASE 5 [branch]: desk 1's QEMU user plays and records on default while the Desk plays"
  S "$D tone 9223 desk.tcdesk.example 440"
  S "$D as tcdesk1 play 8 & $D as tcdesk1 rec 8; wait"; S "$D hw"
  say "CASE 5 [branch]: desk 2's QEMU user (no group audio) is refused the PC's card"
  S "$D as tcdesk2 play 3"; S "$D as tcdesk2 rec 3"
  say "CASE 5 [variant]: desk 2's user given the group audio for this one command"
  S "setpriv --reuid=tcdesk2 --regid=tcdesk2 --groups=\$(getent group audio | cut -d: -f3) python3 /run/tc-test/snd/tcsnd_pc.py play 3"
fi

if has clear; then
  say "CASE 6: the kiosk user's microphone key, read while the Desk records, then left behind by another user"
  KUID=$(S "id -u kiosk" | grep -o -E '^[0-9]+$')
  S "$D call 9223 desk.tcdesk.example 440"; sleep 10; S "$D hw" | tee "$WORK/keys.txt"
  KEY=$(awk -v u="$KUID" '$1 == "shm" && $7 == u && $5 == "600" {print $3; exit}' "$WORK/keys.txt")
  echo "the kiosk user's microphone key: ${KEY:-not found}"
  S "$D hang 9223 desk.tcdesk.example"; sleep 3
  [ -n "$KEY" ] && S "$D orphan tcweb $KEY"; S "$D hw"
  say "CASE 6 [before the kiosk starts again]: the Desk asks for the microphone"
  S "$D call 9223 desk.tcdesk.example 440"; sleep 10; S "$D state 9223 desk.tcdesk.example"
  say "CASE 6: the kiosk starts again (thinclient-sound clear), then the Desk asks again"
  S "$D kiosk"; S "$D hw"
  desk_up after-clear
  S "$D call 9223 desk.tcdesk.example 440"; sleep 10; S "$D state 9223 desk.tcdesk.example"; S "$D hw"
fi

if has sound; then
  say "VARIANT [bare device, as the SOF laptops had before the change]: cases 1 and 2 again"
  S "$D bare"
  desk_up bare
  web_up site-a
  S "$D tone 9222 www.tcsitea.example 880"; S "$D call 9223 desk.tcdesk.example 440"; sleep 15
  say "CASE 1 [bare]"; state
  S "python3 /run/tc-test/tcend_pc.py lockon"; sleep 15
  S "python3 /run/tc-test/tcend_pc.py unlockstub desk"; sleep 12
  say "CASE 2 [bare]: a second microphone after the unlock, the first call still open"
  S "$D call 9223 desk.tcdesk.example 440"; sleep 10; state
  S "journalctl -q -b --no-pager -o short-unix | grep -E 'PcmOpen' | tail -6"
fi
say "done"
