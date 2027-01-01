#!/bin/bash
# TEST ONLY: INSIDE the kept-on virtual PC (tcbt_try.py puts it in /run/tc-test/bt), as root over the test shell.
# Nothing sent through the test shell has an exclamation mark (it is an interactive bash with history expansion); the
# page scripts live here, in this file, and never travel on the command line.
#   btpc.sh cert | setup | deskcheck | work   the stand-in Desk and sites (as the sound run), the start page's Work pick
#   btpc.sh show SITE | hide         the Web window shown with that site; the Desk shown again
#   btpc.sh bt                       the PC's Bluetooth as BlueZ and the kernel see it (controllers, radio switches)
#   btpc.sh vhci                     a virtual controller: the kernel's hci_vhci and BlueZ's btvirt (one controller)
#   btpc.sh poweroff | poweron       BlueZ powers the controller off or on (the radio switch untouched)
#   btpc.sh block | unblock          the controller's radio switch blocked or lifted in software (rfkill). block holds
#                                    it (1 January 2027): the image's step that switches it on again
#                                    (thinclient-bluetooth-on@rfkillN) is masked for this boot first, as for a switch
#                                    the step leaves blocked; unblock takes the mask away again
#   btpc.sh relift LABEL             Bluetooth switched off during use comes back by itself (1 January 2027): every
#                                    Bluetooth radio switch blocked in software, read every 0.2 s until the image's
#                                    step has lifted it (at most BT_RELIFT_WAIT s, default 5); then blocked again at
#                                    once, which the step must leave (no fight: still blocked 3 s later, and "left
#                                    blocked" in its journal within 15 s); then lifted by hand. One CHECK line; no
#                                    switch: NOT RUN. For the unit test: BT_RFKILL (default /sys/class/rfkill)
#   btpc.sh caps PORT MATCH          PublicKeyCredential.getClientCapabilities() in that page
#   btpc.sh make PORT MATCH          navigator.credentials.create for a passkey (not awaited: the prompt stays up)
#   btpc.sh use PORT MATCH           navigator.credentials.get with no listed credential (a passkey sign-in)
#   btpc.sh result PORT MATCH        what the last make or use gave so far
#   btpc.sh abort PORT MATCH         the page cancels its own request (AbortController), then the result
#   btpc.sh files                    sha256 of the image's Bluetooth and passkey files (read inside the PC)
#   btpc.sh kiosk                    the kiosk started again (the browser starts with the state as it is now)
#   btpc.sh paired                   the devices BlueZ has paired; none is this run's baseline (no phone takes part, and
#                                    phone sign-in pairs nothing: it scans, then goes over the internet)
#   btpc.sh check WHEN LABEL         reads the adapter's Pairable, Discoverable and Connectable over D-Bus (busctl) and
#                                    its paired devices; one CHECK line. FAIL rules (a value counts only when read false):
#                                    idle     no prompt: Pairable, Discoverable or Connectable not false, or a paired device
#                                    prompt   a prompt open: Discoverable or Connectable not false (Pairable recorded)
#                                    closed   a few seconds after the prompt closed: Pairable or Connectable not false
#                                    restart  a prompt open, BlueZ started again (1 January 2027: the image's
#                                             PairableTimeout = 1 closes pairing): Pairable, Discoverable or Connectable
#                                             not false
#                                    no adapter: NOT RUN. For the unit test: BT_SYS (default /sys/class/bluetooth) and
#                                    BT_CLOSED_WAIT (seconds, default 4)
#   btpc.sh restartpairing LABEL     BlueZ started again WHILE pairing is on (1 January 2027): Pairable turned on over
#   btpc.sh killpairing LABEL        D-Bus, BlueZ restarted at once (killpairing: killed with SIGKILL, as a crash, then
#                                    started); then it waits while the image's pairing-off step
#                                    (thinclient-bluetooth-pairable) is not done (still "activating", or no line of it
#                                    since: it may look for an adapter for 10 s), at most BT_STEP_WAIT s (default 15),
#                                    and prints one CHECK line: PASS when the step reads "inactive" (it ran and ended,
#                                    so the next start runs it again) and wrote its lines since. check restart reads
#                                    Pairable after
#   btpc.sh pairtimeout LABEL        the pairing window closes by itself (1 January 2027): Pairable turned on over D-Bus
#                                    (busctl set-property), then read every 0.2 s; one CHECK line, PASS when it reads
#                                    false within BT_PAIR_WAIT seconds (default 3: BlueZ's 1-second timer fires within
#                                    2 s, plus the reading), FAIL when it cannot be turned on or stays on (then it is
#                                    turned off by hand). The settings file's PairableTimeout line is recorded. No
#                                    adapter: NOT RUN. For the unit test: BT_SYS, BT_CONF (default
#                                    /etc/bluetooth/main.conf)
#   btpc.sh control                  the check's control: a default agent registered on purpose (bluetoothctl's own),
#                                    Pairable watched (yes expected: seen in BlueZ's PropertiesChanged signals or a
#                                    reading, as PairableTimeout turns it off again within 2 s), the agent ended, read
#                                    again (no expected)
#   btpc.sh pairable                 the adapter's Pairable and Discoverable as BlueZ reports them (read over D-Bus,
#                                    with no agent of this script's own), the settings file's set lines, and
#                                    bluetoothd's journal lines about its settings since BlueZ last started (an
#                                    unknown key is said there)
#   btpc.sh mem                      the PC's own memory (total, available) and the kernel's out-of-memory kills this boot
#   btpc.sh conftry                  BlueZ's settings file with a "Pairable = false" line added under [General], over the
#                                    image's own for this boot only (a bind mount from memory), BlueZ started again and
#                                    read as pairable does; then the image's file back and BlueZ started again
T=/run/tc-test
B=$T/bt
P="python3 $T/tcend_pc.py"
JS_CAPS=$(cat <<'JS'
(async () => {
  if (typeof PublicKeyCredential === 'undefined') return 'no PublicKeyCredential';
  if (typeof PublicKeyCredential.getClientCapabilities !== 'function') return 'no getClientCapabilities';
  const c = await PublicKeyCredential.getClientCapabilities();
  return JSON.stringify({hybridTransport: c.hybridTransport, all: c});
})()
JS
)
JS_MAKE=$(cat <<'JS'
(() => {
  const w = window;
  w.TB = {r: 'pending', what: 'make', at: Date.now()};
  const ac = new AbortController();
  w.TB.ac = ac;
  const ch = new Uint8Array(32);
  crypto.getRandomValues(ch);
  navigator.credentials.create({signal: ac.signal, publicKey: {challenge: ch,
    rp: {id: location.hostname, name: 'Stand-in'},
    user: {id: new Uint8Array([1, 2, 3, 4]), name: 'tester', displayName: 'Tester'},
    pubKeyCredParams: [{type: 'public-key', alg: -7}, {type: 'public-key', alg: -257}],
    authenticatorSelection: {residentKey: 'required', userVerification: 'preferred'}, timeout: 180000}})
    .then((c) => { w.TB.r = 'made ' + c.type; }, (e) => { w.TB.r = 'refused ' + e.name + ': ' + e.message; });
  return 'asked to make a passkey';
})()
JS
)
JS_USE=$(cat <<'JS'
(() => {
  const w = window;
  w.TB = {r: 'pending', what: 'use', at: Date.now()};
  const ac = new AbortController();
  w.TB.ac = ac;
  const ch = new Uint8Array(32);
  crypto.getRandomValues(ch);
  navigator.credentials.get({signal: ac.signal, publicKey: {challenge: ch, rpId: location.hostname,
    userVerification: 'preferred', timeout: 180000}})
    .then((c) => { w.TB.r = 'used ' + c.type; }, (e) => { w.TB.r = 'refused ' + e.name + ': ' + e.message; });
  return 'asked to use a passkey';
})()
JS
)
JS_RESULT="(() => window.TB ? window.TB.what + ' after ' + ((Date.now() - window.TB.at) / 1000).toFixed(1) + ' s: ' + window.TB.r : 'nothing asked')()"
JS_ABORT="(() => { if (window.TB && window.TB.ac) { window.TB.ac.abort(); return 'aborted'; } return 'nothing to abort'; })()"

