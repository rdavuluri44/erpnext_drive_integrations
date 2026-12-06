#!/bin/sh
# P167: sign-in to the phone system's admin page through our sign-in service (authentik), with FusionPBX's
# OpenID Connect app at a pinned commit. Run as root on the VM after install.sh:
#
#     sh integrations/pbx/enable_sso.sh
#
# Reads (never prints):
#   /root/pbx-secrets/oidc-client.json  {"client_id", "client_secret", "metadata_path"}, made on the sign-in
#                                        service (authentik_test_client.py for the test one)
#   /etc/pbx/site.json                   "sso_domain": the sign-in service's host name
# Uses the app's generic plugin (named "microsoft": discovery address, client, claim mapping are all settings)
# and switches the Google and Okta buttons off. A person signs in only when a FusionPBX user with the same
# e-mail address exists (mapping email=user_email); their FusionPBX groups decide what they may do. The local
# administrator stays the backup door.
set -eu
umask 022

HERE=$(cd "$(dirname "$0")" && pwd)
LOCK="$HERE/pbx-lock.json"
CLIENT=/root/pbx-secrets/oidc-client.json
SITE=/etc/pbx/site.json
APP=/var/www/fusionpbx/app/open_id

[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
[ -d /var/www/fusionpbx ] || { echo "FusionPBX is not installed" >&2; exit 1; }
REPO=$(jq -er .open_id_app.repo "$LOCK"); COMMIT=$(jq -er .open_id_app.commit "$LOCK")
DOMAIN=$(jq -er .sso_domain "$SITE")
CLIENT_ID=$(jq -er .client_id "$CLIENT")
META_PATH=$(jq -er .metadata_path "$CLIENT")
jq -er .client_secret "$CLIENT" | grep -qE '^[A-Za-z0-9_-]{32,}$' || { echo "client secret: unexpected format" >&2; exit 1; }
echo "$CLIENT_ID" | grep -qE '^[A-Za-z0-9_-]+$' || { echo "client id: unexpected format" >&2; exit 1; }
echo "$DOMAIN" | grep -qE '^[a-z0-9.-]+$' || { echo "sso_domain: unexpected format" >&2; exit 1; }
echo "$META_PATH" | grep -qE '^/[A-Za-z0-9/._-]+/\.well-known/openid-configuration$' || { echo "metadata_path: unexpected format" >&2; exit 1; }

# The app, at the pinned commit.
if [ ! -d "$APP/.git" ]; then
    git clone -q "$REPO" "$APP"
fi
git -C "$APP" fetch -q origin
git -C "$APP" -c advice.detachedHead=false checkout -q "$COMMIT"
[ "$(git -C "$APP" rev-parse HEAD)" = "$COMMIT" ] || { echo "open_id app is not at the pinned commit" >&2; exit 1; }
chown -R www-data:www-data "$APP"
(cd /var/www/fusionpbx && php core/upgrade/upgrade.php >/dev/null)

# Its settings. The secret goes through a root-only file read by psql from standard input, not a command line.
SQL=$(mktemp /root/pbx-sso.XXXXXX.sql); chmod 600 "$SQL"
{
    printf "\\\\set cid '%s'\n" "$CLIENT_ID"
    printf "\\\\set secret '%s'\n" "$(jq -er .client_secret "$CLIENT")"
    printf "\\\\set domain '%s'\n\\\\set path '%s'\n" "$DOMAIN" "$META_PATH"
    cat <<'EOF'
begin;
update v_default_settings set default_setting_enabled = 'false'
 where default_setting_category = 'open_id' and default_setting_subcategory = 'methods'
   and default_setting_value in ('open_id_google', 'open_id_okta');
update v_default_settings set default_setting_value = 'true', default_setting_enabled = 'true'
 where default_setting_category = 'open_id' and default_setting_subcategory in ('enabled', 'suppress_errors');
update v_default_settings set default_setting_enabled = 'true'
 where default_setting_category = 'open_id' and default_setting_subcategory = 'methods'
   and default_setting_value = 'open_id_microsoft';
update v_default_settings set default_setting_value = :'cid', default_setting_enabled = 'true'
 where default_setting_category = 'open_id' and default_setting_subcategory = 'microsoft_client_id';
update v_default_settings set default_setting_value = :'secret', default_setting_enabled = 'true'
 where default_setting_category = 'open_id' and default_setting_subcategory = 'microsoft_client_secret';
update v_default_settings set default_setting_value = :'domain', default_setting_enabled = 'true'
 where default_setting_category = 'open_id' and default_setting_subcategory = 'microsoft_metadata_domain';
update v_default_settings set default_setting_value = :'path', default_setting_enabled = 'true'
 where default_setting_category = 'open_id' and default_setting_subcategory = 'microsoft_metadata_path';
update v_default_settings set default_setting_value = 'email=user_email', default_setting_enabled = 'true'
 where default_setting_category = 'open_id' and default_setting_subcategory = 'microsoft_username_mapping';
commit;
EOF
} >"$SQL"
su postgres -c "psql -q -v ON_ERROR_STOP=1 -d fusionpbx" <"$SQL" >/dev/null
shred -u "$SQL" 2>/dev/null || rm -f "$SQL"
rm -rf /var/cache/fusionpbx/* 2>/dev/null || true
systemctl reload php8.4-fpm

echo "sign-in through $DOMAIN switched on (client $CLIENT_ID); the local administrator stays as the backup door"
