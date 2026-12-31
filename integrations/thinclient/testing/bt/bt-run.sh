#!/bin/bash
# TEST ONLY: a site's passkey prompt and the PC's Bluetooth (the P415 review question) in one virtual PC kept on, on the
# build machine as root. The PC starts from a built version's test stick; nothing of the product is laid on (the image
# is tried as built). In each state the stand-in Desk's page (the kiosk) and a stand-in site (the Web window) ask
# PublicKeyCredential.getClientCapabilities(), then make a passkey and use one; every prompt is photographed and read.
#
#   bt-run.sh --config tc.conf --work DIR --stick VERSION_TEST_DIR --tools TESTING_DIR_WITH_TCEND_TRY --btvirt FILE \
#             --build-lock FILE --vm-lock FILE [--queue REGEX] [--since EPOCH] [--part states|clicks|rest|checks|restart] \
#             [--box NAME] [--mem MB] [--mem-wait SECONDS] [--pc-mem MB] [--join-head SHA --join-list FILE]
#
#   States: a  no Bluetooth adapter (the virtual PC has none)
#           b  a virtual adapter (hci_vhci with BlueZ's btvirt), powered on by BlueZ and the image's radio switch step
#           c1 that adapter powered off by BlueZ (bluetoothctl power off), its radio switch not blocked
#           c2 that adapter's radio switch blocked in software (rfkill), as a laptop that kept another system's
#              "Bluetooth off"
#           c1-fresh  powered off as c1, and the kiosk started again, so the browser starts with it off
#   --part clicks (29 December 2026): b with both browsers started after the adapter came up, then c1 and c2 with the
#           prompt's own buttons pressed: "Turn on" on the making prompt, "Use a phone or tablet" on the using prompt
#           (a click at the place the states run's pictures show them), each followed by a picture and BlueZ's state.
#           "Use a phone or tablet" (31 December 2026, review): the click counts only when the prompt shows that choice
#           and no QR sheet before it (the picture is read first; otherwise the click is not made and the case says
#           NOT PROOF). With the adapter on (b) the using prompt opens on the QR sheet itself, so b has no click; in c1
#           and c2 the prompt opens on the list, and after the click the "Turn on Bluetooth?" step is pressed too, so
#           c1 shows the click leading to the QR sheet with the adapter on. Each PHONE line says its expected result:
#           c1 QR sheet yes; c2 no (the browser's "Turn on" cannot lift a software block on the radio switch).
#   The checks (31 December 2026, review): btpc.sh check reads Pairable, Discoverable, Connectable and the paired
#           devices at these points: after the adapter comes up and at the end with no prompt (idle), with each prompt
#           open (prompt), and a few seconds after each prompt closes (closed). FAIL rules: idle, any of the three not
#           false or a paired device; prompt, Discoverable or Connectable not false (Pairable recorded); closed,
#           Pairable or Connectable not false. No paired devices is the baseline: no phone takes part. The control
#           reads Pairable with bluetoothctl's default agent registered (yes expected) and after it ended (no
#           expected). Case r reads prompt, closed and idle around a BlueZ restart with a prompt open. The CHECKS line
#           counts PASS, FAIL and NOT RUN (no adapter) CHECK lines, prompt readings with Pairable yes, readings with
#           Connectable yes, PHONE lines and NOT PROOF lines; a FAIL makes the run end 1.
#           A PHONE "QR sheet: no" counts only when the picture shows "Turn on Bluetooth?" (else NOT PROOF: the
#           click may have missed).
#   Host memory around each click (31 December 2026: twice the build machine lost about 470 MB within 20 s of c2's
#           "Turn on"): from the click until 30 s after it, every 2 s a HOSTMEM line with the host's available memory
#           and its 8 largest processes by resident memory (pid, user, command line; "*" marks a process of this run's
#           PC container), and one
#           more line just before the screen is read, after a 2 s pause, so a drop before the reading is told apart.
#   --part rest (31 December 2026): only what runs 5 and 6 did not reach before the build machine's memory floor: the
#           adapter up, c1's Web window "Use a phone or tablet" click, all of c2, the end readings and the CHECKS line.
#   --part checks (31 December 2026): only the checks, for a short run: the adapter up (idle), one Desk passkey use
#           prompt (prompt, closed), the adapter powered off and on again (idle each), the CHECKS line.
#   --part restart (31 December 2026): the adapter up (idle), case r (prompt before and after the BlueZ restart, closed,
#           idle), the CHECKS line.
#   --join-head SHA --join-list FILE (31 December 2026): the stick's test add-on lays a joined tree's product files on
#           at start (/root/tc-join-live in the PC). The gate then also needs the PC's file list (overlay.sha256) to be
#           the same file as FILE, its exec.txt the same as the one next to FILE, and btpc.sh join HEAD to say JOIN
#           GATE: PASS (laid-on line, every file's sha256, the exec.txt files executable, deleted files absent, head
#           SHA); otherwise the run stops.
#   --pc-mem MB: the virtual PC's memory (default the driver's, 3072 MB for two Chromiums). The host backs all of it
#           once the guest has touched it, about 20 minutes in; the guest's own memory and its out-of-memory kills are
#           read at each state (btpc.sh mem).
#           Before every picture a Shift tap wakes the screen: the thin client switches its monitor off when idle
#           (thinclient-power), and DevTools steps are no input to it (the states run's b pictures were black).
#   Two desks sharing one adapter cannot run in one virtual PC (a desk is a third level of virtualisation; two desks need
#   16 GB): not in this run.
#
# Waits its turn: while a process matching --queue (the runs queued for the machine) that started before this run
# (--since EPOCH: the time this run first joined the line) is alive, it waits; then it joins the lock queue as any
# run does: the build lock first (the build machine then gets its memory), then the virtual-PC lock. (29 December 2026:
# waiting for both locks to be quiet let later runs go first, because a run of turns frees them for 60 s between
# turns.) The PC starts only with --mem MB available (default 5000) within --mem-wait seconds (default 600) under
# both locks. It holds both for at most 40 minutes;
# the PC goes down at the end in every case. One log: WORK/bt-STAMP.log. Written with AI assistance (Claude Code).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../../.." && pwd)
CONF= WORK= STICK= TOOLS= BTVIRT= BLOCK= VLOCK= QUEUE= SINCE=$(date +%s) PART=states BOX=tcd-bt-try MEM=5000 MEMWAIT=600 PCMEM= JOINHEAD= JOINLIST=
# Debian's bluez-test-tools 5.82-1.1 (amd64), usr/bin/btvirt: the image carries BlueZ 5.82-1.1
BTVIRT_SHA256=1d32b60851c34c2fbca88776ca1fc13fb9d104a95cd08f0a7826cf1d1d73ee9f
while [ $# -gt 0 ]; do
  case "$1" in
    --config) CONF=$2; shift 2 ;; --work) WORK=$2; shift 2 ;; --stick) STICK=$2; shift 2 ;;
    --tools) TOOLS=$2; shift 2 ;; --btvirt) BTVIRT=$2; shift 2 ;; --build-lock) BLOCK=$2; shift 2 ;;
    --vm-lock) VLOCK=$2; shift 2 ;; --queue) QUEUE=$2; shift 2 ;; --since) SINCE=$2; shift 2 ;; --part) PART=$2; shift 2 ;; --box) BOX=$2; shift 2 ;;
    --mem) MEM=$2; shift 2 ;; --mem-wait) MEMWAIT=$2; shift 2 ;; --pc-mem) PCMEM=$2; shift 2 ;;
    --join-head) JOINHEAD=$2; shift 2 ;; --join-list) JOINLIST=$2; shift 2 ;;
    *) sed -n 7,10p "$0"; exit 2 ;;
  esac
