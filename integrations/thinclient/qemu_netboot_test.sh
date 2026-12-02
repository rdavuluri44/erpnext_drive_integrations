#!/bin/bash
# Try a built thin-client image in a virtual machine that boots from the network exactly as an office PC would
# (P166): a stand-in for the office router hands out addresses, the rendered dnsmasq answers the network boot in
# proxy mode and serves TFTP, the rendered nginx snippet serves the image, and QEMU (4 GB, KVM) boots from the
# network card. Everything runs inside one throwaway privileged container with its own network; nothing touches
# the host's network.
#
#   sudo ./qemu_netboot_test.sh --out DIR --version VERSION [--firmware bios|uefi] [--gpu std|virtio|ramfb]
#        [--entry normal|messages] [--seconds 300]
# --gpu ramfb (UEFI only) gives the firmware's plain frame buffer and nothing else, as a PC whose graphics driver
# does not load; --entry messages picks the boot menu's "show messages" entry with the arrow key.
#
# DIR is build.sh's output folder. The image must be built from a profile whose boot server is 192.0.2.10 on
# 192.0.2.0/24 with boot.interface "br0" and boot.serial_log true (profile.example.json's test values plus those two).
# Results go to DIR/qemu-test-<firmware>-<time>/: screen.png, serial.log, the DHCP, TFTP and HTTP logs, summary.txt.
set -euo pipefail
IMAGE='debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0'
die() { echo "qemu_netboot_test.sh: $*" >&2; exit 1; }
out='' version='' firmware=bios seconds=300 gpu=std entry=normal
while [ $# -gt 0 ]; do
  case "$1" in
    --out) out=$(readlink -f "$2"); shift 2 ;;
    --version) version=$2; shift 2 ;;
    --firmware) firmware=$2; shift 2 ;;
    --seconds) seconds=$2; shift 2 ;;
    --gpu) gpu=$2; shift 2 ;;
    --entry) entry=$2; shift 2 ;;
    *) die "unknown argument $1" ;;
  esac
done
[ -d "$out/$version" ] || die "no image at $out/$version"
case "$firmware" in bios|uefi) ;; *) die "--firmware bios or uefi" ;; esac
case "$gpu" in std|virtio) ;; ramfb) [ "$firmware" = uefi ] || die "--gpu ramfb needs --firmware uefi" ;; *) die "--gpu std, virtio or ramfb" ;; esac
case "$entry" in normal|messages) ;; *) die "--entry normal or messages" ;; esac
[ -e /dev/kvm ] || die "/dev/kvm is missing: this test needs KVM"
grep -q 'http://192.0.2.10/' "$out/$version/boot.ipxe" || die "the image was not built for the test boot server 192.0.2.10"
grep -q '^interface=br0' "$out/server/dnsmasq-thinclient.conf" || die "the test needs boot.interface br0 in the profile"
results="qemu-test-$firmware-$gpu-$entry-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$out/$results"

docker run --rm --privileged --device /dev/kvm -e VERSION="$version" -e FIRMWARE="$firmware" \
  -e SECONDS_MAX="$seconds" -e GPU="$gpu" -e ENTRY="$entry" -e RESULTS="/out/$results" -v "$out:/out" "$IMAGE" bash -euo pipefail -c '
apt-get -q update >/dev/null 2>&1
apt-get -q install -y --no-install-recommends qemu-system-x86 ipxe-qemu seabios ovmf dnsmasq-base nginx-light \
  iproute2 iptables curl python3 >/dev/null 2>&1 || apt-get -q install -y --no-install-recommends qemu-system-x86 \
  ipxe-qemu seabios ovmf dnsmasq-base nginx iproute2 iptables curl python3 >/dev/null
R=$RESULTS
# The office network: a bridge with the boot server (this container) and a stand-in router in its own namespace.
ip link add br0 type bridge && ip addr add 192.0.2.10/24 dev br0 && ip link set br0 up
ip netns add router
ip link add vr type veth peer name vr-br
ip link set vr netns router && ip link set vr-br master br0 && ip link set vr-br up
ip netns exec router ip addr add 192.0.2.1/24 dev vr
ip netns exec router ip link set vr up && ip netns exec router ip link set lo up
ip netns exec router dnsmasq --conf-file=/dev/null --port=0 --dhcp-authoritative --log-dhcp \
  --dhcp-range=192.0.2.100,192.0.2.150,255.255.255.0,1h --dhcp-option=3,192.0.2.10 --dhcp-option=6,1.1.1.1 \
  --dhcp-leasefile=/run/router.leases --pid-file=/run/router.pid --log-facility=$R/router-dhcp.log
