#!/bin/bash
# Stage 1 of the thin-client image (P303): the package-only work, run by build.sh through mmdebstrap's customize hook
# while it makes the reusable Debian base. $1 is the new system's root folder, $2 a folder holding base.env.
#
# The base is cached and reused by every build with the same key (tcbase.py key: suite, sources, packages, the
# mmdebstrap options, the builder image, this script's content, the values below, the Tailscale pin). So this script:
#   - reads only base.env (TC_SUITE, TC_DROP_MODULE_DIRS, TC_DROP_WIFI_FIRMWARE, TC_LANGUAGE, TC_TAILSCALE_URL,
#     TC_TAILSCALE_SHA256), never build.env or our files (build.sh hides render/ while it runs);
#   - does only what gives the same result for the same packages. Our files, users, services, keyrings and the
#     start-up image are stage 2 (customize.sh), which may not change packages (build.sh checks it).
# Moved here unchanged from customize.sh, in the same order relative to each other.
set -euo pipefail
root=$1 basework=$2
# shellcheck disable=SC1091
. "$basework/base.env"
in_root() { chroot "$root" "$@"; }

echo "== base: package checks"
# sway (owner, 11 December 2026) runs without Xwayland: an X11 program would bypass the Web browser's security context.
if in_root dpkg-query -W -f='${Status}' xwayland 2>/dev/null | grep -q 'install ok installed'; then
  echo "customize-base.sh: xwayland must not be in the image (sway runs with xwayland disable)" >&2; exit 1
fi
in_root test -x /usr/bin/qemu-system-x86_64 || { echo "customize-base.sh: QEMU is missing (P281, P279)" >&2; exit 1; }
in_root test -e /usr/lib/x86_64-linux-gnu/qemu/ui-gtk.so || { echo "customize-base.sh: QEMU's screen (qemu-system-gui) is missing (P281)" >&2; exit 1; }

echo "== base: our own builds of Debian packages (thinclient.py OWN_DEBS; tpm2-tss 4.1.7 since 24 December 2026)"
# Each .deb is checked against its pinned SHA-256 and replaces the installed package of the same name (Debian's
# version, installed by mmdebstrap with its dependants); a pinned package the image does not have is not added.
mkdir -p "$root/tmp/own-debs"
while read -r sha path; do
  [ -n "$path" ] || continue
  deb="$basework/debs/${path##*/}"
  echo "$sha  $deb" | sha256sum -c --quiet || { echo "customize-base.sh: ${path##*/} is not its pinned SHA-256" >&2; exit 1; }
  if in_root dpkg-query -W -f='${Status}' "$(dpkg-deb -f "$deb" Package)" 2>/dev/null | grep -q 'install ok installed'; then
    cp "$deb" "$root/tmp/own-debs/"
  fi
