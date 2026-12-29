# Mail (Stalwart and Bulwark Webmail) (`mail`)

Bulwark Webmail overlay (SSO login, Drive picker, policy), Stalwart bootstrap and SMTP sender definitions, mail build preparation, and the ERP mailbox administration DocType and access report.

## Purpose

Single sign-on webmail with Drive attachments: a source overlay for Bulwark Webmail (SSO callback, session guard, Drive picker, policy), Stalwart bootstrap and SMTP sender definitions, and ERP-side mailbox administration with an access matrix report.

## Contents

- `integrations/mail/**`
- `erpnext_drive_integrations/cloud_integrations/**`
- `deployment/stacks/mail.compose.json`
- `tools/prepare_mail.py`
- `tools/refresh_webmail_overlay_base.py`

## Requirements

Modules: `authentik-identity`, `drive`.

Stalwart Mail Server and Bulwark Webmail at the commit in `integrations/mail/upstream.json`; authentik OIDC client for webmail; module `drive` for the picker.

## Reuse

Run `tools/prepare_mail.py` to apply the overlay to the pinned Bulwark commit and build it; the modified source is shipped with the build as the AGPL requires. The overlay replaces whole upstream files, so `overlay_base` in `upstream.json` records the upstream checksum of each file it replaces at that commit: the build stops when the clone differs, and the tests fail when the commit changes without it (P91). To move to a new Bulwark commit, run `tools/refresh_webmail_overlay_base.py --checkout <clone at the new commit>`: it lists the files to merge (old upstream, new upstream, ours); after merging, run it again with `--write` (register entries WEBMAIL-1 to -3 in `docs/upstream-customizations.md`). The ERP mailbox administration DocType can be reused without the webmail overlay.

## Inside the Desk

When the webmail is shown inside the Desk, our component `components/cloud-session-guard.tsx`:

- **Wide windows (1024 px and over):** one left pane. Mail, calendar, contacts and settings sit as a row beneath the account name, and the account menu opens below that row. Upstream's "add an application" button is hidden.
- **Narrower windows:** the webmail keeps its own compact or phone layout. Widening the window again restores the single pane.
- **Search:** Mail's own search box, its filters and the "/" shortcut work as upstream draws them (owner, 30 November 2026: "put back the apps's one search"; the Desk has no search box any more).
  - Mail tells the Desk `ready` when it loads and again after it signs in.
- **Mailboxes as tabs (P369):** `components/cloud-mailbox-tabs.tsx` answers the Desk's messages (described in [desk-portal.md](../../docs/guides/desk-portal.md), "Tabs in the business system, Chat and Mail") with the list of mailboxes, their names and the unread number of each inbox.
  - The folder pane then shows the mailbox of the open tab alone. The page is not loaded again, and a mail being written stays open with its sender.
  - A tab is: the own mailbox, every shared (group) mailbox, also one with read rights only, and that of somebody who has left. Another person's own mailbox that is open for an emergency is no tab; it stays under "Shared" of the own mailbox.
  - A mailbox taken away leaves the list within about 20 seconds; one given comes within about a minute, without a new sign-in.
  - Unsaved work in the calendar or contacts: the webmail asks its own question first. Who stays is told to the Desk as the old mailbox with the new round.

The register entry WEBMAIL-1 in `docs/upstream-customizations.md` lists what upstream code this relies on; WEBMAIL-8 does so for the tabs.

## Configuration

`mailbox_access.py` gives a person's account a second mailbox as the HR Head decided, and takes it away (profile and steps: [content privacy](../../docs/guides/content-privacy.md), section 2).

Webmail OIDC settings are rendered by the runtime renderer into the mail stack; Stalwart is initialised with `integrations/mail/stalwart_bootstrap.py`. Credentials stay in Stalwart's native store.

## Virus scanning (P273)

The set-up (`stalwart_bootstrap.py`, `virus_scan_filter`) hands every message arriving over SMTP to the shared
scanner's mail filter; an infected message is refused, and while the scanner is down mail is deferred (profile
`virus_scan`: `host`, `port`, `when_down` `tempfail` or `accept`, or `enabled` false). Guide
[Virus scanning](../../docs/guides/virus-scanning.md); register MAIL-9.

## Mails with file links for the ERP (P397)

`integrations/mail/file_mail.py` adds a second system Sieve script, included at the end of the retention journal. A mail
from outside with a link to a file-sharing service is copied to one mailbox that only the ERP reads, with a slip saying
what the server itself found out about it. `apply` and `rollback` restart the mail server. Mail retention must be in place
first. The webmail's part is `overlay/components/cloud-file-request.tsx`. Set-up and rules:
[file requests](../../docs/guides/file-requests.md).