done
for v in CONF WORK STICK TOOLS BTVIRT BLOCK VLOCK; do [ -n "${!v}" ] || { sed -n 7,10p "$0"; exit 2; }; done
case "$MEM$MEMWAIT$PCMEM" in *[!0-9]*) sed -n 7,10p "$0"; exit 2 ;; esac
case "$PART" in states|clicks|rest|checks|restart) ;; *) sed -n 7,10p "$0"; exit 2 ;; esac
{ [ -n "$JOINHEAD" ] && [ -f "$JOINLIST" ]; } || { [ -z "$JOINHEAD$JOINLIST" ]; } || { sed -n 7,10p "$0"; exit 2; }
mkdir -p "$WORK"
LOG=$WORK/bt-$(date -u +%m%dT%H%M).log
exec > "$LOG" 2>&1
say() { echo "== $(date -u +%T) $*"; }

busy() {   # a queued run (--queue) that started before this run (--since, default now) is still alive
  local pid start q=""
  [ -n "$QUEUE" ] || return 1
  for pid in $(pgrep -f -- "$QUEUE"); do
    ps -o args= -p "$pid" | grep -q -e 'bt-run\.sh' -e '^pgrep ' && continue    # never this run itself
    start=$(( $(date +%s) - $(ps -o etimes= -p "$pid" 2>/dev/null || echo 0) ))
    [ "$start" -lt "$SINCE" ] && q="$q $pid:$(ps -o args= -p "$pid" | cut -c1-80);"
  done
  [ -n "$q" ] && { echo "queued before this run:$q"; return 0; }
  return 1
}
say "waiting for the runs queued before this one (started before $(date -u -d @"$SINCE" +%T))"
for i in $(seq 1 1440); do        # 1440 x 30 s: 12 hours at most
  why=$(busy) || break
  [ $((i % 20)) = 1 ] && say "still waiting: $why"; sleep 30