done <<< "$TC_OWN_DEBS"
if ls "$root"/tmp/own-debs/*.deb >/dev/null 2>&1; then
  in_root sh -c 'dpkg -i /tmp/own-debs/*.deb'
fi
rm -rf "$root/tmp/own-debs" "$basework/debs"
# Every installed package of each source must now be our version: a package of the source we did not build (a new
# dependency) or a missing replacement stops the build.
for want in $TC_OWN_DEBS_VERSIONS; do
  src=${want%%=*} version=${want#*=}
  found=$(in_root dpkg-query -W -f='${db:Status-Abbrev} ${source:Package} ${Package} ${Version}\n' | awk -v s="$src" '$1 ~ /^.i/ && $2 == s')
  [ -n "$found" ] || { echo "customize-base.sh: no package of $src in the image; take its pin out of OWN_DEBS" >&2; exit 1; }
  if wrong=$(echo "$found" | awk -v v="$version" '$4 != v' | grep .); then
    echo "customize-base.sh: $src must be $version (our build), found:" >&2; echo "$wrong" >&2; exit 1
  fi
  echo "$src: $(echo "$found" | wc -l) packages at our $version"
done

echo "== base: the private-network client (P194; the publisher's static build, pinned and checked)"
python3 - "$TC_TAILSCALE_URL" "$TC_TAILSCALE_SHA256" "$basework/tailscale.tgz" <<'FETCH'
import hashlib, sys, urllib.request
url, want, dest = sys.argv[1:]
with urllib.request.urlopen(url, timeout=120) as response, open(dest, 'wb') as out:
    out.write(response.read())
got = hashlib.sha256(open(dest, 'rb').read()).hexdigest()
if got != want:
    sys.exit(f'tailscale download: SHA-256 {got} is not the pinned {want}')
print('tailscale download checked against the pinned SHA-256')
FETCH
mkdir -p "$basework/tailscale"
tar -xzf "$basework/tailscale.tgz" -C "$basework/tailscale" --strip-components=1
install -m 755 "$basework/tailscale/tailscale" "$root/usr/bin/tailscale"
install -m 755 "$basework/tailscale/tailscaled" "$root/usr/sbin/tailscaled"
mkdir -p "$root/usr/share/doc/tailscale"
printf 'Tailscale %s, BSD-3-Clause, https://github.com/tailscale/tailscale (static build from the publisher)\n' \
  "$(basename "$TC_TAILSCALE_URL")" > "$root/usr/share/doc/tailscale/copyright"
rm -rf "$basework/tailscale" "$basework/tailscale.tgz"

echo "== base: QEMU's optional parts (P281)"
# QEMU's optional parts the desks and the build VM never load, taken out so their flaws cannot apply (owner, 18 December
# 2026, the correction of an accepted exception): the other audio outputs (PipeWire, PulseAudio, JACK, SDL, OSS, D-Bus; the desks use ALSA),
# USB redirection over the network and the smart-card reader (the desks take whole USB devices, hw-usb-host), the other
# screens (SDL, curses, D-Bus, EGL headless; the desks use GTK), the braille display, s390x and UEFI variables (direct
# kernel boot), the network bridge helper (setuid; the desks use QEMU's user network) and the external GPU process.
# Kept: ALSA, GTK and OpenGL, the virtio graphics (virgl when the PC has a render node), USB host passthrough.
QEMU_MODULES=/usr/lib/x86_64-linux-gnu/qemu
for m in audio-pipewire audio-pa audio-jack audio-sdl audio-oss audio-dbus hw-usb-redirect hw-usb-smartcard \
         ui-sdl ui-curses ui-dbus ui-egl-headless chardev-baum hw-s390x-virtio-gpu-ccw hw-uefi-vars; do
  rm -f "$root$QEMU_MODULES/$m.so"
done
rm -f "$root/usr/lib/qemu/qemu-bridge-helper" "$root/usr/lib/qemu/vhost-user-gpu"
for m in audio-alsa ui-gtk ui-opengl hw-usb-host hw-display-virtio-vga hw-display-virtio-vga-gl hw-display-virtio-gpu \
         hw-display-virtio-gpu-gl hw-display-virtio-gpu-pci hw-display-virtio-gpu-pci-gl; do
  in_root test -e "$QEMU_MODULES/$m.so" || { echo "customize-base.sh: QEMU's $m is missing (P281)" >&2; exit 1; }
done

# P287: Debian's SSH host keys made at package install are removed: every PC makes its own (customize.sh masks
# Debian's SSH service and enables thinclient-ssh).
rm -f "$root"/etc/ssh/ssh_host_*

# The ssl-cert placeholder key ("snakeoil", owner, 20 December 2026: "go, all six as recommended"): made once at
# package install, so every PC of a build, and every build from this cached base, would share one private key.
# Nothing we run uses it (CUPS keeps its own credentials, the desks' VNC and SSH have their own keys). The package
# stays (others depend on it); its two files go, and release_scan.py refuses an image that still has them.
rm -f "$root/etc/ssl/private/ssl-cert-snakeoil.key" "$root/etc/ssl/certs/ssl-cert-snakeoil.pem"
find "$root/etc/ssl/certs" -xtype l -delete 2>/dev/null || true
if [ -e "$root/etc/ssl/private/ssl-cert-snakeoil.key" ]; then
  echo "customize-base.sh: the ssl-cert placeholder key is still in the image" >&2; exit 1
fi

echo "== base: kernel modules the thin client never uses"
for kernel_dir in "$root"/usr/lib/modules/*; do
  # A dropped folder must not hold anything a needed driver depends on. depmod run after the drop would quietly
  # leave such a dependency out, and the driver would fail only on real hardware (the first office PC lost its
  # screen that way: cec.ko). So check the full dependency chains in Debian's own modules.dep before dropping.
  # shellcheck disable=SC2086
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
  echo "== base: Wi-Fi firmware (no Wi-Fi drivers in the image; Bluetooth and network-card firmware stay)"
  fw="$root/usr/lib/firmware"
  find "$fw" \( -name 'iwlwifi-*' -o -path '*/intel/iwlwifi/*' -o -path '*/ath9k_htc/*' -o -path '*/ath10k/*' \
    -o -path '*/ath11k/*' -o -path '*/ath12k/*' -o -path '*/ath6k/*' -o -path '*/rtlwifi/*' -o -path '*/rtw88/*' \
    -o -path '*/rtw89/*' -o -path '*/mediatek/WIFI_*' -o -path '*/mediatek/mt7996/*' -o -name 'mt7601u.bin*' \
    -o -path '*/brcm/brcmfmac*' -o -name 'htc_*.fw*' -o -name 'ar9271.fw*' -o -name 'ar7010*.fw*' \
    -o -name 'ar5523.bin*' \) \( -type f -o -type l \) -delete
  find "$fw" -xtype l -delete
  find "$fw" -type d -empty -delete
fi

echo "== base: trim"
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