adapter() { ls "${BT_SYS:-/sys/class/bluetooth}" 2>/dev/null | grep -m1 -E '^hci[0-9]+$'; }
rd() {   # rd ADAPTER PROPERTY: true, false or unreadable
  local x; x=$(busctl get-property org.bluez /org/bluez/$1 org.bluez.Adapter1 "$2" 2>/dev/null | awk '$1 == "b" {print $2}')
  case "$x" in true|false) echo "$x" ;; *) echo unreadable ;; esac
}
bt_switches() {   # the Bluetooth radio switches (rfkill) by name
  local r
  for r in "${BT_RFKILL:-/sys/class/rfkill}"/rfkill*; do
    [ "$(cat "$r/type" 2>/dev/null)" = bluetooth ] && basename "$r"
  done
}
soft_all() {   # the soft state of every Bluetooth radio switch: 0 or 1 when all agree, else mixed
  local r v=""
  for r in $(bt_switches); do v="$v$(cat "${BT_RFKILL:-/sys/class/rfkill}/$r/soft")"; done
  case "$v" in *0*1*|*1*0*) echo mixed ;; *) echo "${v:0:1}" ;; esac
}
bt_state() {
  echo "bluetooth.service $(systemctl is-active bluetooth 2>&1)"
  echo "controllers (kernel): $(ls /sys/class/bluetooth 2>/dev/null | tr '\n' ' ')"
  for r in /sys/class/rfkill/rfkill*; do
    [ -e "$r/type" ] || continue
    [ "$(cat "$r/type")" = bluetooth ] && echo "radio switch $(basename "$r") $(cat "$r/name"): soft=$(cat "$r/soft") hard=$(cat "$r/hard")"
  done
  echo "BlueZ: $(bluetoothctl --timeout 3 show 2>&1 | grep -E 'Controller|Powered|PowerState|Discovering|Pairable|No default' | tr -s ' \t' ' ' | tr '\n' ';')"
}
case "$1" in
cert)
  cd $T && { [ -s cert.pem ] && [ -s key.pem ] || openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=tc-test \
    -keyout key.pem -out cert.pem >/dev/null 2>&1; }; chmod 600 key.pem; ls -l cert.pem key.pem
  ;;
