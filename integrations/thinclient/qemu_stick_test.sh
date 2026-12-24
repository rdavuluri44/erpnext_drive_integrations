#!/bin/bash
# Try a stick image (P166) in a virtual PC with UEFI Secure Boot on (Microsoft keys enrolled, as a real PC ships):
# the PC starts from the stick as a USB disk, loads the system into memory and starts the kiosk. Results go to
# DIR/stick-test-<time>/: screen.png, serial.log, summary.txt.
#
#   sudo ./qemu_stick_test.sh --out DIR --version VERSION [--seconds 300] [--no-secure-boot] [--bios] [--cpu MODEL]
#                             [--memory MB] [--image FILE] [--keep-image] [--linger S] [--pc-ids UUID:SERIAL]
#                             [--stick-serial SERIAL]
#
# --bios (P221): an old BIOS PC instead (SeaBIOS, i440FX, the stick on a USB 2.0 controller). --cpu: the processor
# model the PC shows (default: the host's; Penryn for a Core 2 Duo of 2008 to 2010). --image: start this stick image
# instead of VERSION/stick.img (a copy changed for a test). The PC writes to a copy; --keep-image keeps that copy as
# stick-after.img in the test's folder (the slot marks, the vault), for a next test to start from. --linger: how long
# the PC keeps running after the kiosk started (default 15 s; the slot is marked good a minute after the kiosk).
# --image may also be a stick.img.xz (P239): it is unpacked onto the virtual stick as it streams and checked against
# the stick.img.sha256 beside it (stick_xz.py write), as a stick written from the download.
# --pc-ids (P227): give the PC a product UUID and a board serial, as a real PC has. Without it a virtual PC shows
# no IDs of its own (only the CPU's and the network card's), so a PC without TPM 2.0 counts as a weak PC.
# --stick-serial (P227 follow-up): the virtual stick's USB serial number (iSerial), so a test can start a copy of a
# stick on "another stick". Without it QEMU gives the stick a serial of its own.
set -euo pipefail
IMAGE='debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0'
die() { echo "qemu_stick_test.sh: $*" >&2; exit 1; }
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
out='' version='' seconds=300 sb=1 bios=0 cpu=host memory=4096 image='' keep=0 linger=15 pcids='' stickserial=''
while [ $# -gt 0 ]; do
  case "$1" in
    --out) out=$(readlink -f "$2"); shift 2 ;;
    --version) version=$2; shift 2 ;;
    --seconds) seconds=$2; shift 2 ;;
    --no-secure-boot) sb=0; shift ;;
    --bios) bios=1; sb=0; shift ;;
    --cpu) cpu=$2; shift 2 ;;
    --memory) memory=$2; shift 2 ;;
    --image) image=$(readlink -f "$2"); shift 2 ;;
    --keep-image) keep=1; shift ;;
    --linger) linger=$2; shift 2 ;;
    --pc-ids) pcids=$2; shift 2 ;;
    --stick-serial) stickserial=$2; shift 2 ;;
    *) die "unknown argument $1" ;;
  esac
