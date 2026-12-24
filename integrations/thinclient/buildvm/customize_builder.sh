#!/bin/bash
# mmdebstrap's customize hook for the build VM's image (P279): $1 is the new system's root folder; BUILDER_LOCK is
# builder-lock.json. Adds our files, the pinned JDKs, Gradle and the private-network client (each checked by size and
# SHA-256), the build user (no password, no sudo) and the services. Written with AI assistance (Claude Code).
set -euo pipefail
root=${1:?the root folder of the new system}
[ -d "$root/etc" ] || { echo "customize_builder.sh: $root is not a system's root folder" >&2; exit 1; }
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
lock=${BUILDER_LOCK:-$here/builder-lock.json}
in_root() { chroot "$root" "$@"; }
die() { echo "customize_builder.sh: $*" >&2; exit 1; }
dl=$(mktemp -d /var/tmp/builder-dl.XXXXXX)
trap 'rm -rf "${dl:?}"' EXIT
dest_of() {
  python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["downloads"][sys.argv[2]]["dest"])' "$lock" "$1"
}

echo "== our files"
# Never the source tree's modes or owners (a checkout or tarball can make folders group-writable, and cp -a would put
# that on /etc and /etc/ssh: sshd then refuses every key, as the first virtual-PC round found on 18 December 2026).
# New folders 755, files 644, owned by root; the scripts get 755 below.
(umask 022 && cp -rT --no-preserve=mode,ownership "$here/rootfs" "$root")
chown -R root:root "$root/etc/ssh" "$root/etc/systemd/system" "$root/usr/local"
chmod 755 "$root/etc" "$root/etc/ssh" "$root/etc/ssh/sshd_config.d"
chmod 755 "$root/usr/local/sbin/builder-data" "$root/usr/local/sbin/builder-keys" "$root/usr/local/sbin/builder-join" \
  "$root/usr/local/bin/builder-android-sdk"
chmod 644 "$root/etc/ssh/sshd_config.d/builder.conf" "$root/etc/fstab" "$root/etc/environment"
mkdir -p "$root/usr/share/builder"
install -m 644 "$lock" "$root/usr/share/builder/builder-lock.json"

echo "== the virtual machine's firmware interface (the thin client passes keys and the name through it)"
kver=$(ls "$root/lib/modules" | sort -V | tail -1)
if ! find "$root/lib/modules/$kver" -name 'qemu_fw_cfg.ko*' | grep -q . && \
   ! grep -q 'qemu_fw_cfg' "$root/lib/modules/$kver/modules.builtin"; then
  die "the kernel $kver has no qemu_fw_cfg: use linux-image-amd64 in builder-lock.json"
fi

echo "== the JDKs, Gradle and the private-network client (pinned, checked)"
for key in jdk17 jdk21; do
  python3 "$here/fetch_pinned.py" "$lock" "$key" "$dl/$key.tgz"
  dest=$(dest_of "$key")
  mkdir -p "$root$dest"
  tar -xzf "$dl/$key.tgz" -C "$root$dest" --strip-components=1 --no-same-owner
done
for tool in java javac jar jarsigner keytool jlink jshell; do
  ln -sf "/opt/jdk-17/bin/$tool" "$root/usr/local/bin/$tool"
done
python3 "$here/fetch_pinned.py" "$lock" gradle "$dl/gradle.zip"
unzip -q "$dl/gradle.zip" -d "$dl/gradle"
[ ! -e "$root/opt/gradle" ] || die "/opt/gradle is there already"
mv "$dl"/gradle/gradle-* "$root/opt/gradle"
mv "$root/opt/gradle-props/gradle.properties" "$root/opt/gradle/gradle.properties"
rmdir "$root/opt/gradle-props"
ln -sf /opt/gradle/bin/gradle "$root/usr/local/bin/gradle"
python3 "$here/fetch_pinned.py" "$lock" tailscale "$dl/tailscale.tgz"
mkdir -p "$dl/ts" "$root/usr/local/lib/tailscale"
tar -xzf "$dl/tailscale.tgz" -C "$dl/ts" --strip-components=1
install -m 755 "$dl/ts/tailscale" "$dl/ts/tailscaled" "$root/usr/local/lib/tailscale/"
python3 - "$lock" > "$root/usr/share/builder/NOTICES" <<'PY'
import json, sys
lock = json.load(open(sys.argv[1]))
print('Software in the build VM besides Debian (whose packages carry their own copyright files):')
for key, item in lock['downloads'].items():
    print(f"- {item['name']}: {item['licence']}; from {item['url']} (SHA-256 {item['sha256']})")
print('The Android SDK is not in this image: builder-android-sdk fetches it from Google after the admin accepts '
      "Google's licences.")
PY

echo "== the build user (no password, no sudo; signs in only with the admins' keys) and a locked root"
in_root useradd --no-create-home --home-dir /home/build --shell /bin/bash --user-group --uid 1000 build
in_root passwd -l build >/dev/null
in_root passwd -l root >/dev/null
mkdir -p "$root/home/build"
echo 'build:100000:65536' > "$root/etc/subuid"
echo 'build:100000:65536' > "$root/etc/subgid"
if in_root dpkg-query -W sudo >/dev/null 2>&1; then die "sudo must not be in the build VM"; fi

echo "== no host keys or machine identity in the image (each VM makes its own)"
find "$root/etc/ssh" -maxdepth 1 -name 'ssh_host_*' -delete
: > "$root/etc/machine-id"
find "$root/var/lib/dbus" -maxdepth 1 -name machine-id -delete 2>/dev/null || true
echo builder > "$root/etc/hostname"

echo "== services"
in_root systemctl enable systemd-networkd systemd-resolved ssh builder-data builder-keys tailscaled builder-join \
  >/dev/null
in_root systemctl mask apt-daily.timer apt-daily-upgrade.timer >/dev/null 2>&1 || true

find "$root/var/lib/apt/lists" -mindepth 1 -delete
find "$root/var/cache/apt" -maxdepth 2 \( -name '*.bin' -o -name '*.deb' \) -delete