## Mail retention (P69)

Company mail is kept and users cannot delete it for good. This uses Stalwart Community only; the
Enterprise "deleted items" archive is not used. `integrations/mail/retention.py` runs on the mail host
with a private profile and does the following:

- **Journal copy:** a system Sieve script copies every message that passes the SMTP DATA stage to an
  archive account. That covers inbound mail, authenticated submission and webmail (JMAP) submission.
  The archive account has no sign-in and may only receive mail.
- **No permanent deletion:** the built-in User and Group roles lose IMAP `EXPUNGE`/`DELETE`, JMAP
  destroy and POP3 `DELE`, and Trash and Junk are no longer emptied automatically. A delete only moves
  mail to Trash. The administrator role is unchanged, because the purge needs it.
- **Read access:** one reader account gets read-only access to the archive Inbox. Its sign-ins
  (`auth.success` with the account name) are the access log. The log tracer is moved to
  `/var/lib/stalwart/logs/` on the data volume, as plain text, so the log is kept and backed up. The
  default `/var/log/stalwart/` does not exist in the image, so nothing was logged before.
- **Restart:** Stalwart applies a changed DATA stage and tracer only after a restart. `apply`
  restarts the container and then verifies every setting.
- **Backfill:** `backfill` copies mail received before the journal started into the archive once
  (resumable and idempotent).
- **Purge:** `purge` counts mail older than `retention_days` (default seven years) in every account,
  the archive included. `purge --apply` removes it; see `deployment/mail-retention-purge.*.example`
  for a daily timer, to be enabled only after a counting run has been reviewed.
- **Drafts:** `drafts` counts unsent drafts (keyword `$draft`, in Trash and no other folder,
  saved more than `draft_grace_hours` ago, default 24) in every account but the archive.
  `drafts --apply` removes them; `deployment/mail-retention-drafts.*.example` runs it daily.
  Webmail saves each version of a draft as a new message and moves the replaced one to Trash
  (below). These versions never passed SMTP, so the journal holds no copy and they are not
  company mail. A person who moves an unfinished draft to Trash has a day to restore it.
- **Status:** `status` lists any setting that is not in place and the stored sizes in bytes.
- **Rollback:** `apply` writes the settings it replaces to a receipt first; `rollback` restores them
  and switches the journal off. It keeps the archive, its mail and the reader's access.

Webmail matches the policy:

- `tools/prepare_runtime.py` locks the delete action to "move to Trash" and hides the Enterprise-only
  "Recover deleted items" page.
- `tools/prepare_mail.py` replaces the English texts that promise a permanent delete with
  `integrations/mail/locale-overrides.json`. It changes only those texts in place and fails the build
  if upstream changed one of them.
- `tools/prepare_mail.py` also applies `integrations/mail/source-patches.json` to the JMAP client.
  When a draft is saved again or sent, the replaced draft moves to Trash instead of being
  destroyed: the server refuses the destroy, and without this every version stayed in Drafts. Each
  replaced snippet must occur exactly once upstream, or the build fails (register WEBMAIL-4).

**Only our own clients (P18).** People use mail only in the webmail and in our phone app, signed in through the sign-in service. The set-up enforces this at every run (`restrict_people`):

