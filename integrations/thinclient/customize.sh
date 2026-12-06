#!/bin/bash
# Called by build.sh through mmdebstrap's customize hook (P166): turns the freshly installed Debian into the
# kiosk. $1 is the new system's root folder, $2 build.sh's work folder (with render/ and build.env).
set -euo pipefail
root=$1 work=$2
# shellcheck disable=SC1091
. "$work/render/build.env"
in_root() { chroot "$root" "$@"; }

echo "== our files"
cp -a "$work/render/rootfs/." "$root/"
chmod 755 "$root/usr/local/bin/thinclient-browser" "$root/usr/local/sbin/thinclient-printers" \
  "$root/usr/local/sbin/thinclient-report" "$root/usr/local/sbin/thinclient-downloads"
chmod 644 "$root/etc/chromium/policies/managed/thinclient.json"

# live-boot's network step writes the start-up network settings into these two folders (9990-netbase.sh,
# 9990-main.sh: resolv.conf is a link to systemd-resolved, so it assumes resolvconf). Neither file is used here
# (systemd-networkd and resolved take over), but without the folders it prints errors at every start.
mkdir -p "$root/etc/network" "$root/etc/resolvconf/resolv.conf.d"

echo "== the kiosk user (no password, no shell) and a locked root"
groups=video,render,input
if [ "$TC_BLUETOOTH" = yes ]; then groups="$groups,bluetooth"; fi
in_root useradd --create-home --user-group --shell /usr/sbin/nologin --groups "$groups" kiosk
in_root usermod --lock --shell /usr/sbin/nologin root
mkdir -p "$root/home/kiosk/Downloads"; in_root chown kiosk:kiosk /home/kiosk/Downloads; chmod 700 "$root/home/kiosk/Downloads"

echo "== time zone"
ln -sf "/usr/share/zoneinfo/$TC_TIMEZONE" "$root/etc/localtime"
echo "$TC_TIMEZONE" > "$root/etc/timezone"
printf '127.0.0.1\tlocalhost\n127.0.1.1\tthinclient\n::1\tlocalhost ip6-localhost ip6-loopback\n' > "$root/etc/hosts"

echo "== services"
in_root systemctl enable thinclient-kiosk.service thinclient-downloads.service thinclient-printers.service thinclient-printers.timer \
  thinclient-report.timer systemd-networkd.service systemd-resolved.service systemd-timesyncd.service cups.service
if [ "$TC_TIME_WAIT" -gt 0 ]; then
  in_root systemctl enable systemd-time-wait-sync.service
fi
if [ "$TC_BLUETOOTH" = yes ]; then
  in_root systemctl enable bluetooth.service
fi
in_root systemctl set-default graphical.target
# No login prompt anywhere: no consoles, no serial login, no debug shell, no Ctrl+Alt+Del reboot.
in_root systemctl mask getty@.service serial-getty@.service autovt@.service console-getty.service \
  container-getty@.service debug-shell.service ctrl-alt-del.target

echo "== the boot loaders for the boot server (Debian's ipxe package, same snapshot)"
in_root sh -c 'cd /tmp && apt-get download -q ipxe >/dev/null'
mkdir -p "$work/ipxe"
dpkg-deb -x "$root"/tmp/ipxe_*.deb "$work/ipxe"
rm -f "$root"/tmp/ipxe_*.deb

