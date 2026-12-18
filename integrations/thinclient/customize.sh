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
  "$root/usr/local/sbin/thinclient-report" "$root/usr/local/sbin/thinclient-downloads" "$root/usr/local/sbin/thinclient-wifi" "$root/usr/local/sbin/thinclient-stick" \
  "$root/usr/local/sbin/thinclient-install" "$root/usr/local/sbin/thinclient-make-stick" \
  "$root/usr/local/sbin/thinclient-erase-install" "$root/usr/local/sbin/thinclient-reset" \
  "$root/usr/local/sbin/thinclient-check-pc"   # P293
chmod 755 "$root/usr/local/sbin/thinclient-tailnet" "$root/usr/local/sbin/thinclient-vnc"   "$root/usr/local/sbin/thinclient-settings" "$root/usr/local/sbin/thinclient-vnc-gate"   "$root/usr/local/sbin/thinclient-consent-host"   "$root/usr/local/sbin/thinclient-support-report"   "$root/usr/local/sbin/thinclient-bluetooth-on"
chmod 755 "$root/usr/local/sbin/thinclient-enrol"   # P235: the Universal Client's enrolment
chmod 755 "$root/usr/local/sbin/thinclient-ssh" "$root/usr/local/sbin/tc-diag"   # P287: the admins' SSH, the bundle
chmod 644 "$root/etc/ssh/sshd_config.d/thinclient.conf"
# P266: "Remove Windows from this PC"; P265: the uninstaller an office desktop uses from its own start menu.
chmod 755 "$root/usr/local/sbin/thinclient-remove-system" "$root/usr/local/share/thinclient/linux/uninstall-thinclient.sh"
# P221: the image check at every start (the start-up image's hook, the check script; the live-boot step is read, not run).
chmod 755 "$root/etc/initramfs-tools/hooks/thinclient-verify" "$root/usr/local/lib/thinclient/tc-verify-slot"
if [ -e "$root/etc/chromium/policies/managed/thinclient.json" ]; then
  chmod 644 "$root/etc/chromium/policies/managed/thinclient.json"
fi
# P194: the support-screen consent prompt is our own browser extension; Chromium reaches its helper through native
# messaging only (a web page cannot), and the helper talks to the VNC gate over a socket only the kiosk user opens.
mkdir -p "$root/etc/chromium/native-messaging-hosts"
cp "$root/usr/share/thinclient/in.unformat.thinclient_consent.json" "$root/etc/chromium/native-messaging-hosts/"

echo "== the private-network client (P194; the publisher's static build, pinned and checked)"
python3 - "$TC_TAILSCALE_URL" "$TC_TAILSCALE_SHA256" "$work/tailscale.tgz" <<'FETCH'
import hashlib, sys, urllib.request
url, want, dest = sys.argv[1:]
with urllib.request.urlopen(url, timeout=120) as response, open(dest, 'wb') as out:
    out.write(response.read())
got = hashlib.sha256(open(dest, 'rb').read()).hexdigest()
if got != want:
    sys.exit(f'tailscale download: SHA-256 {got} is not the pinned {want}')
print('tailscale download checked against the pinned SHA-256')
FETCH
mkdir -p "$work/tailscale"
tar -xzf "$work/tailscale.tgz" -C "$work/tailscale" --strip-components=1
install -m 755 "$work/tailscale/tailscale" "$root/usr/bin/tailscale"
install -m 755 "$work/tailscale/tailscaled" "$root/usr/sbin/tailscaled"
mkdir -p "$root/usr/share/doc/tailscale"
printf 'Tailscale %s, BSD-3-Clause, https://github.com/tailscale/tailscale (static build from the publisher)\n' \
  "$(basename "$TC_TAILSCALE_URL")" > "$root/usr/share/doc/tailscale/copyright"
rm -rf "$work/tailscale" "$work/tailscale.tgz"

# live-boot's network step writes the start-up network settings into these two folders (9990-netbase.sh,
# 9990-main.sh: resolv.conf is a link to systemd-resolved, so it assumes resolvconf). Neither file is used here
# (systemd-networkd and resolved take over), but without the folders it prints errors at every start.
mkdir -p "$root/etc/network" "$root/etc/resolvconf/resolv.conf.d"