setup)
  python3 - <<'PY'
import sys
sys.path[:0] = ['/run/tc-test', '/usr/local/lib/thinclient']
import tcb
tcb.setup(2)
PY
  ;;
deskcheck)
  for i in 1 2 3 4 5 6 7 8 9 10; do
    python3 - <<'PY' && exit 0
import ssl, sys, urllib.request
try:
    d = urllib.request.urlopen('https://desk.tcdesk.example/', context=ssl._create_unverified_context(), timeout=10)
    print('DESK ANSWERS: status', d.status, 'bytes', len(d.read()))
except Exception as e:
    print('no answer yet:', type(e).__name__, str(e)[:100])
    sys.exit(1)
PY
    sleep 2
  done
  echo "DESK DOES NOT ANSWER; tc-test-sites: $(systemctl is-active tc-test-sites)"
  exit 1
  ;;
work)
  $P evalp 9223 start.html "(() => { const b = document.getElementById('work'); if (b === null) return 'no button'; b.click(); return 'clicked'; })()"
  ;;
show)
  /usr/local/sbin/thinclient-web-ctl call show "{\"top\": 48, \"site\": \"$2\"}"
  python3 $T/tcb.py rules
  ;;
hide)
  /usr/local/sbin/thinclient-web-ctl call desk '{}'
  ;;
bt)
  bt_state
  ;;
vhci)
  modprobe hci_vhci && echo "hci_vhci loaded: $(ls -l /dev/vhci 2>&1)" || echo "hci_vhci NOT loaded"
  systemctl stop tc-test-btvirt 2>/dev/null
  # /run is mounted noexec (29 December 2026: "Unable to locate executable ... Permission denied"): the program runs
  # from a small tmpfs of its own with exec, in memory only; its sha256 there is printed for the gate
  mkdir -p $T/xbin
  mountpoint -q $T/xbin || mount -t tmpfs -o size=4m,mode=755,exec tc-test-xbin $T/xbin
  cp $B/btvirt $T/xbin/btvirt && chmod 755 $T/xbin/btvirt
  echo "btvirt to run: $(sha256sum $T/xbin/btvirt)"
  systemd-run --unit tc-test-btvirt --collect $T/xbin/btvirt -l1 >/dev/null 2>&1 && echo "btvirt started" || echo "btvirt NOT started"
  for i in $(seq 1 30); do
    bluetoothctl --timeout 2 show 2>/dev/null | grep -q 'Powered: yes' && break
    sleep 1
  done
  bt_state
  echo "btvirt: $(systemctl is-active tc-test-btvirt)"
  journalctl -q -b --no-pager -o cat -u tc-test-btvirt | tail -4
  echo "P205 radio switch step: $(journalctl -q -b --no-pager -o cat -u 'thinclient-bluetooth-on@*' | tail -3 | tr '\n' ';')"
  ;;
