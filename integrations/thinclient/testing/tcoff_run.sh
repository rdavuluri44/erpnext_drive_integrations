#!/bin/bash
# TEST ONLY (P198, the last copy without a connection, 29 December 2026): the live proof in one virtual PC, as root on
# the build machine, with both locks held by the caller (the build lock, then the VM lock). At most 40 minutes (the
# caller's timeout); the PC goes down at the end whatever happens. Written with AI assistance (Claude).
#   TCOFF_DIR     results folder: lay.json, the gate's expect.txt and head.txt, work/ (shots, logs)
#   TCOFF_TESTING this testing folder (tcoff_try.py, tcoff_pc.py, tcbrowser_pc.py, tcpc.py), beside ../rootfs
#   TCOFF_IMAGE   the built version folder whose test stick the PC starts from
#   TCOFF_CONFIG  the harness's tc.conf
# expect.txt: "<sha256> <path in the PC>" for each changed file of the branch head named in head.txt.
B=${TCOFF_DIR:?}
T=${TCOFF_TESTING:?}
W=$B/work
V=${TCOFF_IMAGE:?}
C="--config ${TCOFF_CONFIG:?} --work $W"
x() { python3 $T/tcoff_try.py $C "$@"; }
step() { echo "=== $(date -u +%T) $*"; }
shot() { x shot "$1" > /dev/null; step "shot $1"; }
st() { x pc state | grep -E '^\{' | tail -1; }
wait_cover() {   # up to 25 s: a test every 15 s, then 5 s
  for i in 1 2 3 4 5; do sleep 5; s=$(st); echo "$s" | grep -q '\\"cover\\":true' && break; done
  step "cover after $((i * 5)) s: $(echo "$s" | grep -q '\\"cover\\":true' && echo up || echo DOWN)"
  echo "$s"
}
trap 'step down; x down 2>&1 | tail -1; docker rm -f tcd-off-try >/dev/null 2>&1; step released' EXIT
cd $T || exit 2

step "up (image $V)"
x up $V 2>&1 | tail -3
step "lay on the branch's files"
x pc lay | grep -E '^\{' | tail -1 > $B/lay.json
cat $B/lay.json
python3 - $B/lay.json $B/expect.txt <<'EOF' || { step "GATE: DIFFERENT or NOT COMPARED, stopped"; exit 1; }
import json, sys
try:
    got = json.load(open(sys.argv[1]))['sums']
except (OSError, ValueError, KeyError):
    print('GATE NOT COMPARED: nothing was laid')
    sys.exit(1)
bad = 0
for line in open(sys.argv[2]):
    want, path = line.split()
    same = got.get(path) == want
    bad += not same
    print(f"GATE {'same' if same else 'DIFFERENT'} {want[:16]} {path}")
sys.exit(1 if bad else 0)
EOF
step "GATE: every changed file in the running PC is the branch head's ($(cat $B/head.txt))"

step "setup: certificate, the stand-in Desk with the real Desk's sign-out (loopback), the kiosk again"
x pc cert | tail -1 | tee $B/cert.json
grep -q '"cert": "ok"' $B/cert.json || { step "PREPARE: no certificate, stopped"; exit 1; }
x tcb setup 2 | grep -E '^\{' | tail -1
x pc sites leave | tail -1
x pc deskcheck | tail -1 | tee $B/deskcheck.json
grep -q '"desk": "answers"' $B/deskcheck.json || { step "PREPARE: the stand-in Desk does not answer, stopped"; exit 1; }
for i in $(seq 1 20); do sleep 5; s=$(st); echo "$s" | grep -q 'tcdesk.example/?thinclient' && break; done
echo "$s"
x sh 'cat /usr/share/thinclient/consent-extension/desk.json' | tail -1
SINCE=$(x sh 'date +%s' | tail -1)

step "LNA, loopback: the worker's request and the page's own (any answer counts)"
x pc swfetch | tail -1
x pc pagefetch | tail -1
sleep 30
step "LNA, loopback: 30 s later (cover must be false)"
st
shot lna-loopback

