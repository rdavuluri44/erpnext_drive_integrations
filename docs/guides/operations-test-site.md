# The permanent test site and its one-way refresh

The test site is a permanent part of the system: every change is deployed there and validated before production.
It holds a scrambled copy of production data that flows one way only, from production to test.

## 1. What it is for, and who uses it

- **Developer or operator:** deploys a branch and validates it there.
- **Testers:** the people the owner adds to the sign-in group "Testers"; only they can open the test site.
- **Owner or a System Manager on test:** starts a data refresh, rarely.
- **Operator:** builds and maintains the test host.

## 2. Setting it up from scratch

Follow `docs/test-rebuild-runbook.md` for the commands. In order:

1. **A separate Docker and Coolify host** (today a VM on the home server), administered over the private network, with
   room for the images, the four live stores, one snapshot and a rollback copy. Forced Docker cleanup off.
2. **Its own subnet and host names**, starting with `test.` or `test-` (the renderer refuses anything else); never
   point a test URL, queue, worker or store at production.
3. **Publishing without a fixed public address:** the public test names resolve to production, whose proxy ends TLS
   and relays each request to the test host over the private network (`tools/prepare_test_relay.py`,
   `tools/coolify_proxy_hosts.py`; HTTP/3 off with `tools/coolify_proxy_http3.py`). The relayed names get their own
   certificates through the TLS-ALPN resolver (`tools/coolify_proxy_tls_resolver.py`).
4. **Sign-in:** test clients in the existing sign-in service (`integrations/authentik/configure_test_clients.py`),
   bound to the group "Testers" only; the private sign-in bridge and its forwarded-header trust
   (`tools/prepare_auth_bridge.py`, `tools/sso_proxy_trust.py`).
5. **Build and register** from the selected commit as in [building and deploying](operations-build-and-deploy.md).
6. **First ERP site:** business scheduler and queues stay off during the first bootstrap; report queues start only
   after the quarantine is verified.
7. **Quarantine and egress:** `tools/prepare_test_profiles.py`, then `tools/test_egress.py` before any business job
   runs (only the workspace subnet and the sign-in server on HTTPS; no test mail ports published). With
   `test_push.enabled` in the test profile (off by default; P289, owner, 17 December 2026) it also allows HTTPS to
   Google's two push hosts (`oauth2.googleapis.com`, `fcm.googleapis.com`), so the test ERP can ring the test phones;
   their addresses change, so a timer runs the tool again every five minutes (`cloud-test-egress.timer`; Google moved an address within the hour on 17 December 2026), and each run removes
   its earlier staging chains. The push key itself is the site setting `mobile_push_fcm_key_file`, a file readable
   only by the ERP's user, never in the repository.
8. **Refresh:** install the exporter on production (`tools/export_snapshot.py`, forced SSH command and source
   address) and the worker on test (`tools/test_refresh_worker.py`); after a verified first restore, activate the
   refresh with `tools/activate_test_refresh.py`.
9. **Optional real form mails from test:** `test_form_smtp` with a dedicated sending account.
10. **VM guests on the NAS hand freed space back every night** (P255): install
    `deployment/vm-guest/fstrim.timer.d/daily-before-snapshots.conf` as
    `/etc/systemd/system/fstrim.timer.d/daily-before-snapshots.conf` in every VM guest (the test VM and the other
    VMs on the NAS), then `systemctl daemon-reload && systemctl restart fstrim.timer`. `systemctl list-timers
    fstrim.timer` then shows the next run at 01:30. The guest disks must show discard (`lsblk --discard`: a
    non-zero `DISC-GRAN`). Install the NAS pool-space check as well ([monitoring](operations-monitoring-and-alerts.md)).
11. **Check at the end:** the TEST SITE marker shows in every app; a tester can sign in; `tools/verify_test_queues.py`,
    `tools/verify_test_collaboration.py` and `tools/verify_test_processing.py` pass.

## 3. The workflow

**Testing a change:**
1. Deploy the branch's pushed commit (never uncommitted work), from a runtime rendered for test.
2. Validate the change and the integrations it touches; record the commit, results and limits in the pull request.
3. When the pull request closes without merging, GitHub Actions restores the approved `main` build on test, if that
   pull request's head is still what is deployed. Test data stays.

**Refreshing data** (button "Refresh data" on the test Desk):
1. Production copies files while it runs, then only the changes during a short pause (about 45 seconds); dumps are
   compressed after it resumes.
2. The copy is scrambled on production before anything leaves it.
3. The test worker validates the archive, restores it and quarantines outbound mail, webhooks, schedulers, API keys,
   sessions and provider credentials.
4. The page shows progress and the time of the last successful refresh.

**Exceptions:**
- **Someone entered real data on test:** it is overwritten at the next refresh and never flows back.
- **Mail on test is empty:** by design, mail is never exported.
- **The NAS pool fills up and the test VM is paused** (15 December 2026): free space on the NAS (old snapshots
  first), then resume the VMs. The pool-space alert from the test VM cannot arrive while the test VM is paused;
  TrueNAS's own capacity mail to its admin user is the backup.
- **A refresh or restore fails:** the worker refuses to touch services; read its status, fix the cause in the
  repository, run it again.

## 4. The rules (logic)

- **The test site is permanent; an unavailable or failing test site blocks production.** Owner (`AGENTS.md`,
  mandatory policy).
- **Data flows one way, production to test; never restore test data into production.** Owner (`AGENTS.md`).
- **Test runs in a VM on the home server behind the production proxy.** Decision log, 18 November 2026, "Test site on
  a home server behind the production proxy": no extra hosting cost; plain pass-through by name failed in browsers.
- **The test VM has its own Coolify, never shared with production's,** installed in the VM, not as a TrueNAS app.
  Owner, 16 November 2026 (same decision-log entry): one controller per tier, so a test action can never reach
  production, and TrueNAS's own app management is not bypassed.