poweroff|poweron)
  bluetoothctl --timeout 5 power "${1#power}" 2>&1 | tail -1
  sleep 2; bt_state
  ;;
block|unblock)
  v=$([ "$1" = block ] && echo 1 || echo 0)
  for r in $(bt_switches); do
    [ "$1" = block ] && systemctl mask --runtime --quiet "thinclient-bluetooth-on@$r.service"
    echo $v > /sys/class/rfkill/$r/soft && echo "$r: soft=$(cat /sys/class/rfkill/$r/soft)"
    [ "$1" = unblock ] && systemctl unmask --runtime --quiet "thinclient-bluetooth-on@$r.service"
  done
  sleep 2; bt_state
  ;;
relift)
  label=${2:-} R=${BT_RFKILL:-/sys/class/rfkill}
  sw=$(bt_switches | tr '\n' ' ')
  [ -n "$sw" ] || { echo "CHECK relift $label: no Bluetooth radio switch: NOT RUN"; exit 0; }
  since=$(date '+%Y-%m-%d %H:%M:%S')
  for r in $sw; do echo 1 > $R/$r/soft; done
  t0=$(date +%s%N) lifted=no ms=0
  while [ "$ms" -lt $(( ${BT_RELIFT_WAIT:-5} * 1000 )) ]; do
    [ "$(soft_all)" = 0 ] && { lifted=yes; break; }
    sleep 0.2; ms=$(( ($(date +%s%N) - t0) / 1000000 ))
  done
  for r in $sw; do echo 1 > $R/$r/soft; done
  sleep 3
  [ "$(soft_all)" = 1 ] && left=yes || left=no
  said=0
  for i in $(seq 1 12); do
    said=$(journalctl -q --no-pager -o cat --since "$since" -u 'thinclient-bluetooth-on@*' 2>/dev/null | grep -c 'left blocked')
    [ "$said" -ge 1 ] && break; sleep 1
  done
  for r in $sw; do echo 0 > $R/$r/soft; done
  sleep 2
  pw=$(bluetoothctl --timeout 3 show 2>&1 | grep -m1 -o -E 'Powered: (yes|no)')
  [ $lifted = yes ] && [ $left = yes ] && [ "$said" -ge 1 ] && v=PASS || v=FAIL
  echo "CHECK relift $label: switches ${sw% }; lifted by itself: $lifted after $ms ms; blocked again at once:" \
       "left blocked $left, said in the journal $said; lifted by hand, then ${pw:-Powered: unreadable}: $v"
  ;;
caps)
  $P evalp "$2" "$3" "$JS_CAPS"
  ;;
make)
  $P evalp "$2" "$3" "$JS_MAKE"
  ;;
use)
  $P evalp "$2" "$3" "$JS_USE"
  ;;
result)
  $P evalng "$2" "$3" "$JS_RESULT"
  ;;
abort)
  $P evalng "$2" "$3" "$JS_ABORT"; sleep 2
  $P evalng "$2" "$3" "$JS_RESULT"
  ;;
files)
  for f in /usr/share/thinclient/consent-extension/bluetooth-main.js /usr/share/thinclient/consent-extension/bluetooth.js \
           /usr/share/thinclient/web-extension/bluetooth-main.js /usr/share/thinclient/web-extension/bluetooth.js \
           /usr/local/sbin/thinclient-web-bt-host /usr/local/sbin/thinclient-consent-host \
           /usr/local/sbin/thinclient-bluetooth-on /usr/local/lib/thinclient/tcbt.py \
           /etc/udev/rules.d/71-thinclient-bluetooth-on.rules /etc/systemd/system/thinclient-bluetooth-pairable.service; do
    sha256sum "$f" 2>&1
  done
  echo "chromium: $(chromium --version 2>&1 | head -1)"
  ;;
kiosk)
  systemctl restart thinclient-kiosk; sleep 3; echo "kiosk $(systemctl is-active thinclient-kiosk)"
  ;;
paired)
  p=$(bluetoothctl --timeout 3 devices Paired 2>&1 | grep -c '^Device ')
  [ "$p" = 0 ] && echo "paired devices: none (the baseline: no phone takes part in this run)" \
               || echo "paired devices: $p, NOT the baseline: $(bluetoothctl --timeout 3 devices Paired 2>&1 | tr '\n' ';')"
  ;;
