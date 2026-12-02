#!/bin/bash
# Remove the thin-client boot service from a boot server again (P166; the way back from install_boot_server.sh).
#   sudo ./remove_boot_server.sh
# Stopping the services also removes their firewall chains (ExecStopPost). Other services on the host, its
# own nginx and firewall rules are not touched.
set -u
systemctl disable --now thinclient-dnsmasq.service thinclient-http.service 2>/dev/null
for chain in THINCLIENT-DNSMASQ THINCLIENT-HTTP; do
  while iptables -D INPUT -j "$chain" 2>/dev/null; do :; done
  iptables -F "$chain" 2>/dev/null; iptables -X "$chain" 2>/dev/null
done
rm -f /etc/systemd/system/thinclient-dnsmasq.service /etc/systemd/system/thinclient-http.service
systemctl daemon-reload
# Only the packages the install added (it recorded what was there before); never a general autoremove.
remove=''
if [ -f /etc/thinclient/INSTALLED ]; then
  before=$(sed -n 's/^packages present before: //p' /etc/thinclient/INSTALLED)
  for p in dnsmasq-base libnftables1; do
    case " $before " in *" $p "*) ;; *) remove="$remove $p" ;; esac
  done
else
  echo "no install record: packages are left in place"
fi
rm -rf /etc/thinclient /srv/thinclient /var/log/thinclient
if [ -n "$remove" ]; then
  # shellcheck disable=SC2086
  DEBIAN_FRONTEND=noninteractive apt-get -q purge -y $remove >/dev/null
fi
echo "removed; check: ss -lunp | grep -E ':(67|69|4011) ' and iptables -S | grep -i thinclient should print nothing"
