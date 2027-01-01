#!/bin/bash
# Stage 2 of the thin-client image (P166; split by P303): turns a copy of the cached Debian base (stage 1,
# customize-base.sh) into the kiosk. Called by build.sh at every build, with /proc, /sys and /dev mounted in the copy.
# $1 is the system's root folder (the copy), $2 build.sh's work folder (with render/ and build.env).
# Stage 2 may not run apt, dpkg or mmdebstrap and may not change what is installed: build.sh stops the build when
# /var/lib/dpkg/status or the kernel modules differ from the base's afterwards ("move that step to the base").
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
chmod 755 "$root/usr/local/sbin/thinclient-tpm"   # P366: the TPM's reading (step 1)
chmod 755 "$root/usr/local/sbin/thinclient-ssh" "$root/usr/local/sbin/tc-diag"   # P287: the admins' SSH, the bundle
# P296: the log kept across restarts; the start menu (Space) and the switch that opens it in the same start
chmod 755 "$root/usr/local/sbin/thinclient-journal" "$root/usr/local/sbin/thinclient-menu" "$root/usr/local/sbin/thinclient-start-key" \
  "$root/usr/lib/systemd/system-generators/thinclient-menu-generator"
chmod 644 "$root/etc/ssh/sshd_config.d/thinclient.conf"
# P266: "Remove Windows from this PC"; P265: the uninstaller an office desktop uses from its own start menu.
chmod 755 "$root/usr/local/sbin/thinclient-remove-system" "$root/usr/local/share/thinclient/linux/uninstall-thinclient.sh"
# P221: the image check at every start (the start-up image's hook, the check script; the live-boot step is read, not run).
chmod 755 "$root/etc/initramfs-tools/hooks/thinclient-verify" "$root/usr/local/lib/thinclient/tc-verify-slot"
# The stick's start screen from the first second (owner, 22 December 2026, Table 5): the start-up image's own steps
# (initramfs-tools runs only those that may be run).
chmod 755 "$root/etc/initramfs-tools/scripts/init-top/thinclient-start-key" \
  "$root/etc/initramfs-tools/scripts/init-bottom/thinclient-start-key" \
  "$root/etc/initramfs-tools/scripts/panic/thinclient-start-key"
if [ -e "$root/etc/chromium/policies/managed/thinclient.json" ]; then
  chmod 644 "$root/etc/chromium/policies/managed/thinclient.json"
fi
# P194: the support-screen consent prompt is our own browser extension; Chromium reaches its helper through native
# messaging only (a web page cannot), and the helper talks to the VNC gate over a socket only the kiosk user opens.
mkdir -p "$root/etc/chromium/native-messaging-hosts"
cp "$root/usr/share/thinclient/in.unformat.thinclient_consent.json" "$root/etc/chromium/native-messaging-hosts/"
# P310: the Web app's browser sees its own folder of helpers in their place (its sandbox's unit), with one helper:
# a site's passkey prompt borrows the PC's shared Bluetooth on a PC with several desks.
mkdir -p "$root/etc/thinclient-web/native-messaging-hosts"
cp "$root/usr/share/thinclient/in.unformat.thinclient_webbt.json" "$root/etc/thinclient-web/native-messaging-hosts/"
chmod 644 "$root/etc/thinclient-web/native-messaging-hosts/in.unformat.thinclient_webbt.json"
chmod 755 "$root/usr/local/sbin/thinclient-web-bt-host"

# live-boot's network step writes the start-up network settings into these two folders (9990-netbase.sh,
# 9990-main.sh: resolv.conf is a link to systemd-resolved, so it assumes resolvconf). Neither file is used here
# (systemd-networkd and resolved take over), but without the folders it prints errors at every start.
mkdir -p "$root/etc/network" "$root/etc/resolvconf/resolv.conf.d"

echo "== the kiosk user (no password, no shell) and a locked root"
# audio (owner, 22 December 2026: "make sure cam, mic, speaker work"): the Desk plays and records through ALSA itself
# (no sound server), so the kiosk user opens /dev/snd; video already opens the camera (/dev/video*).
groups=video,render,input,audio
if [ "$TC_BLUETOOTH" = yes ]; then groups="$groups,bluetooth"; fi
in_root useradd --create-home --user-group --shell /usr/sbin/nologin --groups "$groups" kiosk
# root: no password ever (locked) and no console login (no getty); its shell is bash only for the admins' SSH by key
# (P287: with nologin, sshd accepted the admin's key and then answered "This account is currently not available").
in_root usermod --lock --shell /bin/bash root
mkdir -p "$root/home/kiosk/Downloads"; in_root chown kiosk:kiosk /home/kiosk/Downloads; chmod 700 "$root/home/kiosk/Downloads"

echo "== the Web app (P219): its own user, no home, no shell; its services (off while the settings list no sites)"
chmod 755 "$root/usr/local/sbin/thinclient-web-ctl" "$root/usr/local/sbin/thinclient-web-helper" "$root/usr/local/sbin/thinclient-web-mark" \
  "$root/usr/local/bin/thinclient-web-browser"
