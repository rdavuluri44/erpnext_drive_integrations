# The admin's alert inbox

## 1. What it is for, and who uses it

Every check on every server (sites reachable, backups, restore drills, drift, editor saves, upstream advisories,
reboots, the network) reports to **one inbox in the ERP**: one record per problem, critical ones mailed at once,
and a daily summary. The admin (by default the System Manager role) reads it and acts.

## 2. Setting it up from scratch

1. **On every server that runs a check, before installing the check units** (the units name the sender and its
   group), as root from a checkout of `main`:
   - make the `cloud-alerts` group;
   - install `tools/send_alert.py` and `tools/host_check.py` in `/opt/cloud-alerts/`.
2. **To make a server report:**
   1. write a token straight to `/etc/cloud-alerts/token` (0640 root:cloud-alerts) and never show it;
   2. put its SHA-256 into the ERP site config `cloud_alerts.sources` under the server's source name;
   3. copy `deployment/cloud-alerts.example.json` to `/etc/cloud-alerts/config.json` and set source, host, the
      private address and the ERP address.
3. **ERP site config** (private), `cloud_alerts`: `sources`, `role` (default System Manager), `links` (the admin
   tools panel) and `mail` (default true).
4. **Route:** servers reach the report method over the private network only
   (`deployment/config/proxy/cloud-alert-report.yaml`).
5. **Check at the end:** `send_alert.py send --key test --severity info --title "Sender test"` answers 0 and shows
   on `/admin-alerts`; the same with `--resolved` resolves it.

## 3. The workflow

1. A check runs in its systemd unit through the sender (`send_alert.py run --if-configured --key KEY ... --
   <the check>`). The check's own output and exit code are unchanged.
2. **A failure opens or updates one record** (`source:key`). A repeat counts on the same record; a pass resolves
   it; a new failure reopens it as unread.
3. **Mail:**
   - at once for a critical alert when it opens, reopens or turns critical, and when it resolves;
   - at most once an hour per alert for a check that keeps flapping;
   - a "resolved" mail only if the opening was mailed;
   - one summary a day while anything is open.
4. The admin sees open alerts in the Desk's Inbox ("needs my decision") and on `/admin-alerts`, with the links to
   the admin tools.
5. **The ERP itself is down:** the sender mails a critical alert directly through the host-check mail sender.

**Exceptions:**
- **A server without `/etc/cloud-alerts/config.json`:** the sender steps aside and the check runs as before.
- **Units that run as a dynamic user** (HTTPS probe, upstream watch) can't read the root-only mail password, so
  when the inbox is down they write one journal line. Giving them the fallback is the owner's choice per server.

**Daily checks the admin walks through:** the SOP
[admin-alerts-and-daily-checks.md](../sop/admin-alerts-and-daily-checks.md).

## 4. The rules

- **The admin receives the alerts and sees them on the Desk** (owner, 26 November 2026: alerts nobody watches are
  no alerts; decision "The admin receives the alerts", P72, P53).
- **One alert inbox for the admin, one record per problem, one sender with a token per server** (decision "One
  alert inbox for the admin", P72). Who is admin comes from site config, because ERP roles are not mapped from
  sign-in groups.
- **Every check reports to the inbox** (decision "Every check reports to the alert inbox", P72 stage 2). Drift
  (exit 2) is a warning; an upstream "upgrade now" (exit 2) is critical.
- **Alerts move into the Inbox, the Desk's home;** there is no Alerts entry in the top bar (owner, 29 November
  2026; decision "One Inbox is the home"). ~~An Alerts entry on the Desk with the unread count~~ (P72, 26 November
  2026).
- **After a reboot every container that ran before must run again; the admin is mailed** (owner, 26 November 2026;
  P57).
- **Every server checks that it still reaches the internet**, and mails once on loss and once on return; it repairs
  nothing (owner, 30 November 2026: "yes, go"; P128).
- **The token travels in `X-Alert-Token`,** because Frappe refuses an unknown two-part `Authorization` header before
  a guest method runs.

## 5. In the code

| Part | Where |
|:--|:--|
| Inbox, report method, mail, daily summary | `erpnext_drive_integrations/admin_alerts/` (`api.report`, daily `api.daily_digest`), doctype **System Alert** |
| Page | `erpnext_drive_integrations/www/admin_alerts.py`, `.html` |
| Sender | `tools/send_alert.py` (`send`, `run`) |
| Wired checks | `tools/render_host_checks.py`, `integrations/monitoring/*.service`, `deployment/drift-check.service.example`, `deployment/upstream-watch.service.example`, `integrations/onlyoffice/editor-safety.service.example`, `integrations/headscale/systemd/headscale-duplicate-nodes.service` (P227) |
| Tests | `tests/admin_alerts/`, `tests/test_send_alert.py` |
| Upstream register | PROXY-7 |

**Report method** (POST, guest, 240 a minute, token in `X-Alert-Token`):

| Field | Rule |
|:--|:--|
| `source` | one entry of `cloud_alerts.sources` |
| `key` | `a-z 0-9 . _ : -`, up to 80 |
| `severity` | `critical`, `warning` or `info` |
| `title` | up to 140 |
| `detail` | optional, up to 2000 |
| `host` | optional, up to 64 |
| `link` | optional https or http address, or a path from `/`, up to 300 |
| `state` | `open` (default) or `resolved` |

Anything else is refused, and control characters are removed.

**Check keys:** `boot-check`, `restart-watch`, `https-probe`, `backup` (critical), `restore-drill` (warning),
`drift`, `editor-safety`, `upstream-watch`; also the office editor check (P80) and the upstream copies job (P124).

**Settings** (`cloud_alerts`, private):

| Setting | Default |
|:--|:--|
| `role` | System Manager |
| `mail` | true |
| `links` | none |
| `cloud_features.admin_alerts` | on |
| Repeat mail per alert | at most once an hour (fixed in code) |

## 6. SOPs and related guides

- SOPs: [admin-alerts-and-daily-checks.md](../sop/admin-alerts-and-daily-checks.md) (with "Network lost on a
  server"; a certificate is renewed at 21 days, owner, 1 December 2026),
  [host-checks-install.md](../sop/host-checks-install.md) (installing the sender on a server),
  [planned-reboot.md](../sop/planned-reboot.md).
- Guides: [team-tasks-and-inbox.md](team-tasks-and-inbox.md), [office-editor.md](office-editor.md).
- Work items: P53, P57, P72, P128.