echo "== kernel modules the thin client never uses"
for kernel_dir in "$root"/usr/lib/modules/*; do
  # A dropped folder must not hold anything a needed driver depends on. depmod run after the drop would quietly
  # leave such a dependency out, and the driver would fail only on real hardware (the first office PC lost its
  # screen that way: cec.ko). So check the full dependency chains in Debian's own modules.dep before dropping.
  python3 - "$kernel_dir" $TC_DROP_MODULE_DIRS <<'PY'
import os, re, sys
kernel_dir, drops = sys.argv[1], sys.argv[2:]
deps = {}
for line in open(os.path.join(kernel_dir, 'modules.dep')):
    mod, _, rest = line.partition(':')
    deps[mod.strip()] = rest.split()
# The drivers the thin client cannot do without: screen, network, keyboard and mouse, USB, Bluetooth.
# Their own dependencies (acpi video, wmi, cec, i2c and the rest) are checked through modules.dep's full chains.
needed = re.compile(r'^kernel/(drivers/(gpu|net/ethernet|bluetooth|usb/(host|core))/'
                    r'|drivers/hid/(hid\.ko|hid-generic\.ko|usbhid/)'
                    r'|drivers/input/(evdev|mousedev|serio/|keyboard/atkbd|mouse/psmouse)|net/bluetooth/)')
dropped = lambda m: any(m == d or m.startswith(d + '/') for d in drops)
broken, orphans = set(), set()
for mod, chain in deps.items():
    if dropped(mod):
        continue
    lost = [d for d in chain if dropped(d)]
    if lost and needed.match(mod):
        broken.update(f'  {mod} needs {d}' for d in lost)
    elif lost:
        orphans.add(mod)
if broken:
    print('a needed driver depends on a module in drop_module_dirs:', file=sys.stderr)
    print('\n'.join(sorted(broken)[:20]), file=sys.stderr)
    sys.exit(1)
# Modules that could only load with a dropped one (a MIDI keyboard needs sound) go too, so nothing is half there.
for mod in sorted(orphans):
    os.remove(os.path.join(kernel_dir, mod))
print(f'module check: {sum(1 for m in deps if needed.match(m))} needed drivers keep every dependency; '
      f'{len(orphans)} other modules removed with the dropped folders')
PY
  for d in $TC_DROP_MODULE_DIRS; do
    rm -rf "${kernel_dir:?}/$d"
  done
  in_root depmod -a "$(basename "$kernel_dir")"
done

if [ "$TC_DROP_WIFI_FIRMWARE" = yes ]; then
  echo "== Wi-Fi firmware (no Wi-Fi drivers in the image; Bluetooth and network-card firmware stay)"
  fw="$root/usr/lib/firmware"
  find "$fw" \( -name 'iwlwifi-*' -o -path '*/intel/iwlwifi/*' -o -path '*/ath9k_htc/*' -o -path '*/ath10k/*' \
    -o -path '*/ath11k/*' -o -path '*/ath12k/*' -o -path '*/ath6k/*' -o -path '*/rtlwifi/*' -o -path '*/rtw88/*' \
    -o -path '*/rtw89/*' -o -path '*/mediatek/WIFI_*' -o -path '*/mediatek/mt7996/*' -o -name 'mt7601u.bin*' \
    -o -path '*/brcm/brcmfmac*' -o -name 'htc_*.fw*' -o -name 'ar9271.fw*' -o -name 'ar7010*.fw*' \
    -o -name 'ar5523.bin*' \) \( -type f -o -type l \) -delete
  find "$fw" -xtype l -delete
  find "$fw" -type d -empty -delete
fi

echo "== start-up image (live-boot)"
in_root update-initramfs -u -k all

echo "== package list"
in_root dpkg-query -W -f '${Package}\t${Version}\n' | sort > "$work/packages.txt"

echo "== trim"
# Chromium's interface languages: keep only the profile's language and English (US, and GB, which en-IN and
# other English regions use).
lang_pak="$root/usr/lib/chromium/locales"
if [ -d "$lang_pak" ]; then
  find "$lang_pak" -name '*.pak' ! -name 'en-US.pak' ! -name 'en-GB.pak' ! -name "$TC_LANGUAGE.pak" -delete
fi
rm -f "$root/etc/apt/sources.list" "$root"/etc/apt/sources.list.d/*
rm -rf "$root"/var/lib/apt/lists/* "$root"/var/cache/apt/* "$root"/var/cache/debconf/*-old "$root"/tmp/* \
  "$root"/var/tmp/*
find "$root/var/log" -type f -delete
: > "$root/etc/machine-id"
rm -f "$root/var/lib/dbus/machine-id"