done
busy >/dev/null && { say "gave up: the runs queued before this one still run after 12 hours"; exit 1; }
say "taking the build lock, then the virtual-PC lock"
exec 8>>"$BLOCK"; flock 8
exec 9>>"$VLOCK"; flock 9
# up to 10 minutes: the build machine's host grows its memory in steps once the build lock is held (29 December 2026:
# 9.3 GB to 14.8 GB in about two minutes; 150 s was too short)
for i in $(seq 1 $(( MEMWAIT / 5 + 1 ))); do
  avail=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo); [ "$avail" -ge "$MEM" ] && break; sleep 5
done
say "memory ${avail} MB (the PC starts at $MEM MB); disk: $(df -h --output=pcent "$WORK" / | tr -s ' \n' ' ')"
[ "$avail" -ge "$MEM" ] || { say "gave up: no memory under both locks"; exit 1; }
T="timeout 900 python3 $HERE/tcbt_try.py --tools $TOOLS --btvirt $BTVIRT --box $BOX ${PCMEM:+--pc-mem $PCMEM} --config $CONF --work $WORK"
S() { $T sh "$*"; }
hostmem() {   # one HOSTMEM line: LABEL
  local mine top
  mine=" $(docker top "$BOX" -eo pid 2>/dev/null | tail -n +2 | tr '\n' ' ') "
  top=$(ps -eo pid=,user=,rss=,args= --sort=-rss | head -8 | while read -r pid user rss args; do
          case "$mine" in *" $pid "*) m='*' ;; *) m= ;; esac
          printf '%s%s %s %s %d MB; ' "$m" "$pid" "$user" "$(echo "$args" | cut -c1-70)" $((rss / 1024)); done)
  echo "HOSTMEM $(date -u +%T) $1: available $(awk '/MemAvailable/ {print int($2 / 1024)}' /proc/meminfo) MB; top: $top"
}
memwatch() {  # in the background: a HOSTMEM line every 2 s for 30 s: LABEL
  ( exec 8>&- 9>&-; for i in $(seq 0 2 30); do hostmem "$1 +${i}s"; sleep 2; done ) &
}
D="bash /run/tc-test/bt/btpc.sh"
finish() { kill $WATCH 2>/dev/null; say "down"; $T down; say "both locks given back"; }
trap finish EXIT
trap "exit 1" TERM
( exec 8>&- 9>&-; sleep 2400; say "40 minutes: stopping"; kill -TERM $$ ) &
WATCH=$!