chmod 755 "$root/usr/local/sbin/thinclient-web-over"   # 28 December 2026: the layer under a Desk popup over the Web window
chmod 755 "$root/usr/local/sbin/thinclient-desk-box"   # 1 January 2027: the box for a Desk that does not answer (tcfrozen.py)
chmod 644 "$root/usr/share/thinclient/sway/config"
chmod 755 "$root/usr/local/lib/thinclient/tctouchpad"   # P247: sway and thinclient-settings set the touchpad with it
in_root useradd --system --user-group --no-create-home --home-dir /home/tcweb --shell /usr/sbin/nologin \
  --groups video,render tcweb
chmod 644 "$root/etc/thinclient-web/hosts"
in_root systemctl enable thinclient-web-ctl.service thinclient-web-helper.service

echo "== LocalSend (P308): files to and from LocalSend apps while a person is signed in (its port closed otherwise)"
chmod 755 "$root/usr/local/sbin/thinclient-localsend"
in_root systemctl enable thinclient-localsend.service

echo "== Work and Personal (P236): the personal profile's user (no home on disk, no shell), its services"
chmod 755 "$root/usr/local/sbin/thinclient-profile-ctl" "$root/usr/local/sbin/thinclient-personal-dns" \
  "$root/usr/local/bin/thinclient-personal-browser" "$root/usr/local/lib/thinclient/tcpersonal-end"
in_root useradd --system --user-group --no-create-home --home-dir /home/tcpersonal --shell /usr/sbin/nologin \
  --groups video,render tcpersonal
mkdir -p "$root/etc/thinclient-personal/policy.d"
if [ ! -s "$root/usr/share/thinclient/personal/blocklist/adult.txt" ]; then
  echo "customize.sh: the personal profile's block list is missing (blocklist.py build)" >&2; exit 1
fi
in_root systemctl enable thinclient-profile-ctl.service

echo "== the session lock: Lock in the menu, the lock after the idle time, unlocked by the person's passkey"
chmod 755 "$root/usr/local/sbin/thinclient-lock" "$root/usr/local/lib/thinclient/tclock-wait"
in_root systemctl enable thinclient-lock.service

echo "== the monitor off and the power-off when idle (P251)"
chmod 755 "$root/usr/local/sbin/thinclient-power" "$root/usr/local/lib/thinclient/tcpower-bar"
in_root systemctl enable thinclient-power.service

echo "== the host for desk VMs (P281): the host screen's user and each desk's QEMU user"
chmod 755 "$root/usr/local/sbin/thinclient-host" "$root/usr/local/sbin/thinclient-desk"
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
# Only the check runs at start; the socket is enabled for one start by the check when every condition holds, the VM
# itself only by a connection.
in_root systemctl enable thinclient-buildvm-check.service
# The VM's own system: fetched once when the PC qualifies (the check starts it), and looked for again once a day.
in_root systemctl enable thinclient-buildvm-fetch.timer

echo "== time zone"
ln -sf "/usr/share/zoneinfo/$TC_TIMEZONE" "$root/etc/localtime"
echo "$TC_TIMEZONE" > "$root/etc/timezone"
# The hardware clock where Windows is present, and the time from our server when the internet time does not answer
# (owner, 21 December 2026: "detect and correct time to local in next update"; approach agreed 22 December 2026). No
# /etc/adjtime in the image: thinclient-clock writes it at every start (LOCAL with Windows, UTC without).
rm -f "$root/etc/adjtime"
chmod 755 "$root/usr/local/sbin/thinclient-clock"
in_root systemctl enable thinclient-clock-rtc.service thinclient-clock-net.service
printf '127.0.0.1\tlocalhost\n127.0.1.1\tthinclient\n::1\tlocalhost ip6-localhost ip6-loopback\n' > "$root/etc/hosts"

echo "== services"
# P296: the log kept across restarts on TC_DATA (thinclient-journal), at a normal start and in the menu's tool modes
in_root systemctl enable thinclient-journal.service
# P309: USB ports for keyboards, mice, printers, sound, network and Bluetooth only (sticks blocked), early in every
# start (the menu's tool modes too) and again just before the session; the udev rule decides each new device.
# Its program must be executable: without this line it came out 0644 (cp -a keeps the rendered mode), so the
# service, the udev rule and "Make a new stick" (its USB window) all failed with "Permission denied" (virtual-PC
# round of 20 December 2026: early-stick-uefi restarted the PC instead of showing "Make a new stick").
chmod 755 "$root/usr/local/sbin/thinclient-usb"
in_root systemctl enable thinclient-usb.service thinclient-usb-session.service
# P309: the smart-card service for signature tokens, started when a program asks (its socket)
in_root systemctl enable pcscd.socket
in_root systemctl enable thinclient-stick-staged.service   # P296: a version written from a stick
in_root systemctl enable thinclient-start-key.service   # P313: a stick's "Press Space for the start menu"
# The sound level (owner, 22 December 2026): the stored level and the microphone on at every start, and the Desk bar's
# speaker (thinclient-consent-host "volume" asks it over its socket)
chmod 755 "$root/usr/local/sbin/thinclient-sound"
in_root systemctl enable thinclient-sound.service
# Fault reports (P198; owner, 28 December 2026): what goes wrong goes to the ERP by itself, codes only (thinclient-faults)
chmod 755 "$root/usr/local/sbin/thinclient-faults"
in_root systemctl enable thinclient-faults.service
# One sound card for every program at once (28 December 2026): ALSA's "default" shared (60-thinclient-shared.conf);
# /etc/asound.conf is thinclient-sound's file in /run (the microphone it chose), missing until the service ran
chmod 644 "$root/etc/alsa/conf.d/60-thinclient-shared.conf"
ln -sfn /run/thinclient-sound/asound.conf "$root/etc/asound.conf"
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
        "$root/usr/local/sbin/thinclient-bluetooth-on" "$root/etc/systemd/system/thinclient-bluetooth-pairable.service"
