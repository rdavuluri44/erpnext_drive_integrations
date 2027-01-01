#!/usr/bin/env bash
# Inside the throwaway container of .github/workflows/new-site.yml only: the apps at the commits we pin, without their web pages' build.
set -euo pipefail
apt-get update -qq
apt-get install -y -qq --no-install-recommends git gcc g++ pkg-config libmariadb-dev mariadb-client libffi-dev procps >/dev/null
mkdir -p /bench/apps /bench/sites /bench/logs /bench/config
mkdir -p /var/lib/cloud-integration   # the folder our containers mount (deployment/stacks/erp.compose.json)
python - <<'P' > /bench/pins
import json
pins = json.load(open('/src/deployment/upstream-lock.json'))
for app in ('frappe', 'erpnext', 'hrms', 'india_compliance', 'india_payroll', 'payment_integration_utils', 'razorpayx_integration', 'insights'):
    print(app, pins[app]['url'], pins[app]['commit'])
P
while read -r app url commit; do
  git init -q "/bench/apps/$app"
  git -C "/bench/apps/$app" fetch -q --depth 1 "$url" "$commit"
  git -C "/bench/apps/$app" checkout -q FETCH_HEAD
done < /bench/pins
mkdir /bench/apps/erpnext_drive_integrations
cp -r /src/erpnext_drive_integrations /src/pyproject.toml /src/README.md /bench/apps/erpnext_drive_integrations/
python -m venv /bench/env
# With the fixed versions of the image (BUILD-3): a list that does not fit the apps stops here, and the trial runs on what the image holds.
/bench/env/bin/pip install -q --disable-pip-version-check -c /src/deployment/python-constraints.txt -e /bench/apps/frappe -e /bench/apps/erpnext -e /bench/apps/hrms -e /bench/apps/india_compliance -e /bench/apps/india_payroll \
  -e /bench/apps/payment_integration_utils -e /bench/apps/razorpayx_integration -e /bench/apps/insights -e /bench/apps/erpnext_drive_integrations
printf '%s\n' frappe erpnext hrms india_compliance india_payroll payment_integration_utils razorpayx_integration insights erpnext_drive_integrations > /bench/sites/apps.txt
cat > /bench/sites/common_site_config.json <<'J'
{"db_host": "db", "redis_cache": "redis://redis:6379/0", "redis_queue": "redis://redis:6379/1", "redis_socketio": "redis://redis:6379/1",
 "socketio_port": 9000, "webserver_port": 8000, "cloud_features": {"file_links": true}}
J
# file_links is off unless it is switched on; on from the start, so its pages and its record types are tried as on a site that uses them.
