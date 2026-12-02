#!/bin/sh
# P167: install the office phone system (FusionPBX on FreeSWITCH) on a fresh Debian 13 VM, from the pins in
# pbx-lock.json. Run as root on the VM from a checkout of this repository:
#
#     sh integrations/pbx/install.sh
#
# What it does, in order (README, "Install"):
#   1. clones FusionPBX's official installer at the pinned commit and sets its options from the lock file;
#   2. changes the installer's clone lines so FusionPBX, FreeSWITCH and FreeSWITCH's libraries (libks,
#      sofia-sip, spandsp) are each checked out at their pinned commit;
#   3. makes the local administrator's password (root-only file) and runs the installer, its output in a
#      root-only log with the password lines removed;
#   4. checks that every source tree is at its pinned commit, removes SNMP (the installer opens it with the
#      community "public"), and replaces the installer's open firewall with pbx-firewall.sh.
# It prints no password. It stops at the first error.
set -eu
# The installer creates folders and settings that FreeSWITCH (www-data) and PostgreSQL must read, so it runs with
# the usual umask 022. Only our secret files and the log are made root-only, each with its own umask 077 below.
# (A first trial ran the whole installer under 077: /etc/fusionpbx became root-only and FreeSWITCH started no
# SIP profile.)
umask 022

HERE=$(cd "$(dirname "$0")" && pwd)
LOCK="$HERE/pbx-lock.json"
SECRETS=/root/pbx-secrets
LOG=/root/pbx-install.log
SRC=/usr/src

[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
. /etc/os-release
[ "$VERSION_CODENAME" = trixie ] || { echo "this install is pinned to Debian 13 (trixie), found $VERSION_CODENAME" >&2; exit 1; }
[ ! -e /var/www/fusionpbx ] || { echo "FusionPBX is already installed; this script is for a fresh VM" >&2; exit 1; }

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q git jq ca-certificates lsb-release

pin() { jq -er "$1" "$LOCK"; }

# A clone at an exact commit. A moving branch on the publisher's side never changes what we build.
clone_at() { # repo commit target
    rm -rf "$3"
    git clone -q "$1" "$3"
    git -C "$3" -c advice.detachedHead=false checkout -q "$2"
    [ "$(git -C "$3" rev-parse HEAD)" = "$2" ] || { echo "$3 is not at $2" >&2; exit 1; }
}

# 1. The installer, at its pinned commit, with our options.
clone_at "$(pin .installer.repo)" "$(pin .installer.commit)" "$SRC/fusionpbx-install.sh"
INST="$SRC/fusionpbx-install.sh/$(pin .installer.path)"
CONFIG="$INST/resources/config.sh"
for key in $(jq -r '.settings | keys[]' "$LOCK"); do
    value=$(jq -r --arg k "$key" '.settings[$k]' "$LOCK")
    grep -q "^$key=" "$CONFIG" || { echo "installer option $key not found in config.sh" >&2; exit 1; }
    sed -i "s|^$key=[^ ]*|$key=$value|" "$CONFIG"
done

# 2. Every clone the installer makes is followed by a checkout of our pinned commit. (Placing the folders
#    first would not work: the installer builds a library only when it clones it.) Each clone line must be
#    exactly as reviewed at the pinned installer commit, or we stop.
FSW="$INST/resources/switch/source-release.sh"
for lib in libks:libks:signalwire/libks sofia_sip:sofia-sip:freeswitch/sofia-sip spandsp:spandsp:freeswitch/spandsp; do
    key=${lib%%:*}; rest=${lib#*:}; dir=${rest%%:*}; repo=${rest#*:}
    line="git clone https://github.com/$repo.git $dir"
    grep -q "^[[:space:]]*$line\$" "$FSW" ||
        { echo "source-release.sh: the $dir clone line changed upstream; review before installing" >&2; exit 1; }
    sed -i "s|^\([[:space:]]*\)$line\$|\1$line \&\& git -C $dir -c advice.detachedHead=false checkout -q $(pin ".$key.commit")|" "$FSW"
done

#    FusionPBX: the installer clones the 5.6 branch; check out the pinned commit right after the clone.
FPBX="$INST/resources/fusionpbx.sh"
grep -q '^git clone \$branch https://github.com/fusionpbx/fusionpbx.git /var/www/fusionpbx$' "$FPBX" ||
    { echo "fusionpbx.sh: the clone line changed upstream; review before installing" >&2; exit 1; }
sed -i "s|^git clone \$branch https://github.com/fusionpbx/fusionpbx.git /var/www/fusionpbx\$|&\ngit -C /var/www/fusionpbx -c advice.detachedHead=false checkout -q $(pin .fusionpbx.commit)|" "$FPBX"

#    FreeSWITCH: the installer checks out the v1.11 branch; check out the pinned commit instead.
grep -q 'git checkout v\$switch_version' "$FSW" ||
    { echo "source-release.sh: the checkout line changed upstream; review before installing" >&2; exit 1; }
sed -i "s|git checkout v\$switch_version|git -c advice.detachedHead=false checkout $(pin .freeswitch.commit)|" "$FSW"

# 3. The local administrator (the backup door when single sign-on is down): a password made here, kept in a
#    root-only file, never printed. Letters and digits only, as the installer's SQL and PHP quoting needs.
(umask 077; mkdir -p "$SECRETS"; [ -s "$SECRETS/admin-password" ] ||
    tr -dc 'A-Za-z0-9' </dev/urandom | head -c 32 >"$SECRETS/admin-password")
chmod 700 "$SECRETS"; chmod 600 "$SECRETS/admin-password"
chmod 600 "$CONFIG"
sed -i "s|^system_password=[^ ]*|system_password=$(cat "$SECRETS/admin-password")|" "$CONFIG"

(umask 077; : >"$LOG"); chmod 600 "$LOG"
status=0
(cd "$INST" && sh ./install.sh) >>"$LOG" 2>&1 || status=$?
# The installer prints the administrator's password at its end; keep it out of the log, and out of config.sh.
sed -i -E 's/(password:).*/\1 <removed>/I' "$LOG"
sed -i "s|^system_password=[^ ]*|system_password=random|" "$CONFIG"
[ "$status" = 0 ] || { echo "the installer failed ($status); see $LOG" >&2; exit "$status"; }

# 4. What was built is what we pinned.
check() { # folder commit
    [ "$(git -C "$1" rev-parse HEAD)" = "$2" ] || { echo "$1 is not at the pinned commit" >&2; exit 1; }
}
check /var/www/fusionpbx "$(pin .fusionpbx.commit)"
check "$SRC/freeswitch-$(pin .settings.switch_version)" "$(pin .freeswitch.commit)"
check "$SRC/libks" "$(pin .libks.commit)"
check "$SRC/sofia-sip" "$(pin .sofia_sip.commit)"
check "$SRC/spandsp" "$(pin .spandsp.commit)"
freeswitch -version | head -1

# 5. Close what the installer leaves open, and check FreeSWITCH runs both SIP profiles.
sh "$HERE/harden.sh"

echo "installed: FusionPBX $(pin .fusionpbx.commit | cut -c1-12), FreeSWITCH $(pin .freeswitch.version)"
echo "administrator password: $SECRETS/admin-password (root only); install log: $LOG"