echo "== the kiosk user (no password, no shell) and a locked root"
groups=video,render,input
if [ "$TC_BLUETOOTH" = yes ]; then groups="$groups,bluetooth"; fi
in_root useradd --create-home --user-group --shell /usr/sbin/nologin --groups "$groups" kiosk
# root: no password ever (locked) and no console login (no getty); its shell is bash only for the admins' SSH by key
# (P287: with nologin, sshd accepted the admin's key and then answered "This account is currently not available").
in_root usermod --lock --shell /bin/bash root
mkdir -p "$root/home/kiosk/Downloads"; in_root chown kiosk:kiosk /home/kiosk/Downloads; chmod 700 "$root/home/kiosk/Downloads"

echo "== the Web app (P219): its own user, no home, no shell; its services (off while the settings list no sites)"
chmod 755 "$root/usr/local/sbin/thinclient-web-ctl" "$root/usr/local/sbin/thinclient-web-helper" \
  "$root/usr/local/bin/thinclient-web-browser"
chmod 644 "$root/usr/share/thinclient/sway/config"
chmod 755 "$root/usr/local/lib/thinclient/tctouchpad"   # P247: sway and thinclient-settings set the touchpad with it
# sway (owner, 11 December 2026) runs without Xwayland: an X11 program would bypass the Web browser's security context.
if in_root dpkg-query -W -f='${Status}' xwayland 2>/dev/null | grep -q 'install ok installed'; then
  echo "customize.sh: xwayland must not be in the image (sway runs with xwayland disable)" >&2; exit 1
fi
in_root useradd --system --user-group --no-create-home --home-dir /home/tcweb --shell /usr/sbin/nologin \
  --groups video,render tcweb
chmod 644 "$root/etc/thinclient-web/hosts"
in_root systemctl enable thinclient-web-ctl.service thinclient-web-helper.service

echo "== Work and Personal (P236): the personal profile's user (no home on disk, no shell), its services"
chmod 755 "$root/usr/local/sbin/thinclient-profile-ctl" "$root/usr/local/sbin/thinclient-personal-dns" \
  "$root/usr/local/bin/thinclient-personal-browser" "$root/usr/local/lib/thinclient/tcpersonal-bar"
in_root useradd --system --user-group --no-create-home --home-dir /home/tcpersonal --shell /usr/sbin/nologin \
  --groups video,render tcpersonal
mkdir -p "$root/etc/thinclient-personal/policy.d"
if [ ! -s "$root/usr/share/thinclient/personal/blocklist/adult.txt" ]; then
  echo "customize.sh: the personal profile's block list is missing (blocklist.py build)" >&2; exit 1
fi
in_root systemctl enable thinclient-profile-ctl.service

echo "== the monitor off and the power-off when idle (P251)"
chmod 755 "$root/usr/local/sbin/thinclient-power" "$root/usr/local/lib/thinclient/tcpower-bar"
in_root systemctl enable thinclient-power.service

echo "== the host for desk VMs (P281): the host screen's user and each desk's QEMU user"
chmod 755 "$root/usr/local/sbin/thinclient-host" "$root/usr/local/sbin/thinclient-desk"
in_root test -x /usr/bin/qemu-system-x86_64 || { echo "customize.sh: QEMU is missing (P281)" >&2; exit 1; }
in_root test -e /usr/lib/x86_64-linux-gnu/qemu/ui-gtk.so || { echo "customize.sh: QEMU's screen (qemu-system-gui) is missing (P281)" >&2; exit 1; }
in_root useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin \
  --groups video,render tchost
for n in 1 2 3 4; do
  extra=kvm,render,video
  if [ "$n" = 1 ]; then extra="$extra,audio"; fi   # desk 1 has the PC's own sound
  in_root useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin \
    --groups "$extra" "tcdesk$n"
done
# The mode at every start; the host service runs only on a host, the two desk-side units only in a desk VM (their
# conditions). The host screen and the desks (thinclient-desk@N) are started by the host service only.
in_root systemctl enable thinclient-host-mode.service thinclient-host.service \
  thinclient-desk-env.service thinclient-desk.service
