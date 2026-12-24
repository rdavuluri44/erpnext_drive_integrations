#!/bin/bash
# Helpers for the Windows test round. Source it:  . "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/tc.sh"
export PATH=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd):$PATH
W=${WINVM_HOME:?WINVM_HOME is not set}
STICK=${STICK:-$W/img/stick-20261219-43393d2.img}
tc_log() { mkdir -p "$W/log/round/$1"; echo "$W/log/round/$1"; }
tc_say() { echo "$(date -u +%T) $*"; }
tc_state() {   # tc_state <run> <label>
  local L; L=$(tc_log "$1"); winvm ssh "$1" 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\ProgramData\state.ps1' 2>&1 | tr -d '\r' > "$L/state-$2.txt"; tc_say "state $2 written ($(grep -c . "$L/state-$2.txt") lines; $(grep -a "IDS DISTINCT" "$L/state-$2.txt"))"; }
tc_up() {      # tc_up <run> <snapshot>: new PC, started, state.ps1 inside, stick plugged in
  winvm new "$1" "$2" && winvm start "$1" && winvm wait-ssh "$1" 900 || return 1
  winvm put "$1" $(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/state.ps1 C:/ProgramData/state.ps1; winvm put "$1" $(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/killer.ps1 C:/ProgramData/killer.ps1; }
tc_stick() {   # plug the stick in and print TC_INSTALL's letter
  winvm usb-add "$1" "$STICK" >/dev/null 2>&1; local d=""; for _ in 1 2 3 4 5 6; do sleep 10; d=$(winvm ps "$1" '(Get-Volume -FileSystemLabel TC_INSTALL -ErrorAction SilentlyContinue).DriveLetter' 2>/dev/null | tr -d '\r\n '); [ -n "$d" ] && break; done; echo "$d"; }
tc_cmd() {     # tc_cmd <run> <label> <drive letter> <answers, \n separated>: install.cmd as the person runs it
  local L; L=$(tc_log "$1"); tc_say "install.cmd starts ($2)"
  printf "$4\n\n" | winvm ssh "$1" -o ServerAliveInterval=10 -o ServerAliveCountMax=6 "cmd /c $3:\\install.cmd" > "$L/screen-$2.txt" 2>&1
  tc_say "install.cmd ended (ssh exit $?)"; tr -d '\r' < "$L/screen-$2.txt" | grep -av '^\s*$' | cut -c1-240; }
tc_restart() { # Windows restart; started-time reset so wait-ssh times it
  winvm ssh "$1" "shutdown /r /t 0 /f" >/dev/null 2>&1; sleep 20; date +%s > "$W/run/$1/started"; }
tc_menu_windows() {  # tc_menu_windows <run> <label> [reset|restart]: start, hold Space for the boot list, choose the Windows line
  local L n0 i; L=$(tc_log "$1"); n0=$(cat -v "$W/run/$1/serial.log" | grep -c "starting Boot")
  if [ "${3:-reset}" = restart ]; then winvm ssh "$1" "shutdown /r /t 0 /f" >/dev/null 2>&1; else winvm reset "$1"; fi
  for i in $(seq 600); do [ "$(cat -v "$W/run/$1/serial.log" | grep -c "starting Boot")" -gt "$n0" ] && break; winvm keys "$1" spc; sleep 0.2; done
  for i in $(seq 12); do winvm keys "$1" spc; sleep 0.2; done; sleep 2
  cat -v "$W/run/$1/serial.log" | grep -a "starting Boot" | tail -n 1 | cut -c1-90
  winvm shot "$1" "$L/$2-list.png" >/dev/null; winvm keys "$1" down; sleep 1; winvm shot "$1" "$L/$2-list-windows.png" >/dev/null; winvm keys "$1" ret
  date +%s > "$W/run/$1/started"; tc_say "Windows line chosen"
  if winvm wait-ssh "$1" ${TC_WAIT:-600}; then winvm shot "$1" "$L/$2-windows-up.png" >/dev/null; tc_say "$2: Windows started from the menu"; else winvm shot "$1" "$L/$2-NO-WINDOWS.png"; tc_say "$2: Windows did NOT answer"; return 1; fi; }
tc_win_restart() {  # restart straight into Windows once through the firmware (BootNext), as our menu's Windows line does
  winvm ps "$1" 'bcdedit /set "{fwbootmgr}" bootsequence "{bootmgr}" | Out-Null; shutdown /r /t 0 /f' >/dev/null 2>&1; sleep 25; date +%s > "$W/run/$1/started"
  if winvm wait-ssh "$1" 900; then tc_say "Windows is back ($2)"; else winvm shot "$1" "$(tc_log "$1")/$2-NO-WINDOWS.png"; tc_say "Windows did NOT come back ($2)"; return 1; fi; }
tc_shots() {        # a screenshot every 15 s while the case runs
  local L n=0; L=$(tc_log "$1"); while kill -0 "$(cat "$W/run/$1/qemu.pid" 2>/dev/null)" 2>/dev/null && [ ! -f "$L/case.done" ] && [ $n -lt 240 ]; do n=$((n+1)); winvm shot "$1" "$L/shot-$(printf %03d $n).png" >/dev/null 2>&1; sleep 15; done; }
tc_bl_wait() {      # tc_bl_wait <run> <drive> <pattern>: until "VolumeStatus ProtectionStatus" matches
  local s i; for i in $(seq 150); do s=$(winvm ps "$1" "\$v = Get-BitLockerVolume $2; \"\$(\$v.VolumeStatus) \$(\$v.ProtectionStatus) \$(\$v.EncryptionPercentage)\"" 2>/dev/null | tr -d '\r'); case $s in $3) break;; esac; sleep 10; done; tc_say "BitLocker $2 $s"; }
tc_ourmenu_windows() {  # tc_ourmenu_windows <run> <label>: restart Windows, Space + Enter, our menu, the Windows line
  local L n0 i; L=$(tc_log "$1"); n0=$(cat -v "$W/run/$1/serial.log" | grep -c "starting Boot")
  winvm ssh "$1" "shutdown /r /t 0 /f" >/dev/null 2>&1
  for i in $(seq 900); do [ "$(cat -v "$W/run/$1/serial.log" | grep -c "starting Boot")" -gt "$n0" ] && break; winvm keys "$1" spc; sleep 0.2; done
  for i in 1 2 3 4 5 6; do winvm keys "$1" spc; sleep 0.3; done; sleep 4
  winvm shot "$1" "$L/$2-list.png" >/dev/null; winvm keys "$1" ret; tc_say "Enter on the list"
  for i in $(seq 40); do sleep 5; cat -v "$W/run/$1/serial.log" | tail -c 400 | grep -aq "Make a new stick" && break; done; sleep 3
  winvm shot "$1" "$L/$2-menu.png" >/dev/null; winvm keys "$1" down; sleep 1; winvm shot "$1" "$L/$2-menu-windows.png" >/dev/null
  n0=$(cat -v "$W/run/$1/serial.log" | grep -c "starting Boot"); winvm keys "$1" ret; tc_say "Windows chosen in our menu"; sleep 4; winvm shot "$1" "$L/$2-after-4s.png" >/dev/null
  for i in $(seq 90); do [ "$(cat -v "$W/run/$1/serial.log" | grep -c "starting Boot")" -gt "$n0" ] && break; sleep 1; done
  date +%s > "$W/run/$1/started"; tc_say "next start: $(cat -v "$W/run/$1/serial.log" | grep -a "starting Boot" | tail -n 1 | cut -c18-60)"
  if winvm wait-ssh "$1" 900; then winvm shot "$1" "$L/$2-windows-up.png" >/dev/null; tc_say "$2: Windows is up"; else winvm shot "$1" "$L/$2-NO-WINDOWS.png"; tc_say "$2: Windows did NOT answer"; fi; }
