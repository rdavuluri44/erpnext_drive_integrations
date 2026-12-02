#!/bin/sh
# P167: the phone system's firewall. Replaces the rules FusionPBX's installer sets, which accept SIP, media and
# the admin page from anywhere. A phone system reachable from the internet is used for toll fraud, so here
# everything is refused except from the office network and the tailnet:
#   - SSH (22), the admin page (80, 443): office network and tailnet;
#   - SIP (5060 to 5091, UDP and TCP) and call audio (RTP, UDP 16384 to 32768): office network and tailnet;
#   - known SIP scanners are dropped first (the installer's own list).
# The allowed networks come from /etc/pbx/site.json ("allowed_v4", "allowed_v6": lists of networks) when it
# exists; the defaults are the private IPv4 ranges, the tailnet's ranges and IPv6 link-local. Run as root.
set -eu

SITE=/etc/pbx/site.json
V4="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10"
V6="fd7a:115c:a1e0::/48"
if [ -f "$SITE" ]; then
    V4=$(jq -r '(.allowed_v4 // empty)[]' "$SITE" | tr '\n' ' ')
    V6=$(jq -r '(.allowed_v6 // empty)[]' "$SITE" | tr '\n' ' ')
fi
for net in $V4 $V6; do
    case "$net" in 0.0.0.0/0|::/0) echo "refusing to open the phone system to the whole internet ($net)" >&2; exit 1;; esac
done

rules() { # command, networks
    cmd=$1; shift
    $cmd -P INPUT ACCEPT
    $cmd -F INPUT
    $cmd -A INPUT -i lo -j ACCEPT
    $cmd -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
    for agent in friendly-scanner sipcli/ VaxSIPUserAgent/ pplsip "system " exec. "multipart/mixed;boundary"; do
        for proto in udp tcp; do
            $cmd -A INPUT -p $proto --dport 5060:5091 -m string --string "$agent" --algo bm --icase -j DROP
        done
    done
    for net in "$@"; do
        $cmd -A INPUT -s "$net" -p tcp -m multiport --dports 22,80,443 -j ACCEPT
        $cmd -A INPUT -s "$net" -p tcp --dport 5060:5091 -j ACCEPT
        $cmd -A INPUT -s "$net" -p udp --dport 5060:5091 -j ACCEPT
        $cmd -A INPUT -s "$net" -p udp --dport 16384:32768 -j ACCEPT
    done
}

rules iptables $V4
for net in $V4; do iptables -A INPUT -s "$net" -p icmp --icmp-type echo-request -j ACCEPT; done
iptables -P INPUT DROP
iptables -P FORWARD DROP

rules ip6tables $V6
# IPv6 needs neighbour discovery on the local link to work at all.
ip6tables -A INPUT -s fe80::/10 -p ipv6-icmp -j ACCEPT
for net in $V6; do ip6tables -A INPUT -s "$net" -p ipv6-icmp -j ACCEPT; done
ip6tables -P INPUT DROP
ip6tables -P FORWARD DROP

# Kept across reboots (iptables-persistent, which the installer adds).
if command -v netfilter-persistent >/dev/null; then
    netfilter-persistent save >/dev/null
else
    mkdir -p /etc/iptables
    iptables-save >/etc/iptables/rules.v4
    ip6tables-save >/etc/iptables/rules.v6
fi
# fail2ban hangs its own chains off INPUT; the flush above removed those links, so let it add them again.
systemctl restart fail2ban 2>/dev/null || true
echo "firewall: SSH, admin page, SIP and call audio from $(echo $V4 $V6 | wc -w) allowed networks only"
