# Monitoring and the admin's alert inbox

How every server checks itself and is watched from outside, and how every result reaches one inbox that the admin
reads, with mail for what is serious.

## 1. What it is for, and who uses it

- **Admin** (the role in `cloud_alerts.role`, System Manager by default): reads the inbox every working day, acts or
  passes on.
- **Operator:** installs the checks and the sender, reads the server journals, fixes.
- **Owner:** decides anything urgent or needing a production change.

## 2. Setting it up from scratch

1. **The inbox in ERP:** feature `admin_alerts` on; site config `cloud_alerts` with `sources` (one entry per server:
   the SHA-256 of its token, never the token), `role`, `links` (the admin tools panel), `mail`. ERP's outgoing mail
   working.
2. **The sender on every server**, before any check unit is installed: the `cloud-alerts` group, `send_alert.py` and
   `host_check.py` (`erpnext_drive_integrations/admin_alerts/README.md`, "Installing the sender"). Then, to report:
   a token written straight to its file (0640 root:cloud-alerts, never shown), its SHA-256 in `cloud_alerts.sources`,
   and the sender config from `deployment/cloud-alerts.example.json`.
3. **The report route:** on production, one POST-only route for the report method on the private entry point
   (`deployment/config/proxy/cloud-alert-report.yaml`); on the test site, the same route limited to the private
   network.
4. **Host checks** on every server: boot check, restart watch, network check, and the editor check on hosts with Drive
   (`docs/production-moves.md`, "Installing the host checks"), each with its mail sender for when ERP is down.
