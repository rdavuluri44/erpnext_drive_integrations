#!/bin/bash
# TEST ONLY: INSIDE the kept-on virtual PC (tcbt_try.py puts it in /run/tc-test/bt), as root over the test shell.
# Nothing sent through the test shell has an exclamation mark (it is an interactive bash with history expansion); the
# page scripts live here, in this file, and never travel on the command line.
#   btpc.sh cert | setup | deskcheck | work   the stand-in Desk and sites (as the sound run), the start page's Work pick
#   btpc.sh show SITE | hide         the Web window shown with that site; the Desk shown again
#   btpc.sh bt                       the PC's Bluetooth as BlueZ and the kernel see it (controllers, radio switches)
#   btpc.sh vhci                     a virtual controller: the kernel's hci_vhci and BlueZ's btvirt (one controller)
#   btpc.sh poweroff | poweron       BlueZ powers the controller off or on (the radio switch untouched)
#   btpc.sh block | unblock          the controller's radio switch blocked or lifted in software (rfkill)
#   btpc.sh caps PORT MATCH          PublicKeyCredential.getClientCapabilities() in that page
#   btpc.sh make PORT MATCH          navigator.credentials.create for a passkey (not awaited: the prompt stays up)
#   btpc.sh use PORT MATCH           navigator.credentials.get with no listed credential (a passkey sign-in)
#   btpc.sh result PORT MATCH        what the last make or use gave so far
#   btpc.sh abort PORT MATCH         the page cancels its own request (AbortController), then the result
#   btpc.sh files                    sha256 of the image's Bluetooth and passkey files (read inside the PC)
#   btpc.sh kiosk                    the kiosk started again (the browser starts with the state as it is now)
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

bt_state() {
  echo "bluetooth.service $(systemctl is-active bluetooth 2>&1)"
  echo "controllers (kernel): $(ls /sys/class/bluetooth 2>/dev/null | tr '\n' ' ')"
  for r in /sys/class/rfkill/rfkill*; do
    [ -e "$r/type" ] || continue
    [ "$(cat "$r/type")" = bluetooth ] && echo "radio switch $(basename "$r") $(cat "$r/name"): soft=$(cat "$r/soft") hard=$(cat "$r/hard")"
  done
  echo "BlueZ: $(bluetoothctl --timeout 3 show 2>&1 | grep -E 'Controller|Powered|PowerState|Discovering|No default' | tr -s ' \t' ' ' | tr '\n' ';')"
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
  for r in /sys/class/rfkill/rfkill*; do
    [ "$(cat "$r/type" 2>/dev/null)" = bluetooth ] && echo $v > "$r/soft" && echo "$(basename "$r"): soft=$(cat "$r/soft")"
  done
  sleep 2; bt_state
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
           /usr/local/sbin/thinclient-bluetooth-on /usr/local/lib/thinclient/tcbt.py; do
    sha256sum "$f" 2>&1
  done
  echo "chromium: $(chromium --version 2>&1 | head -1)"
  ;;
kiosk)
  systemctl restart thinclient-kiosk; sleep 3; echo "kiosk $(systemctl is-active thinclient-kiosk)"
  ;;
*) sed -n 2,20p "$0" ;;
esac