- no IMAP, POP3 or ManageSieve service, and no SMTP except port 25 (and 465 for the sender-only service accounts);
- the built-in User role, which people hold, is denied those protocols and the making of app passwords, API keys or a password (added to its denials, next to mail retention's);
- people's accounts hold none.

`extra_client_ids` in the private profile accepts further clients' sign-ins next to the webmail's (`client_id`). The phone app needs none: it signs in through the webmail's own client (below). The renderer refuses to publish the other mail apps' ports. The webmail hides its "Security" settings page. Register entry MAIL-6.

## The phone app (P148, P149; owner, 1 December 2026)

The app has a small JMAP client of its own (no library). What the server side gives it:

- **Sign-in:** the app signs in through the same sign-in client as the webmail (`office-mail`), because the mail
  server accepts one issuer (`lenientIssuerMatch: False`). The app walks the sign-in itself, without a browser, and
  reads its return inside the app (P392). The return address `https://<ERP host>/mail-signed-in` stays registered at
  the sign-in service; no link opens the app for it.
  The path is outside `/app` because Frappe redirects `/app/*` to `/desk/*` with the query. Opened in a browser,
  the ERP shows a static "Open the app" page that removes the sign-in answer from
  the address bar; the page needs no sign-in, so the answer never travels to the sign-in gate. Scopes
  `openid email profile offline_access office_mail`; no `password` grant on any client.
  - **Tokens (ML-2; owner, 6 December 2026):** `office-mail` is a public client, so the app uses the sign-in
    service's token and revocation endpoints (`/application/o/token/`, `/application/o/revoke/`) with its client ID
    alone, no secret; only the authorize request is limited by the proxy (PKCE S256). An access token lasts 5
    minutes (the mail server accepts it until it ends, so it stays short) and the app renews it with its refresh
    token, which lasts 30 days. A refresh in a refresh token's last 7 days gives a new one for another 30 days and
    revokes the old (authentik's refresh token threshold), so a person who opens mail at least weekly stays signed
    in, and one away for 30 days signs in again with a passkey. The webmail shares these values. The mail server
    is unchanged: the app's tokens have the same issuer and audience (`office-mail`) as the webmail's.
  - **PKCE is the app's to send:** the pinned sign-in service (2026.8.7) checks a `code_challenge` when one is sent
    but has no setting that requires it for a public client (checked on the test sign-in service, 1 December 2026).
    The app always sends S256; a request without it is not refused by the server.
  - On the test site, the test sign-in service's set-up adds the same path to the test mail client: `app_return_host`
    (the test ERP's https address) in the private profile of `integrations/authentik/configure_test_clients.py`
    (which also sets the token lifetimes from `access_token_minutes`, `refresh_token_days`, `refresh_renew_days`:
    defaults 5, 30, 7; ranges 1-60 minutes, 1-90 days, 0-29 days and below the refresh token's days), or,
    for an isolated test sign-in service, its private set-up in the operations repository. On production the
    path is added by hand: SOP [mail in the phone app](../../docs/sop/mail-in-the-phone-app.md).
- **The mail address** for the app (the JMAP session `https://<mail host>/jmap/session`) goes only into the
  app's private build settings, never into this repository. Not `/.well-known/jmap`: that address answers with a
  redirect (307) to the session, and the app follows no redirect.
- **Mailboxes are shared** in the present setup (owner, 26 November 2026): a person reaches one or more mailboxes,
  which may be group accounts. The JMAP session lists every account the person reaches; the app shows each.
- **Limits** are the mail server's, read from the JMAP session as the webmail reads them: `maxSizeUpload` (core) and
  `maxSizeAttachmentsPerEmail` (mail). On the test server both are 50 000 000 bytes (Stalwart's defaults, read on
  1 December 2026). "Save to phone" for attachments is an admin setting of the app (P141, default off).
- **Delete** moves mail to Trash, and a replaced draft is moved to Trash; nothing is destroyed (mail retention above).
  The app does the same.
- **Alerts (P149):** the mail server posts two events to the ERP as a signed webhook (register MAIL-8): new mail from
  outside (`message-ingest.ham`) and changed mail (`jmap.method-call` with `Email/set`, for example read in the
  webmail). The ERP sends the phones of everyone who reaches the mailbox the kind `mail` or `read`, the mailbox's
  JMAP account ID as the mark and the sound; nothing else: no sender, no subject, no text
  (`erpnext_drive_integrations/notifications/mail.py`).
  - A change names the account that made it, not the mailbox it changed (seen on the test server), so a `read`
    goes to every mailbox the caller reaches: its own and its groups, but only groups with at most "Refresh shared
    mailboxes with at most" members, so a department-wide list does not wake every phone. A `read` goes at normal
    priority (it shows nothing on the phone).
  - Mail between colleagues sent from the webmail is new mail for the recipient too (seen on test).
  - Alerts of one kind replace each other on a sleeping phone (one collapse key per kind), so **the app refreshes
    every mail account on any `mail` or `read` alert**, not only the one in the mark.
  - The phone then asks the mail server what is new, as the signed-in person.

### Setting up the alerts (test first, then production)

The steps, the key change and the checks are in the SOP [mail in the phone app](../../docs/sop/mail-in-the-phone-app.md).
In short:

1. A key file of at least 32 random characters on the mail host and the same on the ERP host (0600, outside
   anything backed up or copied to test).
2. Mail profile (`stalwart_bootstrap.py`): `alerts` with `url` (exactly
   `https://<ERP host>/api/method/erpnext_drive_integrations.notifications.mail.stalwart_events`), `site` (sent as
   `X-Frappe-Site-Name`), `signature_key_file`, `reader_file`, and optionally `reader_networks`. The set-up makes the
   ERP's account-listing login itself (a custom role with only `authenticate`, `sysAccountGet`, `sysMailingListGet` and `sysDomainGet`, and one app
   password written to `reader_file`), keeps exactly one webhook (marked `X-Cloud-Webhook: mail-alerts`; copies,
   for example from a test refresh, are removed), sends the key's fingerprint as `X-Cloud-Key-Id`, and restarts the
   mail server when either changed: a webhook made through the API delivers nothing until the server restarts
   (seen on the test server). On test the reader keeps its login when the set-up clears every other account's.
3. **The way in to the ERP:** the method is served only on the production proxy's private entry point
   (`deployment/config/proxy/cloud-alert-report.yaml`, router `mail-alert-webhook`, POST only, identity headers
   removed), never on the public gate. The mail server must reach it there: its container resolves the ERP host
   name to the proxy's private address (an extra host entry in the mail stack's private profile). On the test site
   the same router is limited to the private networks (`private-admin`), so the mail container's network must be in
   `admin_networks`. This is checked in the test round, not by the unit tests.
4. ERP site config: `cloud_mail_alerts` with `signature_key_file` (and, while a key is being changed,
   `previous_signature_key_file`), `jmap_url` (the mail server's address as the ERP reaches it) and
   `account_reader_file` (the copy of `reader_file`); and, when people's mail logins are not their own addresses,
   `cloud_mail_logins` ({ERP user: mail login}, the same table as the sign-in service's mail scope; only enabled
   system users count).

Admin settings (Notification Service Settings), with defaults and limits:

| Setting | Default | Limits |
| --- | --- | --- |
| Alert phones about new mail | on | |
| Silent outside the day window | on | |
| Refresh counts at most every (seconds), per mailbox | 30 | 10 to 600 |
| Sound for new mail at most every (seconds), per mailbox | 60 | 0 to 900 (0: every alert may sound) |
| Ignore mail-server events older than (seconds) | 360 | 60 to 3600 (above the mail server's 300-second retry) |
| Keep the list of who reaches which mailbox (seconds) | 600 | 60 to 3600 |
| Refresh shared mailboxes with at most (members) | 50 | 2 to 500 |

A blank number is stored as 0 by Frappe and then means the default; the migrate writes the defaults once
(`notifications/patches/mail_alert_defaults.py`).

`cloud_features: {"mail_alerts": false}` switches it off for the site; the method then answers `ignored` and sends
nothing. Wrong signatures are counted, and five within ten minutes open an alert in the admin inbox (at most once an
hour).

## Drafts and Sent in every shared mailbox

The apps look for these two folders by their role. The mail server makes them itself when a mailbox without folders is
first opened or gets a mail, but not again when one is missing later. `shared_folders.py check` lists the shared mailboxes
without one and writes nothing; `shared_folders.py make` makes them. Run `check` on the test site first.

## Tests

- `tests/test_rebuild_templates.py`
- `tests/test_mail_files_filter.py`, `tests/test_mail_files_setup.py` (the filter for files in mails, P17: [guide](../../docs/guides/files-in-mail.md))
- `tests/test_mail_retention.py` (retention tool against a fake server, webmail texts and policy)
- `tests/test_mail_clients_only.py`
- `tests/test_mail_alerts.py` (the alert webhook's set-up; the alerts themselves are the notification service's)
- `tests/test_signin_clients.py` (the mail sign-in client, also for the phone app)

Run all suites offline with `python tools/run_unit_tests.py` in the matching ERP Python environment.

## Licenses

- Bulwark Webmail — AGPL-3.0-only (see integrations/mail/LICENSE.upstream and NOTICE.upstream) — https://github.com/bulwarkmail/webmail
- Stalwart Mail Server — AGPL-3.0 (or commercial SEL) — https://github.com/stalwartlabs/stalwart

Upstream licenses are as published by each project; verify them at the pinned version before redistributing (LICENSES.md). This module's own code: AGPL-3.0-or-later (`LICENSE`; owner, 19 November 2026).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).

Test-site marker: on hostnames starting with `test.` or `test-` (enforced by the renderer) this module shows the shared TEST SITE marker, a 3px striped top line with a small tab, top window only, no layout space. Mail: `components/cloud-test-marker.tsx` in the main layout (image rebuild needed).