step "keep: a copy from the Desk's page"
x pc keep 'a.person@example.test' | tail -1
sleep 3
st
step "idle 5 minutes, nothing touched"
sleep 300
st
step "cut the network: cable off, the Desk's address refused (cover expected within 25 s)"
x link off | tail -1
x pc cut | tail -1
wait_cover
shot cut-after-idle
x pc screen | tail -1

step "the worker stopped while the cover is up (mark undefined = a new worker)"
x pc swstop | tail -1
sleep 8
st
shot worker-stopped-still-away

step "Get help with the cover up: the question shows (no cover), withdrawn: the cover and the copy come back"
x pc gate | tail -1
x pc gatesend '{"type": "request", "id": "t1", "who": "Helper", "device": "tc", "timeout": 120}' | tail -1
sleep 4
st
shot help-request
x pc gatesend '{"type": "withdrawn", "id": "t1"}' | tail -1
sleep 6
st
shot help-withdrawn
step "Get help again: the question, then the strip with End now (no cover; the copy goes), ended: the cover again"
x pc gatesend '{"type": "request", "id": "t2", "who": "Helper", "device": "tc", "timeout": 120}' | tail -1
sleep 4
st
x pc gatesend '{"type": "active", "who": "Helper"}' | tail -1
sleep 4
st
shot help-active
x pc gatesend '{"type": "ended"}' | tail -1
sleep 6
st
shot help-ended

step "the network back (cover must go)"
x pc back | tail -1
x link on | tail -1
sleep 12
st
shot back

step "a large upload on a slow line (512 kbit/s shared, nftables): no cover expected"
x pc keep 'a.person@example.test' | tail -1
x pc throttle on | tail -1
x pc upload 4 | tail -1
for i in 1 2 3 4 5 6 7 8 9 10 11 12; do sleep 10; echo "$(st) $(x pc uploaded | tail -1)"; done
shot slow-upload
x pc throttle off | tail -1

step "the sign-out without a network"
x link off | tail -1
x pc cut | tail -1
wait_cover
# a person cannot click under the cover, so the sign-out is driven over DevTools (location.assign)
x pc nav 'https://desk.tcdesk.example/api/method/erpnext_drive_integrations.portal.sso.finish_logout' | tail -1
sleep 8
st
shot signout-no-network
x pc screen | tail -1
step "the worker stopped while the failed sign-out is parked"
x pc swstop | tail -1
sleep 8
st
step "the network back: the tab must go to the sign-out, then the sign-in page (not the Desk); no restart in 25 s"
K0=$(x sh 'date +%s' | tail -1)
x pc back | tail -1
x link on | tail -1
sleep 12
st
shot signout-back
sleep 15
x pc kiosk "$K0" | tail -1

step "the next person: the Desk again, then the network away (no copy, no cover)"
x pc navtab /login 'https://desk.tcdesk.example/' | tail -1
sleep 8
st
x link off | tail -1
x pc cut | tail -1
sleep 25
st
shot next-person
x pc screen | tail -1

step "a sign-out that drops at the sign-in gate's sign_out: the copy goes, the next person sees nothing"
x pc back | tail -1
x link on | tail -1
sleep 10
x pc keep 'a.person@example.test' | tail -1
sleep 3
st
x link off | tail -1
x pc cut | tail -1
x pc nav 'https://desk.tcdesk.example/outpost.goauthentik.io/sign_out' | tail -1
sleep 8
st
shot outpost-signout-no-network
x pc back | tail -1
x link on | tail -1
sleep 12
st
step "(outpost) no kiosk restart since the network came back"
x pc kiosk "$K0" | tail -1
x pc navtab /login 'https://desk.tcdesk.example/' | tail -1
sleep 8
x link off | tail -1
x pc cut | tail -1
sleep 25
st
shot outpost-next-person
x pc back | tail -1
x link on | tail -1
sleep 10
st

