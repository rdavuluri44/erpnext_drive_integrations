#!/usr/bin/env bash
# Inside the throwaway container of .github/workflows/form-copy.yml only: Node as we pin it, and the pages of the apps this trial opens.
set -euo pipefail
read -r node yarn < <(python -c "import json;l=json.load(open('/src/deployment/build-lock.json'));print(l['node_version'],l['yarn_version'])")
apt-get install -y -qq --no-install-recommends curl xz-utils ca-certificates >/dev/null
cd /tmp
curl -fsSLO "https://nodejs.org/dist/v$node/node-v$node-linux-x64.tar.xz"
curl -fsSL "https://nodejs.org/dist/v$node/SHASUMS256.txt" | grep " node-v$node-linux-x64.tar.xz\$" | sha256sum -c -
tar -xJf "node-v$node-linux-x64.tar.xz" -C /usr/local --strip-components=1
npm install -g --silent "yarn@$yarn"
for app in frappe erpnext hrms india_compliance; do
  (cd "/bench/apps/$app" && yarn install --frozen-lockfile --ignore-scripts --silent) || (cd "/bench/apps/$app" && yarn install --frozen-lockfile --silent)
done
cd /bench/sites && /bench/env/bin/python - <<'P'
import frappe
import frappe.commands
from frappe import bundler
frappe.init('')
bundler.setup()
bundler.make_asset_dirs()
frappe.commands.popen('yarn run production --apps frappe,erpnext,hrms,india_compliance', cwd=frappe.get_app_source_path('frappe'), env=bundler.get_node_env(), raise_err=True)
bundler.build_framework_islands(production=True)
P
ls /bench/sites/assets/frappe/dist/js | head -n 5