check)
  when=$2 label=$3
  case "$when" in idle|prompt|closed|restart) ;; *) echo "check: idle, prompt, closed or restart"; exit 2 ;; esac
  a=$(adapter)
  [ -n "$a" ] || { echo "CHECK $when $label: no adapter: NOT RUN"; exit 0; }
  [ "$when" = closed ] && sleep "${BT_CLOSED_WAIT:-4}"
  pr=$(rd $a Pairable); di=$(rd $a Discoverable); co=$(rd $a Connectable)
  pd=$(bluetoothctl --timeout 3 devices Paired 2>&1 | grep -c '^Device ')
  case "$when" in
    idle)   [ "$pr" = false ] && [ "$di" = false ] && [ "$co" = false ] && [ "$pd" = 0 ] && v=PASS || v=FAIL ;;
    restart) [ "$pr" = false ] && [ "$di" = false ] && [ "$co" = false ] && v=PASS || v=FAIL ;;
    prompt) [ "$di" = false ] && [ "$co" = false ] && v="PASS (Pairable recorded: $pr)" || v=FAIL ;;
    closed) [ "$pr" = false ] && [ "$co" = false ] && v=PASS || v=FAIL ;;
  esac
  echo "CHECK $when $label: pairable=$pr discoverable=$di connectable=$co paired=$pd$([ "$pd" = 0 ] && echo ' (baseline)'): $v"
  ;;
restartpairing|killpairing)
  label=${2:-} a=$(adapter) since=$(date '+%Y-%m-%d %H:%M:%S')
  if [ -n "$a" ]; then
    busctl set-property org.bluez /org/bluez/$a org.bluez.Adapter1 Pairable b true 2>/dev/null
    echo "Pairable turned on: $(rd $a Pairable)"
  fi
  if [ "$1" = killpairing ]; then
    systemctl kill --signal=KILL bluetooth; sleep 1
    echo "BlueZ killed: bluetooth.service $(systemctl is-active bluetooth); started again"
    systemctl start bluetooth      # as after a crash (a restart policy of the unit, when it has one, did it already)
  else
    echo "BlueZ restarted at once"; systemctl restart bluetooth
  fi
  t0=$(date +%s%N) ms=0
  while :; do
    sleep 0.5; ms=$(( ($(date +%s%N) - t0) / 1000000 ))
    st=$(systemctl is-active thinclient-bluetooth-pairable)
    said=$(journalctl -q --no-pager -o cat --since "$since" -u thinclient-bluetooth-pairable 2>/dev/null \
           | grep -E '^(hci[0-9]+: |no Bluetooth adapter)' | tr '\n' ';')
    [ "$st" != activating ] && [ -n "$said" ] && break
    [ "$ms" -ge $(( ${BT_STEP_WAIT:-15} * 1000 )) ] && break
  done
  echo "waited $ms ms for the pairing-off step (limit ${BT_STEP_WAIT:-15} s)"
  [ "$st" = inactive ] && [ -n "$said" ] && v=PASS || v=FAIL
  echo "CHECK $1 $label: bluetooth.service $(systemctl is-active bluetooth); pairing-off step $st (inactive expected);" \
       "its lines since: ${said:-none}: $v"
  ;;
pairtimeout)
  label=${2:-}
  a=$(adapter)
  [ -n "$a" ] || { echo "CHECK pairtimeout $label: no adapter: NOT RUN"; exit 0; }
  lim=${BT_PAIR_WAIT:-3}
  conf=$(grep -E '^[[:space:]]*PairableTimeout[[:space:]]*=' "${BT_CONF:-/etc/bluetooth/main.conf}" 2>/dev/null | tr -d ' \t' | paste -sd ' ' -)
  if ! busctl set-property org.bluez /org/bluez/$a org.bluez.Adapter1 Pairable b true 2>/dev/null; then
    echo "CHECK pairtimeout $label: settings file: ${conf:-no PairableTimeout line}; Pairable could not be turned on: FAIL"
    exit 0
  fi
  t0=$(date +%s%N) seen=no x=unreadable ms=0
  while :; do
    x=$(rd $a Pairable); ms=$(( ($(date +%s%N) - t0) / 1000000 ))
    [ "$x" = true ] && seen=yes
    [ "$x" = false ] && break
    [ "$ms" -ge $((lim * 1000)) ] && break
    sleep 0.2
  done
  if [ "$x" = false ]; then v=PASS; else
    v=FAIL; busctl set-property org.bluez /org/bluez/$a org.bluez.Adapter1 Pairable b false 2>/dev/null
  fi
  echo "CHECK pairtimeout $label: settings file: ${conf:-no PairableTimeout line}; turned on, read on: $seen;" \
       "pairable=$x after $ms ms (limit ${lim} s): $v"
  ;;