- **Forwarded headers are trusted on the sign-in host's private entry point only, and only from the test VM.**
  Decision log, 18 November 2026, "Forwarded headers are trusted on the SSO host's private entry point from the test
  VM only": the test site's sign-in passes through the production proxy, and nothing else may claim a forwarded
  address. No manual step; the proxy settings come from the repository.
- **A data refresh runs only between 8 pm and 8 am, and only if it can finish by 8 am** (decided, not built, P51).
  Decision log, 19 November 2026, "A data refresh runs between 8 pm and 8 am …" (owner): a refresh loads production
  and must never run into working hours. Until built, the owner presses it in the evening.
- **Scrambled ("crippled") data: the last 60 days only, every personal detail replaced irreversibly, documents as
  placeholders, no mail, outbound mail, WhatsApp and payments off; testers keep only their login identity.** Decision
  log, 19 November 2026, "Test refresh: separate code and data buttons; crippled 60-day data": code a developer
  deploys can read everything on test, so test holds no real personal data.
- ~~**Two buttons: "Refresh code" and "Refresh data".**~~ Replaced (decision log, "Keep only data refresh on the test
  Desk (P71)"): GitHub Actions restores the code baseline when an unmerged test pull request closes; only "Refresh
  data" stays.
- **The code reset comes from trusted pull-request closure events only.** Decision log, "Forward the test reset from
  trusted pull-request closure events (P71)": the private workflow never checks out a pull request.
- **Access through one flat group, "Testers".** Decision log, 19 November 2026: inherited groups made everyone a
  tester by default.
- **A TEST SITE marker in every app.** Decision log, 18 November 2026: the owner entered real rows on test by mistake.
- **Production and test have separate asset sets.** Decision log (owner, 21 November 2026): a change to test's look
  must never change production.
- **A short production pause for refreshes.** Decision log, 18 November 2026: the export once exceeded its
  100-second consistency limit.
- **The VM guests run TRIM daily at 01:30, before TrueNAS's 02:00 nightly snapshots.** Decision log, 15 December
  2026, "NAS pool space in the alert inbox, and daily TRIM in the VMs (P255)": Ubuntu's weekly run at a random time
  let snapshots keep blocks the guest had already deleted, and the VM pool filled up. Replaces Ubuntu's default
  weekly `fstrim.timer`.
- **Contributors get their own deploy-only key, never the owner's key.** Decision log, "Contributor access to the
  test site: own key, deploy-only, never the owner's key" (P54, P67). Until it exists, a maintainer reviews and
  installs the branch. The deploy button for the developer group (P54) is blocked.

## 5. In the code

| Part | Where |
|:--|:--|
| Export, scramble, archive | `tools/export_snapshot.py` (no restore path), `tools/cripple_snapshot.py`, `tools/snapshot_archive.py`, `tools/rehearse_cripple.py` |
| Restore and worker | `tools/test_refresh_worker.py`, `tools/restore_test_data.py`, `tools/activate_test_refresh.py`, `tools/rehearse_empty_test.py` |
| Desk button | `erpnext_drive_integrations/portal/test_refresh.py`, `public/test-refresh.*` |
| Isolation | `tools/test_egress.py`, `tools/prepare_test_profiles.py`, `tools/test_host_aliases.py` |
| Code reset | `.github/workflows/test-pr-close.yml` |
| VM guest TRIM | `deployment/vm-guest/fstrim.timer.d/daily-before-snapshots.conf` (a drop-in for the distribution's `fstrim.timer`) |
| Checks | `tools/verify_test_queues.py`, `tools/verify_test_collaboration.py`, `tools/verify_test_processing.py`; tests in `docs/modules/test-refresh.md` |

**Settings:**

| Setting | Where | Default | Who changes it |
|:--|:--|:--|:--|
| `cripple.enabled`, `cripple.days` | production exporter profile | on, 60 days | owner's decision |
| `cripple.keep_accounts` | production exporter profile | the members of "Testers" | owner adds testers |
| `require_cripple` | production exporter profile | true (refuses an uncrippled export) | never off |
| `require_crippled` | test worker profile | true (refuses an uncrippled snapshot) | never off |
| `audit_mail_domains` | test worker profile | none | operator |
| `cloud_test_copy`, `cloud_test_refresh_enabled`, `cloud_test_refresh_users` | test site config | off until activated | operator |
| `erp_site_settings` (portal look on test only, allow list) | test profile | none | operator |
| `test_form_smtp` | test profile | off (form links go to the sender's bell) | owner's decision (P38) |

## 6. SOPs and related guides

- SOPs: [test-site deployment](../sop/test-site-deployment.md) (G8), [the test data refresh](../sop/test-data-refresh.md)
  (G9). Still without an SOP: the clean-up of throwaway servers (H6). The commands are in
  `docs/test-rebuild-runbook.md` and `docs/modules/test-refresh.md`.
- Guides: [building and deploying](operations-build-and-deploy.md), [release and promotion](operations-release-and-promotion.md).
- Work items: P38, P54, P63, P65, P67, P71, P255.

## The one mail a test copy may send for the link page (owner, 6 December 2026)

A test copy mutes all mail. Two kinds go out all the same, both through the dedicated test account
(`cloud_test_form_smtp`) and marked "[TEST]": the onboarding forms (P38), and the one-time code of our own link
page (P182). The code goes only to the addresses in the site setting `cloud_test_mail_to` (a list in the test
profile's site settings; empty by default). To try a sensitive file's code on the test site, put the tester's own
address on that list, make the link for that address, and take the address off again afterwards. Code:
`file_links/service.py` (`_mail_code`); refusal `mail_failed` for every other address.