echo "== the build VM (P279): on demand, the admin only; its check, QEMU's user and the connection proxy's user"
chmod 755 "$root/usr/local/sbin/thinclient-buildvm"
in_root useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin tcbuild
in_root useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin tcbuildproxy
in_root test -x /usr/bin/qemu-system-x86_64 || { echo "customize.sh: QEMU is missing (P279)" >&2; exit 1; }
# Only the check runs at start; the socket is enabled for one start by the check when every condition holds, the VM
# itself only by a connection.
in_root systemctl enable thinclient-buildvm-check.service
# The VM's own system: fetched once when the PC qualifies (the check starts it), and looked for again once a day.
in_root systemctl enable thinclient-buildvm-fetch.timer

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
else
  # P205: the radio switch step is only for images with Bluetooth on.
  rm -f "$root/etc/udev/rules.d/71-thinclient-bluetooth-on.rules" "$root/etc/systemd/system/thinclient-bluetooth-on@.service" \
        "$root/usr/local/sbin/thinclient-bluetooth-on"
fi
if [ "$TC_BLUETOOTH" = yes ]; then
  # P281: in a desk VM, the PC's Bluetooth while the host lends it to the desk (its condition: a desk VM only)
  in_root systemctl enable thinclient-desk-bt.service
fi
if [ "$TC_WIFI" = yes ]; then
  in_root systemctl enable iwd.service thinclient-wifi-restore.service thinclient-wifi.service
fi
in_root systemctl enable thinclient-stick-good.timer thinclient-stick-update.timer thinclient-support-report.timer
# P218: the stick's install drive follows the good slot (a timer); the install mode is a target the boot menu names.
in_root systemctl enable thinclient-stick-install.timer
# P222: the boot files follow the good slot too (a timer, after the install drive), on sticks and desktops.
in_root systemctl enable thinclient-stick-boot.timer
# P194: the node and the support screen, in every image (each starts only when a login server is set).
in_root systemctl enable thinclient-vault.service thinclient-tailscaled.service thinclient-tailnet.service thinclient-vnc.service
# P287: the admins' SSH, only through thinclient-ssh (private-network address, key only); Debian's own SSH service
# never starts, and the host keys the package made at build time are removed: every PC makes its own.
in_root systemctl disable ssh.service ssh.socket 2>/dev/null || true
in_root systemctl mask ssh.service ssh.socket
rm -f "$root"/etc/ssh/ssh_host_*
in_root systemctl enable thinclient-ssh.service
# P194: the signed settings file (at start and every few minutes).
in_root systemctl enable thinclient-settings.service thinclient-settings-watch.service
# P235: the Universal Client's enrolment (does nothing on an image built for one company) and its page.
in_root systemctl enable thinclient-enrol.service thinclient-enrol-page.service
if [ -n "$TC_SETTINGS_KEYRING_B64" ]; then
  mkdir -p "$root/etc/thinclient"
  printf %s "$TC_SETTINGS_KEYRING_B64" | base64 -d > "$root/etc/thinclient/settings-keyring.gpg"
  chmod 644 "$root/etc/thinclient/settings-keyring.gpg"
fi
if [ -n "$TC_UPDATE_KEYRING_B64" ]; then
  mkdir -p "$root/etc/thinclient"
  printf %s "$TC_UPDATE_KEYRING_B64" | base64 -d > "$root/etc/thinclient/update-keyring.gpg"
  chmod 644 "$root/etc/thinclient/update-keyring.gpg"
fi
in_root systemctl set-default graphical.target
# No login prompt anywhere: no consoles, no serial login, no debug shell, no Ctrl+Alt+Del reboot.
in_root systemctl mask getty@.service serial-getty@.service autovt@.service console-getty.service \
  container-getty@.service debug-shell.service ctrl-alt-del.target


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
# Its file times are the kernel package's own time, not the build's or the commit's (P240): mkinitramfs sets every
# newer file time to SOURCE_DATE_EPOCH and sorts, so two builds with the same packages and files make the same
# initrd.img, and a delta update copies it from the running slot instead of fetching 40 MB again.
initrd_epoch=$(stat -c %Y "$root"/boot/vmlinuz-* | sort -n | tail -1)
in_root env SOURCE_DATE_EPOCH="$initrd_epoch" update-initramfs -u -k all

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
