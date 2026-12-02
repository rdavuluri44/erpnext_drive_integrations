#!/bin/bash
# Install or update the thin-client boot service on a boot server from a copied build folder (P166).
#   sudo ./install_boot_server.sh STAGE VERSION
# STAGE holds tftp/, server/ and VERSION/ (from build_in_container.sh). Installs only Debian's dnsmasq-base (the
# program, never the dnsmasq package and its own service), writes only /etc/thinclient, /srv/thinclient,
# /var/log/thinclient and the two units, and records what it did in /etc/thinclient/INSTALLED.
# remove_boot_server.sh is the way back. Switching versions later: the SOP (docs/sop/thin-client-image.md).
set -euo pipefail
stage=$1 version=$2
[ -d "$stage/$version" ] && [ -d "$stage/server" ] && [ -d "$stage/tftp" ] || { echo "stage incomplete"; exit 1; }
(cd "$stage/$version" && sha256sum -c --quiet SHA256SUMS)
command -v nginx >/dev/null || { echo "nginx is missing: install Debian's nginx first (and disable its own service if" \
  "the host does not use it); the images get an nginx instance of their own"; exit 1; }
# dpkg-query fails for a package never installed; with pipefail that would end the script, so it may fail here.
installed() { { dpkg-query -W -f '${db:Status-Abbrev} ${Package}\n' "$@" 2>/dev/null || true; } | awk '$1 == "ii" {print $2}'; }
before=$(installed dnsmasq-base libnftables1 | tr '\n' ' ')
if [ -z "$(installed dnsmasq-base)" ]; then
  DEBIAN_FRONTEND=noninteractive apt-get -q install -y --no-install-recommends dnsmasq-base >/dev/null
fi
install -d -m 755 /etc/thinclient /srv/thinclient/http /srv/thinclient/tftp /var/log/thinclient
install -m 644 "$stage/tftp/undionly.kpxe" "$stage/tftp/ipxe.efi" /srv/thinclient/tftp/
rm -rf "/srv/thinclient/http/$version"
cp -r "$stage/$version" "/srv/thinclient/http/$version"
chmod -R a+rX "/srv/thinclient/http/$version"
# Switch in one step: a PC that starts meanwhile gets the old or the new version, never a mix.
ln -sfn "$version/boot.ipxe" /srv/thinclient/http/boot.ipxe.new
mv -T /srv/thinclient/http/boot.ipxe.new /srv/thinclient/http/boot.ipxe
install -m 644 "$stage/server/dnsmasq-thinclient.conf" "$stage/server/thinclient-http.conf" /etc/thinclient/
if [ -f "$stage/server/thinclient-firewall" ]; then install -m 755 "$stage/server/thinclient-firewall" /etc/thinclient/; fi
install -m 644 "$stage/server/thinclient-dnsmasq.service" "$stage/server/thinclient-http.service" /etc/systemd/system/
dnsmasq --test --conf-file=/etc/thinclient/dnsmasq-thinclient.conf
nginx -t -q -c /etc/thinclient/thinclient-http.conf
# The first install's record stays (remove_boot_server.sh reads which packages were there before); updates add a line.
if [ ! -f /etc/thinclient/INSTALLED ]; then
  {
    echo "installed $(date -u +%FT%TZ) version $version"
    echo "packages present before: ${before:-none}"
    echo "files: /etc/thinclient /srv/thinclient /var/log/thinclient /etc/systemd/system/thinclient-dnsmasq.service" \
      "/etc/systemd/system/thinclient-http.service"
  } > /etc/thinclient/INSTALLED
else
  echo "updated $(date -u +%FT%TZ) version $version" >> /etc/thinclient/INSTALLED
fi
systemctl daemon-reload
systemctl enable thinclient-dnsmasq.service thinclient-http.service
systemctl restart thinclient-dnsmasq.service thinclient-http.service
sleep 2
systemctl is-active thinclient-dnsmasq.service thinclient-http.service
