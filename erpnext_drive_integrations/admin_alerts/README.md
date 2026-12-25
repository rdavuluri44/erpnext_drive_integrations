# Admin alert inbox (`admin-alerts`, P72, P53)

One place in ERP where every check on every server reports, and where the admin sees what needs acting on.

## Purpose

The servers check themselves (sites reachable, backups made, restore drills, stacks in step with `main`, editor
saves, upstream advisories), but a result nobody reads protects nothing. The owner decided on 26 November 2026
that the admin receives the alerts and sees them (today on `/admin-alerts`, later in the Inbox). This module is that inbox:

- **One record per problem.** Each check reports with a key (`source:key`, one source per server). A repeat
  updates the same record and counts it; the check passing again resolves it; failing again later reopens it
  and shows it as unread again.
- **Mail at once for critical alerts** (when one opens, reopens, or an open alert turns critical, and when it is
  resolved), and **one summary mail a day** while anything is open. Plain repeats send no mail. A check that keeps
  failing and passing mails at most once an hour per alert (turning critical is always mailed), and a "resolved"
  mail goes out only when the admin was told about the opening.
- **The page `/admin-alerts`**: open alerts newest first (unread ones marked "New"), those resolved in the last
  seven days, and a panel of admin tool links. There is no Alerts entry on the Desk (owner, 29 November 2026,
  replacing the Alerts entry with its unread count of 26 November): alerts move into the Inbox, the Desk's home
  (P121); until then `/admin-alerts` is opened directly.
- **The sender `tools/send_alert.py`**, which every check uses. When ERP cannot be reached it mails critical
  alerts directly through the host-check mail sender, so "ERP is down" still reaches the admin.

Stage 1 builds the inbox and the sender. **Stage 2** (29 November 2026) wires every existing check to the sender
and opens a narrow proxy route for the report method only, over the tailnet (see "Stage 2: every check reports"
below; the ERP address is otherwise behind the sign-in gateway).

## Contents

- `erpnext_drive_integrations/admin_alerts/**`: `api.py` (report endpoint, mail, daily summary, seen tracking),
  `hooks.py` (the `/admin-alerts` route and the daily job), the **System Alert** DocType (read, report and
  delete for System Manager; nothing is created or edited in the UI).
- `erpnext_drive_integrations/www/admin_alerts.py` and `.html`: the page (plain HTML, no outside assets).
- `erpnext_drive_integrations/public/app-logos/alerts.svg`: the alerts' icon. The Desk has no Alerts entry in its bar
  (owner, 29 November 2026): alerts move into the Inbox, the Desk's home (P121); until then `/admin-alerts` is
  opened directly.
- `tools/send_alert.py`: the sender (standard library, Python 3.9 or newer).
- Stage 2 wiring, owned by the modules of the checks: the check units (listed below), the sender config example
  `deployment/cloud-alerts.example.json` and the route `deployment/config/proxy/cloud-alert-report.yaml`.
- Tests: `tests/admin_alerts/**`, `tests/test_send_alert.py`.

The report method (`erpnext_drive_integrations.admin_alerts.api.report`, POST, guest, 240 a minute) takes JSON:
`source`, `key` (`a-z 0-9 . _ : -`, up to 80), `severity` (`critical`, `warning`, `info`), `title` (up to 140),
optional `detail` (up to 2000), `host` (up to 64), `link` (an https or http address, or a path starting with `/`,
up to 300) and `state` (`open`, the default, or `resolved`). Anything else is refused; control characters are
removed. The token goes in the **`X-Alert-Token`** header. It is not sent as `Authorization: Bearer`, because
Frappe treats any two-part Authorization header as an OAuth or API-key sign-in and refuses the request before a
guest method runs.

## Requirements

Modules: `erp-addon-shell` (hook composition), `portal-sso` (the Desk page and its sign-in), `deployment` (the
host-check mail sender, `tools/host_check.py`, used for the fallback). ERP outgoing mail for the alert mails.

## Reuse