fi
if [ "$TC_BLUETOOTH" = yes ]; then
  # P281: in a desk VM, the PC's Bluetooth while the host lends it to the desk (its condition: a desk VM only)
  in_root systemctl enable thinclient-desk-bt.service
fi
if [ "$TC_BLUETOOTH" = yes ]; then
  # The pairing window closes by itself (owner, 1 January 2027: "a"): BlueZ turns Pairable off again about 1 second
  # after it was turned on. BlueZ 5.82 has no "Pairable" setting, only AlwaysPairable and PairableTimeout. One line
  # under [General] of the package's own file; the rest of the file stays as Debian ships it. And pairing off once
  # after every start of BlueZ (thinclient-bluetooth-pairable.service). Phone sign-in does not pair.
  conf="$root/etc/bluetooth/main.conf"
  grep -q '^\[General\]' "$conf" || { echo "BlueZ's main.conf has no [General] section" >&2; exit 1; }
  sed -i -e '/^[[:space:]]*PairableTimeout[[:space:]]*=/d' -e '/^\[General\]/a PairableTimeout = 1' "$conf"
  [ "$(grep -c -E '^[[:space:]]*PairableTimeout[[:space:]]*=' "$conf")" = 1 ] && grep -qx 'PairableTimeout = 1' "$conf" \
    || { echo "BlueZ's main.conf: PairableTimeout = 1 not set exactly once" >&2; exit 1; }
  in_root systemctl enable thinclient-bluetooth-pairable.service
fi
if [ "$TC_WIFI" = yes ]; then
  in_root systemctl enable iwd.service thinclient-wifi-restore.service thinclient-wifi.service
fi
in_root systemctl enable thinclient-stick-good.timer thinclient-stick-update.timer thinclient-support-report.timer \
    thinclient-tpm-reprove.timer
# P374: a published update is downloaded at once when the server's signed nudge says so (thinclient-localsend)
in_root systemctl enable thinclient-update-nudge.path
# P218: the stick's install drive follows the good slot (a timer); the install mode is a target the boot menu names.
in_root systemctl enable thinclient-stick-install.timer
# P222: the boot files follow the good slot too (a timer, after the install drive), on sticks and desktops.
in_root systemctl enable thinclient-stick-boot.timer
# P194: the node and the support screen, in every image (each starts only when a login server is set).
in_root systemctl enable thinclient-vault.service thinclient-tailscaled.service thinclient-tailnet.service thinclient-vnc.service
# P287: the admins' SSH, only through thinclient-ssh (private-network address, key only); Debian's own SSH service
# never starts; the host keys the package made at build time are removed in the base (customize-base.sh): every PC
# makes its own.
in_root systemctl disable ssh.service ssh.socket 2>/dev/null || true
in_root systemctl mask ssh.service ssh.socket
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

echo "== start-up image (live-boot)"
# Its file times are the kernel package's own time, not the build's or the commit's (P240): mkinitramfs sets every
# newer file time to SOURCE_DATE_EPOCH and sorts, so two builds with the same packages and files make the same
# initrd.img, and a delta update copies it from the running slot instead of fetching 40 MB again.
initrd_epoch=$(stat -c %Y "$root"/boot/vmlinuz-* | sort -n | tail -1)
in_root env SOURCE_DATE_EPOCH="$initrd_epoch" update-initramfs -u -k all

echo "== package list"
in_root dpkg-query -W -f '${Package}\t${Version}\n' | sort > "$work/packages.txt"

echo "== clean-up"
# (Chromium's languages, apt's lists and caches: trimmed in the base, customize-base.sh.)
rm -rf "$root"/var/cache/debconf/*-old "$root"/tmp/* "$root"/var/tmp/*
find "$root/var/log" -type f -delete
# P296: /var/log/journal exists only once thinclient-journal mounted the journal file from TC_DATA there (Storage=auto);
# a folder left in the image would make journald write the log into memory under another cap
rm -rf "$root/var/log/journal"
: > "$root/etc/machine-id"
rm -f "$root/var/lib/dbus/machine-id"
