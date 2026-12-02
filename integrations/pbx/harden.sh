#!/bin/sh
# P167: close what FusionPBX's installer leaves open, and check the phone system runs. install.sh runs this at its
# end; run it alone (as root, from a checkout of this repository) to apply a newer version to an installed VM.
# It is safe to run again: every step sets a state rather than adding to one. It prints no password.
#   - SNMP removed (the installer starts it with the read community "public");
#   - a new control password for FreeSWITCH's event socket instead of the well-known default, and FusionPBX's
#     settings file (it holds the database password) readable by root and the web server only;
#   - our firewall (pbx-firewall.sh) instead of the installer's;
#   - FreeSWITCH restarted with both SIP profiles running, then FusionPBX's pages and services restarted.
set -eu
umask 022
HERE=$(cd "$(dirname "$0")" && pwd)
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
[ -d /var/www/fusionpbx ] || { echo "FusionPBX is not installed" >&2; exit 1; }

# SNMP is not used; the installer starts it with a read community of "public".
systemctl disable --now snmpd 2>/dev/null || true
apt-get purge -y -q snmpd >/dev/null

# FreeSWITCH's control port (event socket, loopback only) ships with the well-known password "ClueCon", and
# FusionPBX's settings file, which holds the database password, is readable by every local user. A new random
# control password goes to FreeSWITCH, FusionPBX's settings and fs_cli's settings (root only); it travels in
# the environment of root's own processes, never on a command line.
CONF=/etc/fusionpbx/config.conf
ESL_PASSWORD=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 32); export ESL_PASSWORD
perl -pi -e 's/(<param name="password" value=")[^"]*("\s*\/>)/$1$ENV{ESL_PASSWORD}$2/' \
    /etc/freeswitch/autoload_configs/event_socket.conf.xml
grep -q '^switch.event_socket.password' "$CONF" || printf '\nswitch.event_socket.password = x\n' >>"$CONF"
perl -pi -e 's/^switch\.event_socket\.password\s*=.*$/switch.event_socket.password = $ENV{ESL_PASSWORD}/' "$CONF"
(umask 077; perl -e 'print "[default]\npassword => $ENV{ESL_PASSWORD}\n"' >/etc/fs_cli.conf)
unset ESL_PASSWORD
chown root:www-data "$CONF"; chmod 640 "$CONF"
grep -q 'ClueCon' /etc/freeswitch/autoload_configs/event_socket.conf.xml && { echo "event socket password not changed" >&2; exit 1; }

# Our firewall instead of the installer's, which accepts SIP, RTP and the admin page from anywhere.
sh "$HERE/pbx-firewall.sh"

systemctl is-active --quiet fail2ban || { echo "fail2ban is not running" >&2; exit 1; }

# The installer asks for a reboot; a restart of FreeSWITCH is what it needs. It must then run both SIP profiles.
systemctl restart freeswitch
for i in $(seq 1 30); do
    running=$(fs_cli -x 'sofia status' 2>/dev/null | grep -c -E '^[[:space:]]*(internal|external)[[:space:]].*RUNNING' || true)
    [ "$running" -ge 2 ] && break
    sleep 2
done
[ "${running:-0}" -ge 2 ] || { echo "FreeSWITCH did not start its internal and external SIP profiles" >&2; exit 1; }
# FusionPBX's web pages and background services pick up the new control password.
systemctl restart php8.4-fpm
for unit in active_calls active_conferences email_queue event_guard fax_queue operator_panel system_status websockets xml_cdr; do
    systemctl try-restart "$unit.service" 2>/dev/null || true
done
echo "hardened: SNMP off, new event socket password, settings file 640, firewall on, SIP profiles running"
