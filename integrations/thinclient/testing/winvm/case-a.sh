#!/bin/bash
# Case (a), first half: install.cmd from the TC_INSTALL drive.  case-a.sh <run> <snapshot>
export STICK=${STICK:-${WINVM_HOME:?}/img/stick.img}
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/tc.sh"
run=$1; snap=$2; L=$(tc_log "$run"); echo "$STICK" > "$L/stick-used.txt"
[ -n "${SKIPUP:-}" ] || tc_up "$run" "$snap" || exit 1
[ -n "${SKIPUP:-}" ] || tc_state "$run" before
d=$(tc_stick "$run"); tc_say "TC_INSTALL is $d:"
( n=0; while kill -0 "$(cat $W/run/$run/qemu.pid)" 2>/dev/null && [ ! -f "$L/a.done" ] && [ $n -lt 120 ]; do n=$((n+1)); winvm shot "$run" "$L/a-$(printf %03d $n).png" >/dev/null 2>&1; sleep 10; done ) &
tc_cmd "$run" install "$d" ""
tc_state "$run" after-install
touch "$L/a.done"
winvm usb-del "$run"
tc_say "case-a first half done"