pairable)
  for a in /sys/class/bluetooth/hci*; do
    [ -e "$a" ] || continue
    n=$(basename "$a")
    echo "$n over D-Bus: pairable $(busctl get-property org.bluez /org/bluez/$n org.bluez.Adapter1 Pairable 2>&1);" \
         "discoverable $(busctl get-property org.bluez /org/bluez/$n org.bluez.Adapter1 Discoverable 2>&1)"
  done
  echo "bluetoothctl: $(bluetoothctl --timeout 3 show 2>&1 | grep -E 'Pairable|Discoverable:' | tr -s ' \t' ' ' | tr '\n' ';')"
  echo "main.conf set lines: $(grep -v -E '^[[:space:]]*(#|$)' /etc/bluetooth/main.conf | tr '\n' ' ')"
  inv=$(systemctl show -p InvocationID --value bluetooth)
  echo "bluetoothd on its settings since it last started: $(journalctl -q -b --no-pager -o cat _SYSTEMD_INVOCATION_ID=$inv | grep -i -E 'unknown (key|group)|main\.conf' | tail -5 | tr '\n' ';')"
  echo "kiosk $(systemctl is-active thinclient-kiosk)"
  ;;
control)
  a=$(adapter)
  [ -n "$a" ] || { echo "CHECK control agent: no adapter: NOT RUN"; exit 0; }
  # BlueZ's own signals are watched as well as read: with the image's PairableTimeout = 1 (1 January 2027) Pairable is
  # on for under 2 s, which a reading can miss
  stdbuf -oL busctl --json=short monitor org.bluez > $T/agent.mon 2>&1 &
  mp=$!
  sleep 1
  f=$T/agent.fifo; rm -f $f; mkfifo $f
  bluetoothctl < $f > $T/agent.out 2>&1 &
  bp=$!
  exec 7> $f
  printf 'agent NoInputNoOutput\ndefault-agent\n' >&7
  on=false
  for i in $(seq 1 25); do [ "$(rd $a Pairable)" = true ] && on=true; sleep 0.2; done
  kill $mp 2>/dev/null; wait $mp 2>/dev/null
  grep -q -E '"Pairable":\{"type":"b","data":true\}' $T/agent.mon && on=true
  exec 7>&-; sleep 1; kill $bp 2>/dev/null; wait $bp 2>/dev/null; sleep 4; rm -f $f
  off=$(busctl get-property org.bluez /org/bluez/$a org.bluez.Adapter1 Pairable 2>&1 | awk '{print $2}')
  echo "agent: $(grep -i -E 'agent registered|default agent' $T/agent.out | tr -d '\r' | sed 's/\x1b\[[0-9;]*m//g' | tr '\n' ';')"
  [ "$on" = true ] && [ "$off" = false ] && v=PASS || v=FAIL
  echo "CHECK control agent: pairable with a default agent=${on:-?}, after it ended=${off:-?}: $v"
  ;;
mem)
  echo "PC memory: $(awk '/^MemTotal|^MemAvailable/ {printf "%s %d MB; ", $1, $2 / 1024}' /proc/meminfo)out-of-memory kills this boot: $(journalctl -q -k -b --no-pager | grep -c -i 'out of memory: killed')"
  ;;
conftry)
  c=$T/main-pairable.conf
  sed '/^\[General\]/a Pairable = false' /etc/bluetooth/main.conf > $c
  mount --bind $c /etc/bluetooth/main.conf && echo "test settings file over the image's: $(grep -c '^Pairable = false' /etc/bluetooth/main.conf) Pairable line"
  systemctl restart bluetooth; sleep 8
  bash "$0" pairable
  umount /etc/bluetooth/main.conf; systemctl restart bluetooth; sleep 8
  echo "the image's settings file back: $(grep -c '^Pairable' /etc/bluetooth/main.conf) Pairable lines"
  bash "$0" pairable | head -2
  ;;
*) sed -n 2,65p "$0" ;;
esac