step "a 500, the worker stopped, /login reached within the 15 s; the next person; the worker stopped again: no restart"
x pc keep 'a.person@example.test' | tail -1
x pc sites 500 | tail -1
K1=$(x sh 'date +%s' | tail -1)
x pc nav 'https://desk.tcdesk.example/api/method/erpnext_drive_integrations.portal.sso.finish_logout' | tail -1
sleep 2
x pc swstop | tail -1
x pc nav 'https://desk.tcdesk.example/login' | tail -1
sleep 3
x pc swstop | tail -1
st
x pc sites leave | tail -1
x pc navtab /login 'https://desk.tcdesk.example/' | tail -1
sleep 6
st
x pc swstop | tail -1
sleep 25
step "(500, /login, next person) no kiosk restart since the 500"
x pc kiosk "$K1" | tail -1
st

step "a cut between the Desk's /login and the sign-in service: the start page, then the Desk once it is back"
x pc navtab tcdesk.example 'https://desk.tcdesk.example/login' | tail -1
sleep 5
x link off | tail -1
x pc cut | tail -1
x pc nav 'https://signin.tcdesk.example/if/flow/default-authentication-flow/' | tail -1
x pc seen 12 | tail -1
shot signin-cut
x pc screen | tail -1
x pc back | tail -1
x link on | tail -1
x pc seen 20 | tail -1
st

step "the Desk's sign-out answers 500 every time (network up): the copy goes, the kiosk restarts, /login within 40 s"
x pc keep 'a.person@example.test' | tail -1
x pc cookie 1 | tail -1
sleep 3
st
x pc sites 500 | tail -1
K=$(x sh 'date +%s' | tail -1)
x pc nav 'https://desk.tcdesk.example/api/method/erpnext_drive_integrations.portal.sso.finish_logout' | tail -1
sleep 5
st
shot signout-500
login=no
for i in $(seq 1 14); do
  sleep 5
  s=$(st 2>/dev/null)
  if echo "$s" | grep -q 'tcdesk.example/login'; then login=yes; break; fi
done
step "after $((5 + i * 5)) s: at /login: $login"
echo "$s"
x pc kiosk "$K" | tail -1
x pc cookie - | tail -1
shot signout-500-after
x pc sites leave | tail -1
x pc deskcheck | tail -1
step "the next person after the 500"
x pc navtab /login 'https://desk.tcdesk.example/' | tail -1
sleep 8
st

step "LNA, private address: the Desk on a private address (tcoff_pc.PRIVATE), the kiosk again"
x pc private | tail -1
x pc unitlog tcoff-sites10.service | tail -1
x pc deskcheck private | tail -1 | tee $B/deskcheck10.json
# "private": 0 proves nothing (systemd-run answers 0 even when the stand-in stops at once): only an answer counts
if grep -q '"desk": "answers"' $B/deskcheck10.json; then
  for i in $(seq 1 20); do sleep 5; s=$(st); echo "$s" | grep -q 'tcdesk.example/?thinclient' && break; done
  echo "$s"
  x pc swfetch | tail -1
  x pc pagefetch | tail -1
  sleep 30
  step "LNA, private: 30 s later (cover must be false)"
  st
  shot lna-private
else
  step "LNA, private: NOT RUN (the stand-in on the private address does not answer)"
fi
x pc loopback | tail -1
for i in $(seq 1 20); do sleep 5; s=$(st); echo "$s" | grep -q 'tcdesk.example/?thinclient' && break; done
step "the Desk on the loopback again"
echo "$s"
x pc deskcheck | tail -1

step "a failed first load: the start page's test passes, the Desk's load gets no answer: back to the start page"
x pc sites leave | tail -1
x pc firstfail on | tail -1
x sh 'systemctl restart thinclient-kiosk.service; echo restarted' | tail -1
x pc seen 30 | tail -1
shot first-load-failed
x pc screen | tail -1
x pc firstfail off | tail -1
x pc seen 20 | tail -1
st
shot first-load-then-desk

step "a start without a network: cable off, the kiosk again: the start page's text, then the Desk once it is back"
x link off | tail -1
x pc cut | tail -1
x sh 'systemctl restart thinclient-kiosk.service; echo restarted' | tail -1
sleep 30
st
x pc screen | tail -1
shot start-without-network
x pc back | tail -1
x link on | tail -1
x pc seen 25 | tail -1
st
shot start-then-desk

step "the log lines (the last copy, the sign-out step)"
x pc journal "$SINCE" | tail -1
step "end"