# The thin clients reach the internet through the boot server, as they would through the office router.
echo 1 > /proc/sys/net/ipv4/ip_forward
iptables -t nat -A POSTROUTING -s 192.0.2.0/24 ! -o br0 -j MASQUERADE
# The boot server: the rendered dnsmasq (proxy-DHCP and TFTP) and nginx snippet, unchanged.
mkdir -p /srv/thinclient/http /srv/thinclient/tftp /etc/thinclient
cp /out/tftp/undionly.kpxe /out/tftp/ipxe.efi /srv/thinclient/tftp/
cp -r "/out/$VERSION" /srv/thinclient/http/
ln -s "$VERSION/boot.ipxe" /srv/thinclient/http/boot.ipxe
chmod -R a+rX /srv/thinclient
cp /out/server/dnsmasq-thinclient.conf /etc/thinclient/
dnsmasq --test --conf-file=/etc/thinclient/dnsmasq-thinclient.conf
dnsmasq --conf-file=/etc/thinclient/dnsmasq-thinclient.conf --pid-file=/run/proxy.pid --log-facility=$R/proxy-dhcp.log
printf "events {}\nhttp {\n  access_log %s/http.log;\n  error_log %s/http-error.log;\n  server {\n    listen 192.0.2.10:80;\n    include /out/server/nginx-thinclient.conf;\n  }\n}\n" "$R" "$R" > /etc/nginx/thinclient-test.conf
nginx -c /etc/nginx/thinclient-test.conf
for f in undionly.kpxe ipxe.efi; do
  # From the office network, as a PC would (dnsmasq answers TFTP on the office interface only).
  if ip netns exec router curl -s --max-time 30 -o /tmp/$f tftp://192.0.2.10/$f && cmp -s /tmp/$f /srv/thinclient/tftp/$f; then
    echo "tftp $f: ok" >> $R/summary.txt
  else
    echo "tftp $f: FAILED" >> $R/summary.txt
  fi
done
ip netns exec router curl -s -o /dev/null -w "http boot.ipxe from the office network: %{http_code} (expect 200)\n" \
  http://192.0.2.10/thinclient/boot.ipxe >> $R/summary.txt
curl -s -o /dev/null -w "http boot.ipxe from outside the office network: %{http_code} (expect 403)\n" \
  http://192.0.2.10/thinclient/boot.ipxe >> $R/summary.txt
ip tuntap add tap0 mode tap && ip link set tap0 master br0 && ip link set tap0 up
if [ "$FIRMWARE" = uefi ]; then
  cp /usr/share/OVMF/OVMF_VARS_4M.fd /run/vars.fd
  fw="-machine q35 -drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd -drive if=pflash,format=raw,file=/run/vars.fd"
else
  fw="-machine pc"
fi
case "$GPU" in
  std) video="-vga std" ;;
  virtio) video="-vga none -device virtio-vga" ;;
  ramfb) video="-vga none -device ramfb" ;;
esac
start=$(date +%s)
# shellcheck disable=SC2086
qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m 4096 $fw -boot n \
  -netdev tap,id=n0,ifname=tap0,script=no,downscript=no -device e1000,netdev=n0,mac=52:54:00:16:60:01 \
  $video -display none -serial file:$R/serial.log -monitor unix:/run/qemu.mon,server,nowait \
  -pidfile /run/qemu.pid -daemonize
mon() { python3 -c "import socket,sys,time; s=socket.socket(socket.AF_UNIX); s.connect(\"/run/qemu.mon\"); time.sleep(0.3); s.recv(4096); s.sendall((sys.argv[1]+\"\n\").encode()); time.sleep(1.5); print(s.recv(65536).decode(errors=\"replace\"))" "$1"; }
mark() { echo "$1: $(( $(date +%s) - start ))s after power-on" >> $R/summary.txt; }
seen_kiosk="" seen_fetch=""
if [ "$ENTRY" = messages ]; then
  # The menu shows as soon as boot.ipxe is fetched; pick the second entry before its timeout.
  until grep "GET /thinclient/boot.ipxe HTTP/1.1\" 200" $R/http.log 2>/dev/null | grep -q iPXE || [ $(( $(date +%s) - start )) -ge 120 ]; do
    sleep 0.3
  done
  sleep 0.5
  mon "sendkey down" >/dev/null || true
  mon "sendkey ret" >/dev/null || true
  mark "show-messages entry chosen"
fi
while [ $(( $(date +%s) - start )) -lt "$SECONDS_MAX" ]; do
  if [ -z "$seen_fetch" ] && grep -q "filesystem.squashfs HTTP/1.1\" 200" $R/http.log 2>/dev/null; then seen_fetch=1; mark "system image fetched"; fi
  if [ -z "$seen_kiosk" ] && grep -q "Started thinclient-kiosk" $R/serial.log 2>/dev/null; then seen_kiosk=1; mark "kiosk started"; fi
  if grep -q "thinclient report:" $R/serial.log 2>/dev/null; then break; fi
  if [ -n "$seen_kiosk" ] && [ "$ENTRY" = messages ] && [ $(( $(date +%s) - start )) -ge 90 ]; then break; fi
  sleep 2
done
[ -n "$seen_kiosk" ] && sleep 20
mon "screendump $R/screen.png -f png" >/dev/null || true
mark "screenshot taken"
mon "quit" >/dev/null || true
sleep 2
{
  echo "--- from the serial console:"
  echo "gpu $GPU, entry $ENTRY"
  if grep -q "systemd.show_status=1" $R/serial.log; then echo "the show-messages entry booted (its command line is in the log)"; fi
  grep -E "printer|thinclient report|Started thinclient|Failed|cage|chromium|resolvconf|network/interfaces" $R/serial.log | grep -v "^\s*$" | tail -40 || true
  echo "--- proxy-DHCP answers:"
  grep -cE "proxy|PXE|bootfile|tags: ipxe" $R/proxy-dhcp.log || true
  echo "--- HTTP requests:"
  awk "{print \$7, \$9, \$10}" $R/http.log || true
} >> $R/summary.txt
chmod -R a+rX $R
'
echo "results: $out/$results"
cat "$out/$results/summary.txt"
