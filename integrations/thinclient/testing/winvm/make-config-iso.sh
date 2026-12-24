#!/bin/bash
# The setup disc for the Windows test PC's unattended install ($WINVM_HOME/iso/winvm-config.iso): autounattend.xml with
# a throwaway password for the test PC's own administrator (made here, kept only in $WINVM_HOME/keys, mode 600), the
# first-logon script, the disk layout and the host's ssh public key (made here when missing). Run once, as the user
# that owns $WINVM_HOME, before install.sh. Written with AI assistance (Claude).
set -euo pipefail
W=${WINVM_HOME:?WINVM_HOME is not set (the Windows test PC folder)}
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
mkdir -p "$W/keys" "$W/iso" "$W/unattend/disc"; chmod 700 "$W/keys"
[ -f "$W/keys/winvm-host" ] || ssh-keygen -q -t ed25519 -N '' -C winvm-host -f "$W/keys/winvm-host"
if [ ! -s "$W/keys/admin-password" ]; then
  ( umask 077; python3 -c 'import secrets; print("Tc-" + secrets.token_urlsafe(18))' > "$W/keys/admin-password" )
fi
D=$W/unattend/disc
python3 - "$HERE/autounattend.xml.in" "$W/keys/admin-password" "$D/autounattend.xml" <<'PY'
import sys
tpl, pw_file, out = sys.argv[1:]
pw = open(pw_file).read().strip()
open(out, 'w').write(open(tpl).read().replace('@PASSWORD@', pw))
PY
chmod 600 "$D/autounattend.xml"
cp "$HERE/winvm-firstlogon.ps1" "$HERE/winvm-diskpart.txt" "$D/"
cp "$W/keys/winvm-host.pub" "$D/winvm-host.pub"
xorriso -as mkisofs -quiet -J -r -V WINVM_CONFIG -o "$W/iso/winvm-config.iso" "$D"
chmod 600 "$W/iso/winvm-config.iso"
echo "made $W/iso/winvm-config.iso (the password is in $W/keys/admin-password; it is never printed)"