done
[ -n "$image" ] || image="$out/$version/stick.img"
[ -f "$image" ] || die "no stick image at $image"
case "$image" in "$out"/*) ;; *) die "--image must be inside --out (it is mounted from there)" ;; esac
[ -e /dev/kvm ] || die "/dev/kvm is missing"
case "$pcids" in ''|[0-9a-f]*-*-*-*-*:[A-Za-z0-9]*) ;; *) die "--pc-ids is UUID:SERIAL (letters and digits)" ;; esac
case "$stickserial" in *[!A-Za-z0-9]*) die "--stick-serial is letters and digits" ;; esac
results="stick-test-$(date -u +%Y%m%dT%H%M%SZ)"; mkdir -p "$out/$results"
docker run --rm --privileged --device /dev/kvm -e VERSION="$version" -e SB="$sb" -e SECONDS_MAX="$seconds" \
  -e BIOS="$bios" -e CPU="$cpu" -e MEM="$memory" -e KEEP="$keep" -e LINGER="$linger" -e STICK="/out/${image#"$out"/}" \
  -e PCIDS="$pcids" -e STICKSERIAL="$stickserial" \
  -e R="/out/$results" -v "$out:/out" -v "$here:/module:ro" "$IMAGE" bash -euo pipefail -c '
apt-get -q update >/dev/null 2>&1
apt-get -q install -y --no-install-recommends qemu-system-x86 ovmf python3 >/dev/null
case "$STICK" in
  *.xz) python3 /module/stick_xz.py write "$STICK" /run/stick.img --yes > $R/written.txt; cat $R/written.txt ;;   # P239
  *) cp "$STICK" /run/stick.img ;;
esac
if [ "$BIOS" = 1 ]; then
  firmware=(-machine pc)
  usb=(-device usb-ehci,id=ehci -drive if=none,id=stick,format=raw,file=/run/stick.img
       -device usb-storage,bus=ehci.0,drive=stick,bootindex=1${STICKSERIAL:+,serial=$STICKSERIAL})
else
  if [ "$SB" = 1 ]; then vars=/usr/share/OVMF/OVMF_VARS_4M.ms.fd; code=/usr/share/OVMF/OVMF_CODE_4M.secboot.fd
  else vars=/usr/share/OVMF/OVMF_VARS_4M.fd; code=/usr/share/OVMF/OVMF_CODE_4M.fd; fi
  cp "$vars" /run/vars.fd
  firmware=(-machine q35,smm=on -global driver=cfi.pflash01,property=secure,value=on
            -drive if=pflash,format=raw,readonly=on,file="$code" -drive if=pflash,format=raw,file=/run/vars.fd)
  usb=(-device qemu-xhci -drive if=none,id=stick,format=raw,file=/run/stick.img
       -device usb-storage,drive=stick,bootindex=1${STICKSERIAL:+,serial=$STICKSERIAL})
fi
ids=()
if [ -n "$PCIDS" ]; then ids=(-uuid "${PCIDS%%:*}" -smbios "type=2,serial=${PCIDS#*:}"); fi
start=$(date +%s)
qemu-system-x86_64 -enable-kvm -cpu "$CPU" -smp 2 -m "$MEM" "${firmware[@]}" "${usb[@]}" "${ids[@]}" \
  -netdev user,id=n0 -device e1000,netdev=n0 -vga std -display none -serial file:$R/serial.log \
  -monitor unix:/run/qemu.mon,server,nowait -pidfile /run/qemu.pid -daemonize
mon() { python3 -c "import socket,sys,time; s=socket.socket(socket.AF_UNIX); s.connect(\"/run/qemu.mon\"); time.sleep(0.3); s.recv(4096); s.sendall((sys.argv[1]+\"\n\").encode()); time.sleep(0.5)" "$1"; }
echo "firmware: $([ "$BIOS" = 1 ] && echo BIOS || echo UEFI) | secure boot: $([ "$SB" = 1 ] && echo on || echo off) | cpu: $CPU | memory: $MEM MB" > $R/summary.txt
seen=""
while [ $(( $(date +%s) - start )) -lt "$SECONDS_MAX" ]; do
  if grep -q "Started thinclient-kiosk" $R/serial.log 2>/dev/null; then seen=1; echo "kiosk started: $(( $(date +%s) - start ))s after power-on" >> $R/summary.txt; break; fi
  sleep 2
done
[ -n "$seen" ] && sleep "$LINGER"
mon "screendump $R/screen.png -f png" >/dev/null || true
mon "quit" >/dev/null || true
sleep 2
if [ "$KEEP" = 1 ]; then cp /run/stick.img $R/stick-after.img; fi
grep -a -E "tc_slot|live-media|toram|Secure boot|Verifying|was not started|Failed|error" $R/serial.log | head -15 | cut -c1-200 >> $R/summary.txt || true
chmod -R a+rX $R
'
cat "$out/$results/summary.txt"