Copy this folder, the two `www/admin_alerts.*` files, the icon and `tools/send_alert.py` (with
`tools/host_check.py`). Add `admin_alerts` to the feature list in `hooks.py` and `Admin Alerts` to `modules.txt`.
Open `/admin-alerts` directly (the Desk's Inbox will show the alerts, P121). Run
`bench migrate`.

## Configuration

Private site config (never in Git), `cloud_alerts` (neutral example in `deployment/erp/site-config.example.json`):

```json
"cloud_alerts": {
  "sources": {"web-1": "<sha256 hex of web-1's token>"},
  "role": "System Manager",
  "links": [{"label": "Monitoring", "url": "https://monitoring.example.com/", "note": "dashboards"}],
  "mail": true
}
```

- `sources`: one entry per server; only the SHA-256 of each token is stored, so a copy of the site config cannot
  report. The token is made on the server and kept in `/etc/cloud-alerts/token` (0640 root:cloud-alerts, see
  "Installing the sender"); the `sha256sum` of the token text without the newline
  (`tr -d '\n' < /etc/cloud-alerts/token | sha256sum`) goes into `sources`. Never paste the token itself anywhere.
- `role` (default System Manager): who receives the mail and sees the page. ERP roles are not
  mapped from sign-in groups, so this is set here. The Desk list of System Alert records stays System Manager.
- `links`: the admin tools panel; only http(s) addresses are shown. The page says they are reachable only from
  devices on the company tailnet and that each tool has its own administrator sign-in for now.
- `mail` (default true): false stops all alert and summary mail (the inbox still records).
- Switch the feature off with `cloud_features: {"admin_alerts": false}`.

Sender config on each server, `/etc/cloud-alerts/config.json` (0644, no secret in it; `--config` for another
path; example `deployment/cloud-alerts.example.json`):

```json
{"url": "https://erp.example.com/api/method/erpnext_drive_integrations.admin_alerts.api.report",
 "source": "web-1", "token_file": "/etc/cloud-alerts/token", "host": "web-1",
 "address": "100.64.0.10", "timeout": 10, "fallback_mail": "/etc/cloud-host-check/config.json"}
```

`address` (optional) connects to that address while still verifying the certificate for the URL's host name.
`fallback_mail` is the host-check config whose `alert` section `tools/host_check.py` mails with. Use:
`send_alert.py send --key disk --severity warning --title "Disk 85% full"` or wrap a check:
`send_alert.py run --if-configured --key boot --title "Boot check" --warn-exit 2 -- /usr/local/bin/host_check.py boot`.
`run` options: `--severity` (default critical) for a failure, `--warn-exit N...` exit codes that are only a
warning, `--critical-exit N...` exit codes that are always critical (they win over `--warn-exit`), `--link`, and
`--if-configured`: without the config file the sender simply replaces itself with the check (same output and exit
code, nothing reported), so a unit keeps working on a server where the sender is not set up.

## Installing the sender (each server)

Do this on every server that runs one of the check units below, **before** installing the new unit files, even
where no alerts are to be sent yet: the units call `/opt/cloud-alerts/send_alert.py`, and the units that run as a
dynamic user name the `cloud-alerts` group (systemd refuses to start a unit whose group does not exist). As root,
from a checkout of `main`:

    groupadd --system cloud-alerts                       # once; holds read access to the token
    install -d -m 0755 /opt/cloud-alerts /etc/cloud-alerts
    install -m 0755 tools/send_alert.py /opt/cloud-alerts/send_alert.py
    install -m 0644 tools/host_check.py /opt/cloud-alerts/host_check.py   # the sender imports its mail code

That is enough for the units to run as before. To make the server report:

1. **Token**, written straight to its file and never shown:
   `umask 027; python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > /etc/cloud-alerts/token`, then
   `chown root:cloud-alerts /etc/cloud-alerts/token && chmod 0640 /etc/cloud-alerts/token`.
2. **Its SHA-256** (`tr -d '\n' < /etc/cloud-alerts/token | sha256sum`) goes into the ERP site config under
   `cloud_alerts.sources` with this server's source name (see Configuration). Only the hash leaves the server.
3. **Config**: copy `deployment/cloud-alerts.example.json` to `/etc/cloud-alerts/config.json` (0644 root:root) and
   set `source`, `host`, `address` (production's tailnet address, where the private entry point answers) and the
   production ERP host name in `url`. Drop `_comment`.
4. **Check** by hand: `python3 /opt/cloud-alerts/send_alert.py send --key test --severity info --title "Sender
   test"` answers 0 and the alert shows on `/admin-alerts`; resolve it with the same command and `--resolved`.

The fallback mail reads the host-check config and its SMTP password file. Units that run as root (boot check,
restart watch, backup and restore-drill monitors, drift check, editor safety) can use it; the two that run as a
dynamic user (HTTPS probe, upstream watch) can read the token through the group but not the root-only password
file, so for them an unreachable inbox is one line in the journal. To give them the fallback too, make the alert
sender's password file `0640 root:cloud-alerts` (it is the dedicated alert account, P57); that is the owner's
choice per server.

## Stage 2: every check reports

Each check's unit runs the check's own command, unchanged, after
`/usr/bin/python3 /opt/cloud-alerts/send_alert.py run --if-configured --key KEY --title TITLE ... --`:

| Check | Unit | Key | Severity |
| --- | --- | --- | --- |
| Boot check | `cloud-boot-check.service` (`tools/render_host_checks.py`) | `boot-check` | critical |
| Restart watch | `cloud-restart-watch.service` (`tools/render_host_checks.py`) | `restart-watch` | critical |
| HTTPS and certificate probe | `integrations/monitoring/cloud-https-monitor.service` | `https-probe` | critical |
| Backup report | `integrations/monitoring/cloud-backup-monitor.service` | `backup` | critical |
| Restore drill report | `integrations/monitoring/cloud-restore-drill-monitor.service` | `restore-drill` | warning |
| Drift check | `deployment/drift-check.service.example` | `drift` | critical; drift (exit 2) warning |
| Editor file safety | `integrations/onlyoffice/editor-safety.service.example` | `editor-safety` | critical (alarm, exit 2, too) |
| Upstream watch | `deployment/upstream-watch.service.example` | `upstream-watch` | warning (exit 3); "upgrade now" (exit 2) or a broken run (exit 1) critical |
| Office editor registered (P80) | `cloud-editor-check.service` (`tools/render_host_checks.py`, hosts with Drive) | `editor-check` | critical |
| Upstream copies (P124) | `deployment/upstream-copies.service.example`, step 1 | `upstream-copies` | warning |
| Upstream copies, RustFS copy (P124) | `deployment/upstream-copies.service.example`, step 2 | `upstream-copies-sync` | warning |
| Phone alert watch could not run (P351) | `deployment/alert-watch.service.example` (sender required, no `--if-configured`) | `alert-watch-run` | critical |

A check passing resolves its alert; a failure opens it with the check's DOWN / ALERT / FAIL / ERROR / DRIFT /
"Upgrade now" lines (the HTTPS probe's DOWN lines name the failing site or certificate). The units that run as a
dynamic user get `SupplementaryGroups=cloud-alerts`; the backup and restore-drill monitors no longer use
`PrivateNetwork` (the sender needs the network; the probe still only reads files), and the monitors' start
timeouts leave room for the sender. The boot check and restart watch also keep mailing through their own
`alert` section, so a host-check failure can arrive twice (inbox and direct mail) until that mail is retired.

**Route.** Servers report over the tailnet only. Production: `deployment/config/proxy/cloud-alert-report.yaml`, a
POST-only router for the report path on the private entry point `mailprivate` (bound to production's tailnet
address), straight to the ERP service with identity and Authorization headers removed and no sign-in gate; the
public `https` entry point keeps the ERP behind the gate (tested: the path is on the private entry point only).
Install it with the other route files (example.com replaced with the production domain). Test site: the test
ingress has no private entry point, so `tools/prepare_ingress.py` serves the same router limited to the private
networks (`private-admin`: `admin_networks`, default the tailnet range and localhost), and refuses a profile whose
relay source lies in those networks, so relayed public visitors never reach it.

## Tests

- `tests/admin_alerts/test_api.py` (fake Frappe): token accepted only for a configured source with its token;
  strict validation; new, repeat, turn-critical, resolve and reopen; mail only when due; recipients; daily
  summary; unread count and marking seen without changing `modified`.
- `tests/admin_alerts/test_desk_entry.py`: the Alerts entry only for admins, with the count, and the Desk survives
  an error; the page sends guests to sign-in, refuses others and marks what it showed as seen.
- `tests/test_send_alert.py`: the run wrapper (resolve on success, marked lines on failure, `--warn-exit`,
  `--critical-exit`, exit code passed through, `--if-configured` running the check unchanged without a config),
  the fallback mail for critical alerts only, the token never in output, the address connection verifying the
  URL's host name, every check unit wrapping its original command with its key and severity, and the example
  config.
- Stage 2 elsewhere: `tests/test_host_checks.py` (rendered boot check, restart watch and editor check),
  `tests/test_rebuild_templates.py` (the report route only on the private entry point; the test ingress route
  limited to the private networks), `tests/test_promotion_plan.py` (the new files reach the servers and the proxy).
- To prove on the test site: the migrate creates the DocType; a report from the test VM's sender reaches it
  through the test ingress route; each wrapped unit runs on the test VM with and without the sender config; mail
  delivery; the page in the portal frame. The production route is production-only: check it right after promotion
  (a report from a server over the tailnet succeeds; the same POST from outside the tailnet gets the sign-in gate).

## Licenses

- Frappe Framework — MIT — https://github.com/frappe/frappe

This module's code was written with AI assistance (Claude Code); the maintainers review and test it before use.