5. **Probes on a host independent of what they watch:** `https_probe.py` with a `targets.json` (one entry per public
   address, its expected status, `minimum_certificate_days`); the backup monitor where the backup reports are
   written; the drill monitor on the test host; the TrueNAS pool-space monitor on the test VM
   (`cloud-storage-pool-monitor.timer`, with the upstream watch's read-only NAS key; P255). Keep TrueNAS's own
   capacity alert and its mail to the NAS admin on as well.
6. **Metrics and logs:** the `integrations/monitoring/observability/` compose with the `central` profile (Prometheus,
   Grafana, Loki, Alloy) on the monitoring host, the exporters (node_exporter, cAdvisor) on every watched host, the
   dashboard behind private HTTPS only, its admin password in a root-only file.
7. **Every other check** (drift check, upstream watch, upstream copies, editor file safety) wrapped by the sender in
   its unit.
7b. **The phone alert watch** (P351) on the test server and production: `deployment/alert-watch.*`, installed as in
   `docs/production-moves.md` ("The phone alert watch"). It runs `bench execute` in the ERP container, so it needs no
   scheduler or worker and mails its serious alert at once; the sender reports a run that fails (`alert-watch-run`).
   A scheduler paused on purpose is not judged; a deploy that keeps the scheduler or workers down for more than 3
   minutes, or a long job holding `default` or `short`, may raise it once without anything being stopped.
8. **Check at the end:** `send_alert.py send --key test --severity info ...` shows up in `/admin-alerts`; a reboot
   of a test host produces a clean boot check.

## 3. The workflow

1. A check runs on its timer, wrapped by the sender (`send_alert.py run --if-configured --key KEY -- COMMAND`).
2. A failure opens or updates the alert with that key (one record per problem); a pass resolves it; a later failure
   reopens it as unread.
3. **Mail:** at once when a critical alert opens, reopens or turns critical, and when it is resolved; at most once an
   hour per alert for a check that keeps flapping; one summary mail a day while anything is open.
4. **When ERP cannot be reached,** the sender mails critical alerts directly through the host-check mail sender.
5. **The admin's daily look** ([SOP](../sop/admin-alerts-and-daily-checks.md)): sites and certificates, last night's
   backups, the upstream watch digest, the drift check, the editor safety check, mail health.

**Exceptions:**
- **A server stops reporting, or a mail says "ERP unreachable":** the operator reads the check unit's journal.
- **"Network lost on a server":** follow the SOP section for it; on production a network change waits for a person.
- **A check did not run** (a timer stopped, a server down): that is a finding too.
- **A NAS pool fills up** (`storage-pool`): free space on the NAS (old snapshots first) before the VMs on it are
  paused. If the pool is already full, TrueNAS pauses the test VM, and with it this check: TrueNAS's own mail to its
  admin user is then the alert that still arrives.
- **Nobody can look on a given day:** say so to the owner beforehand.

## 4. The rules (logic)

- **Monitoring from day one; never only on the machine it watches; a missed check-in counts as an alert.** Owner,
  27 November 2026 (working agreements, "What every project's system has").
- **One inbox for the admin, one record per problem, critical alerts mailed at once, a daily summary, and a direct mail
  when ERP is down.** Decision log, 26 November 2026, "One alert inbox for the admin (P72, P53)" (owner: alerts nobody
  watches are no alerts).
- ~~**The admin sees alerts and exceptions in a Desk widget.**~~ Decision log, 26 November 2026, "The admin receives
  the alerts, and sees alerts and exceptions in a Desk widget (P72, P53)". Replaced: there is no Desk alerts entry
  (owner, 29 November 2026); the inbox is opened at `/admin-alerts` until the alerts join the Inbox (P121).
- **Every existing check reports through the sender, which replaces itself with the check where it is not set up.**
  Decision log, "Every check reports to the alert inbox (P72, stage 2)".
- **The report method is reached only over the private network.** Same entry: on production a private entry point;
  on test, the private allow list, and the ingress refuses a relay source inside the private networks.
- **The token travels in `X-Alert-Token`, and ERP keeps only its SHA-256.** Same entries: Frappe refuses an unknown
  two-part Authorization header before a guest method runs.
- **Metrics and logs stay private, on a host with spare memory.** Decision log, "Private metrics and monitoring logs
  (P72)".
- **The monitoring stack restarts always; exporter-only hosts remove the central containers.** Decision log,
  26 November 2026 (P57): Prometheus once stayed down 26 minutes after a reboot.
- **Every server checks that it still reaches the internet, every two minutes, and only reports.** Decision log,
  30 November 2026, "Every server checks that it still reaches the internet (P128)" (owner: "yes, go"): the test server
  lost its address for 15 hours unnoticed.
- **The boot check's mail may connect to the mail server's private address, still verifying its certificate.**
  Decision log, 27 November 2026 (owner chose the setting over a hosts-file patch).
- **Admin tools only over the private network, each with one local administrator account as the backup door.** Owner,
  27 November 2026 (working agreements).
- **Who receives alerts is a role in the deployment settings, not a name in code; alerts carry no secrets.** Owner,
  27 November 2026 (working agreements).
- **The ERP's own mail check reports to the inbox too, and sees mail that silently stops** (P261; 15 December 2026,
  after production sent no mail for about a month: the bell alert went unanswered, and "Suspend Sending" was on
  without any check seeing it). The hourly check
  (`onboarding/monitor.py`, production only) reports, besides the mail server not answering, mail errors and failed
  mail: sending suspended (Frappe's "suspend sending", the default `suspend_email_queue`) or muted (`mute_emails`),
  and mail still "Not Sent" after `stuck_after_minutes` (mail waiting for a later send time does not count). It keeps
  one critical alert `erp-mail:outgoing` open in the inbox while anything is wrong and resolves it when mail works
  again; the System Managers' bell (and phone) gets it at most once per `bell_repeat_hours`. The inbox's own mail
  goes through the same broken mail, so the bell and the inbox page are the sure way to see it.
- **Certificates are warned 21 days ahead; there is no separate reminder.** Owner, 1 December 2026 (decision "The owner's answers to the open points of the SOPs" (1 December 2026)): a
  failed renewal leaves three weeks. Replaces ~~14 days, and only for targets that set it~~.

- **NAS pools are watched from the test VM into the inbox: warning at 80% used, critical at 90%; TrueNAS's own mail
  stays the backup.** Decision log, 15 December 2026, "NAS pool space in the alert inbox, and daily TRIM in the VMs
  (P255)": the VM pool filled up and paused the VMs while the alert reached only the NAS's own admin mail.

- **Versions** (P163): Grafana 13.3.3 (P254) and Loki 3.7.11, pinned in `integrations/monitoring/observability/compose.yml`.
  There is no test copy of monitoring: new images are started once on the test server before production.

## 5. In the code

| Part | Where |
|:--|:--|
| Inbox | `erpnext_drive_integrations/admin_alerts/` (`api.py`: `report`, mail, `daily_digest`; the System Alert DocType), `www/admin_alerts.*` |
| ERP mail check | `erpnext_drive_integrations/onboarding/monitor.py` (`check_mail` hourly, `find_problems`, `tell_inbox`; settings screen **Mail Check Settings**); tests `tests/onboarding/test_monitor.py` |
| Sender | `tools/send_alert.py` (`send`, `run` with `--severity`, `--warn-exit`, `--critical-exit`, `--link`, `--if-configured`) |
| Host checks | `tools/host_check.py`, `tools/render_host_checks.py` |
| Probes | `integrations/monitoring/https_probe.py` (exit 1 a probe failed, 2 invalid config), `job_probe.py`, `truenas_pool_probe.py` (exit 1 warning, 2 cannot check, 3 critical), their units |
| Metrics and logs | `integrations/monitoring/observability/` |
| Tests | `tests/admin_alerts/`, `tests/test_send_alert.py`, `tests/test_host_checks.py`, `tests/test_https_monitor.py`, `tests/test_truenas_pool_probe.py` |

**The report call:** `admin_alerts.api.report`, POST, guest, 240 a minute; `source`, `key` (`a-z 0-9 . _ : -`, up to
80), `severity` (`critical`, `warning`, `info`), `title` (up to 140), optional `detail` (2000), `host` (64), `link`
(300), `state` (`open` or `resolved`). Anything else is refused.

**Keys and severities:** `boot-check`, `restart-watch`, `https-probe`, `backup`, `editor-check` critical;
`restore-drill` warning; `erp-mail:outgoing` (the ERP's mail check) critical; `drift` critical, drift itself a warning; `editor-safety` critical; `upstream-watch` warning,
"upgrade now" critical; `upstream-copies` and `upstream-copies-sync` warning; `mobile_push:alert-watch` (P351, host timer) and `alert-watch-run` (its run failed) critical, `mobile_push:alert-watch-paused` (scheduler off on purpose for 2 hours) warning; `storage-pool` warning, a pool at the critical line
critical.

**Settings:**

| Setting | Default | Range | Who changes it |
|:--|:--|:--|:--|
| `cloud_alerts.role` | System Manager | an ERP role | admin, in site config |
| `cloud_alerts.mail` | true | true, false | admin |
| `cloud_alerts.links` | none | http(s) addresses | admin |
| `cloud_features.admin_alerts` | on | on, off | admin |
| Repeat mail per alert | at most once an hour | code (`MAIL_EVERY_MINUTES = 60`) | via pull request |
| HTTPS probe | every minute; certificates warned under 21 days (owner, 1 December 2026; was 14) | `minimum_certificate_days` per target, 1 to 90 | operator |
| Backup / drill monitors | every 5 minutes; fresh within 26 hours / 8 days | unit | via pull request |
| NAS pool check | every 5 minutes; warning 80% used, critical 90% (P255) | `warning_percent` 50 to 95, `critical_percent` above it and at most 98, in `/etc/cloud-monitoring/storage-pools.json` | operator |
| Network check | every 2 minutes | `host_checks.network` names other targets | operator |
| Prometheus | 14 days, up to 4 GB | compose | via pull request |
| Loki | 7 days | `loki.yml` | via pull request |
| Mail check: `stuck_after_minutes` | 60 | 15 to 1440 | admin (System Manager), **Mail Check Settings**; refusals `mail_check_setting_out_of_range`, `mail_check_setting_not_a_number`; changes logged |
| Mail check: `bell_repeat_hours` | 6 | 1 to 24 | admin (System Manager), **Mail Check Settings** |

## 6. SOPs and related guides

- SOPs: [alerts and daily checks](../sop/admin-alerts-and-daily-checks.md). [Certificates:
  renewal and the expiry warning](../sop/certificate-expiry.md) (H2).
- Guides: [backups and recovery](operations-backups-and-recovery.md), [building and deploying](operations-build-and-deploy.md).
- Work items: P53, P57, P72, P80, P128, P255.