HEAD_REF=$(git -C "$ROOT" rev-parse HEAD)
say "checkout $HEAD_REF; stick $STICK ($(cat "$STICK/source-sha" 2>/dev/null))"
say "the PC starts (memory: ${PCMEM:-3072, the driver default} MB)"
$T up "$STICK"
say "GATE: the harness files read inside the running PC, against this checkout ($HEAD_REF) and Debian's btvirt"
bad=0
want=$(sha256sum "$HERE/btpc.sh" | cut -d' ' -f1)
got=$(S "sha256sum /run/tc-test/bt/btpc.sh" | grep -o -E '^[0-9a-f]{64}')
[ "$want" = "$got" ] && echo "same: btpc.sh" || { echo "DIFFERENT: btpc.sh (checkout $want, PC ${got:-none})"; bad=1; }
got=$(S "sha256sum /run/tc-test/bt/btvirt" | grep -o -E '^[0-9a-f]{64}')
[ "$BTVIRT_SHA256" = "$got" ] && echo "same: btvirt (Debian 5.82-1.1)" || { echo "DIFFERENT: btvirt (PC ${got:-none})"; bad=1; }
[ $bad = 0 ] || { say "GATE: DIFFERENT, stopping (this run does not count)"; exit 1; }
as="(as built)"
if [ -n "$JOINHEAD" ]; then
  say "GATE: the join's files laid on at start, against $JOINLIST and head $JOINHEAD"
  S "$D join $JOINHEAD" | tee "$WORK/join.txt"
  got=$(S "sha256sum /root/tc-join-live/overlay.sha256" | grep -o -E '^[0-9a-f]{64}')
  [ "$(sha256sum "$JOINLIST" | cut -d' ' -f1)" = "$got" ] && echo "same: the join's file list in the PC and $JOINLIST" \
    || { echo "DIFFERENT: the join's file list in the PC (${got:-none}) and $JOINLIST"; bad=1; }
  got=$(S "sha256sum /root/tc-join-live/exec.txt" | grep -o -E '^[0-9a-f]{64}')
  [ "$(sha256sum "$(dirname "$JOINLIST")/exec.txt" | cut -d' ' -f1)" = "$got" ] \
    && echo "same: the join's executable list in the PC and $(dirname "$JOINLIST")/exec.txt" \
    || { echo "DIFFERENT: the join's executable list in the PC (${got:-none}) and $(dirname "$JOINLIST")/exec.txt"; bad=1; }
  grep -q '^JOIN GATE: .*: PASS$' "$WORK/join.txt" || bad=1
  [ $bad = 0 ] || { say "GATE: the join's files DIFFERENT, stopping (this run does not count)"; exit 1; }
  say "GATE: the same in the PC. The join's product files are laid on; the PC's Bluetooth files against this checkout:"
  as="(the join's file)"
else
  say "GATE: the same in the PC. Nothing of the product is laid on; the image's own files against this checkout:"
fi
S "$D files" | while read -r sum path; do
  case "$path" in
    /*) w=$(sha256sum "$ROOT/integrations/thinclient/rootfs$path" 2>/dev/null | cut -d' ' -f1)
        [ "$w" = "$sum" ] && echo "image = checkout: $path" || echo "image differs from checkout $as: $path" ;;
    *) echo "$sum $path" ;;
  esac
done
S "$D cert"
S "$D setup"
sleep 5
S "$D deskcheck" | tee "$WORK/deskcheck.txt"
grep -q "DESK ANSWERS" "$WORK/deskcheck.txt" || { say "the stand-in Desk does not answer: stopping"; exit 1; }
desk_up() {
  say "$1: Work picked on the start page, until the Desk loads"
  for i in $(seq 1 36); do
    S "python3 /run/tc-test/tcb.py targets 9223" | grep -q '"url": "https://desk.tcdesk.example' && break
    S "$D work" | tail -1; sleep 5
  done
  S "python3 /run/tc-test/tcb.py targets 9223" | cut -c1-200
}
web_up() {
  S "$D show $1"
  for i in $(seq 1 30); do S "python3 /run/tc-test/tcb.py targets 9222" | grep -q "tcsite" && break; sleep 5; done
}
ask() {   # STATE WINDOW PORT MATCH WHAT(make|use) [enter | click X Y NAME | phone X Y TURNON_X TURNON_Y EXPECT_QR]
  local label="$1-$2-$5"
  say "CASE $1 [$2, $5]"
  S "$D $5 $3 $4"; sleep 7
  $T keys tap:shift; sleep 1
  $T ocr "$label" | tee "$WORK/ocr-$label.txt" | grep -v -E '^\s*$' | head -30
  S "$D bt"; S "$D result $3 $4"
  S "$D check prompt $label"
  if [ "${6:-}" = enter ]; then
    say "CASE $1 [$2, $5]: Enter pressed on the prompt (its default button)"
    $T keys tap:ret; sleep 6
    $T ocr "$label-enter" | tee "$WORK/ocr-$label-enter.txt" | grep -v -E '^\s*$' | head -20
    S "$D bt"; S "$D result $3 $4"
  fi
  if [ "${6:-}" = click ]; then
    say "CASE $1 [$2, $5]: \"$9\" pressed (a click at $7,$8)"
    $T keys tap:shift; sleep 1
    memwatch "$label \"$9\" pressed"
    $T click "$7" "$8"; sleep 8
    $T keys tap:shift; sleep 2; hostmem "$label before the reading"
    $T ocr "$label-click" | tee "$WORK/ocr-$label-click.txt" | grep -v -E '^\s*$' | head -20
    S "$D bt"; S "$D result $3 $4"
  fi
  if [ "${6:-}" = phone ]; then
    # the click is proof only when the prompt shows its list ("Use a phone or tablet", or, as the Web window's reading
    # garbles that line, the list's heading and its security key line, read as "USB secur..", "WS8 secur..") and no
    # QR sheet yet
    o=$WORK/ocr-$label.txt
    if grep -q 'Scan this QR' "$o"; then
      say "CASE $1 [$2, $5]: NOT PROOF: the QR sheet already shows before the click; the click is not made"
    elif ! { grep -q 'Use a phone or tablet' "$o" || { grep -q 'Use a saved passkey' "$o" && grep -q -i 'secur' "$o"; }; }; then
      say "CASE $1 [$2, $5]: NOT PROOF: no list with \"Use a phone or tablet\" on the prompt; the click is not made"
    else
      say "CASE $1 [$2, $5]: the prompt shows its list (\"Use a phone or tablet\") and no QR sheet; it is pressed (a click at $7,$8)"
      $T keys tap:shift; sleep 1
      memwatch "$label \"Use a phone or tablet\" pressed"
      $T click "$7" "$8"; sleep 8
      $T keys tap:shift; sleep 2; hostmem "$label before the reading"
      $T ocr "$label-click" | tee "$WORK/ocr-$label-click.txt" | grep -v -E '^\s*$' | head -20
      S "$D bt"; S "$D result $3 $4"
      last=$WORK/ocr-$label-click.txt
      if grep -q 'Turn on Bluetooth' "$last"; then
        say "CASE $1 [$2, $5]: \"Turn on Bluetooth?\" after the click; \"Turn on\" pressed (a click at $9,${10})"
        memwatch "$label \"Turn on\" pressed"
        $T click "$9" "${10}"; sleep 8
        $T keys tap:shift; sleep 2; hostmem "$label before the reading"
        $T ocr "$label-turnon" | tee "$WORK/ocr-$label-turnon.txt" | grep -v -E '^\s*$' | head -20
        S "$D result $3 $4"
        last=$WORK/ocr-$label-turnon.txt
      fi
      grep -q 'Scan this QR' "$last" && qr=yes || qr=no
      S "$D bt" | tee "$WORK/bt-$label.txt"
      grep -q 'Powered: yes' "$WORK/bt-$label.txt" && on=yes || on=no
      S "$D paired"
      S "$D check prompt $label-phone"
      if [ "$qr" != "${11:-yes}" ]; then v=FAIL
      elif [ "$qr" = no ] && ! grep -q 'Turn on Bluetooth' "$last"; then
        v='NOT PROOF (neither the QR sheet nor "Turn on Bluetooth?" in the picture: the click may have missed)'
      else v=PASS; fi
      say "PHONE $1 [$2]: list without the QR sheet -> \"Use a phone or tablet\" -> QR sheet: $qr (expected ${11:-yes}): $v; adapter powered: $on"
    fi
  fi
  case "${6:-}" in click|enter) S "$D check prompt $label-pressed" ;; esac
  S "$D abort $3 $4"; sleep 2
  S "$D check closed $label"
  $T keys tap:shift; sleep 1
  $T shot "$label-after"
}
round() {   # STATE [enter]
  S "$D bt"
  say "CASE $1 [desk]: getClientCapabilities"; S "$D caps 9223 desk.tcdesk.example"
  ask "$1" desk 9223 desk.tcdesk.example make "${2:-}"
  [ "${2:-}" = enter ] && { S "$D bt" | grep -q 'Powered: yes' && S "$D $3"; }
  ask "$1" desk 9223 desk.tcdesk.example use
  web_up site-a
  say "CASE $1 [web]: getClientCapabilities"; S "$D caps 9222 www.tcsitea.example"
  ask "$1" web 9222 www.tcsitea.example make
  ask "$1" web 9222 www.tcsitea.example use
  S "$D hide"; sleep 2
}
desk_up first

adapter_up() {   # the virtual adapter, both browsers started after it, and the idle check
  S "$D vhci" | tee "$WORK/vhci.txt"
  grep -q 'Powered: yes' "$WORK/vhci.txt" || { say "the virtual adapter did not come up: stopping"; exit 1; }
  grep -q "btvirt to run: $BTVIRT_SHA256" "$WORK/vhci.txt" || { say "GATE: the btvirt that runs is not Debian's: stopping"; exit 1; }
  S "$D check idle adapter-up"
  S "$D kiosk"; desk_up b-fresh
  S "$D check idle b-browser-started"
  S "$D mem"
}
c_state() {   # c1|c2 [webuse]: the adapter off as that state, then its cases (with webuse only the Web window's
              # "Use a phone or tablet" click)
  local st=$1 off want
  if [ $st = c1 ]; then say "STATE c1: powered off by BlueZ"; off=poweroff; want=yes
  else say "STATE c2: radio switch blocked"; off=block; want=no; S "$D poweron"; fi
  S "$D $off"
  if [ "${2:-}" != webuse ]; then
    S "$D caps 9223 desk.tcdesk.example"
    ask $st desk 9223 desk.tcdesk.example make click 802 280 "Turn on"
    S "$D $off"
    ask $st desk 9223 desk.tcdesk.example use phone 556 218 802 280 $want
    S "$D $off"
  fi
  web_up site-a; S "$D caps 9222 www.tcsitea.example"
  if [ "${2:-}" != webuse ]; then
    ask $st web 9222 www.tcsitea.example make click 802 368 "Turn on"
    S "$D $off"
  fi
  ask $st web 9222 www.tcsitea.example use phone 556 306 802 368 $want
  S "$D hide"; sleep 2
  [ $st = c2 ] && S "$D unblock"
  S "$D mem"
}
case_r() {   # BlueZ started again with a Desk use prompt open: prompt before and after, closed, idle
  say "CASE r [desk, use]: BlueZ started again with the prompt open"
  S "$D poweron"
  S "$D use 9223 desk.tcdesk.example"; sleep 7
  $T keys tap:shift; sleep 1
  $T ocr r-desk-use | tee "$WORK/ocr-r-desk-use.txt" | grep -v -E '^\s*$' | head -12
  S "$D check prompt r-before-restart"
  S "systemctl restart bluetooth; sleep 8"; S "$D bt"
  S "$D check prompt r-after-restart"
  $T keys tap:shift; sleep 1
  $T ocr r-desk-use-restarted | tee "$WORK/ocr-r-desk-use-restarted.txt" | grep -v -E '^\s*$' | head -12
  S "$D result 9223 desk.tcdesk.example"
  S "$D abort 9223 desk.tcdesk.example"; sleep 2
  S "$D check closed r-desk-use"
  S "$D check idle r-after"
}
end_readings() {
  say "CONTROL: a default agent registered on purpose, then ended"
  S "$D control"
  case_r
  say "PAIRABLE: the adapter as the image leaves it, with the kiosk's browser running, then with it stopped"
  S "$D pairable"; S "$D check idle end"
  say "PAIRABLE: a \"Pairable = false\" line in BlueZ's settings file (test only, this boot), the kiosk's browser running"
  S "$D conftry"
  say "PAIRABLE: the kiosk stopped (its browser gone)"
  S "systemctl stop thinclient-kiosk; sleep 3"; S "$D pairable"; S "$D check idle kiosk-stopped"
  checks_line
}
checks_line() {   # the CHECKS line; FAILS from CHECK and PHONE FAIL lines
  local cp cf cn np pp pf
  cp=$(grep -c '^CHECK .*: PASS' "$LOG"); cf=$(grep -c '^CHECK .*: FAIL' "$LOG"); cn=$(grep -c '^CHECK .*: NOT RUN' "$LOG")
  np=$(grep -c '^== .*NOT PROOF' "$LOG"); pp=$(grep -c '^== .* PHONE .*: PASS' "$LOG"); pf=$(grep -c '^== .* PHONE .*: FAIL' "$LOG")
  say "CHECKS: $cp PASS, $cf FAIL, $cn NOT RUN (no adapter); prompt readings with Pairable yes: $(grep -c '^CHECK prompt .*Pairable recorded: true' "$LOG") of $(grep -c '^CHECK prompt ' "$LOG"); readings with Connectable yes: $(grep -c '^CHECK .*connectable=true' "$LOG"); PHONE: $pp PASS, $pf FAIL; NOT PROOF lines: $np"
  FAILS=$((cf + pf))
}
FAILS=0
ending() { say "done ($FAILS FAIL)"; [ "$FAILS" = 0 ] && exit 0; exit 1; }

if [ "$PART" = restart ]; then
  say "STATE b: a virtual adapter, both browsers started after it (part restart)"
  adapter_up
  case_r
  S "$D mem"
  checks_line
  ending
fi

if [ "$PART" = checks ]; then
  say "STATE b: a virtual adapter, both browsers started after it (part checks)"
  adapter_up
  ask b desk 9223 desk.tcdesk.example use
  say "STATE c1: powered off by BlueZ (part checks)"
  S "$D poweroff"; sleep 2; S "$D check idle c1-off"
  S "$D poweron"; sleep 2; S "$D check idle b-on-again"
  S "$D mem"
  checks_line
  ending
fi

if [ "$PART" = rest ]; then
  say "STATE b: a virtual adapter, both browsers started after it (part rest: no b cases)"
  adapter_up
  c_state c1 webuse
  c_state c2
  end_readings
  ending
fi

if [ "$PART" = clicks ]; then
  say "STATE b: a virtual adapter, both browsers started after it"
  adapter_up
  S "$D caps 9223 desk.tcdesk.example"
  ask b desk 9223 desk.tcdesk.example make
  # with the adapter on, the using prompt opens on the QR sheet itself: no "Use a phone or tablet" click to prove here
  ask b desk 9223 desk.tcdesk.example use
  S "$D paired"
  web_up site-a; S "$D caps 9222 www.tcsitea.example"
  ask b web 9222 www.tcsitea.example make
  ask b web 9222 www.tcsitea.example use
  S "$D hide"; sleep 2
  c_state c1
  c_state c2
  end_readings
  ending
fi

say "STATE a: no Bluetooth adapter"
round a
say "STATE b: a virtual adapter"
S "$D vhci" | tee "$WORK/vhci.txt"
grep -q 'Powered: yes' "$WORK/vhci.txt" || { say "the virtual adapter did not come up: stopping (b and c not run)"; exit 1; }
grep -q "btvirt to run: $BTVIRT_SHA256" "$WORK/vhci.txt" || { say "GATE: the btvirt that runs is not Debian's: stopping"; exit 1; }
round b
say "STATE c1: the adapter powered off by BlueZ"
S "$D poweroff"
round c1 enter poweroff
S "$D poweroff"
say "STATE c2: the adapter's radio switch blocked in software"
S "$D poweron"; S "$D block"
round c2 enter block
S "$D unblock"
say "STATE c1-fresh: powered off, the kiosk started again"
S "$D poweroff"
S "$D kiosk"
desk_up c1-fresh
round c1-fresh
say "done"
