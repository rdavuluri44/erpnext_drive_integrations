# Mail

**Planned change (owner, 4 December 2026):** every document goes as a link, whatever its size; full copies only where legally required (P17); see [files and links](files-and-links.md).

## 1. What it is for, and who uses it

Company mail runs on **Stalwart Mail Server**. People read and send it only in **Bulwark Webmail** inside the Desk
and in our phone app; both sign in through the sign-in service with a passkey. The ERP and the sign-in service send
through sender-only service accounts. Every message is kept in an archive.

| Role | Uses it for |
|:--|:--|
| Everyone with a mailbox | mail, calendar and contacts in the Desk's webmail (and in the phone app when its mail client ships, P109) |
| The archive reader (one dedicated account) | reading the mail archive, read-only, with a passkey |
| Admin | mailboxes and group membership, the sender accounts, retention, the server |

## 2. Setting it up from scratch

1. **Server.** Deploy `deployment/stacks/mail.compose.json` with Stalwart pinned by digest. Initialise it with
   `integrations/mail/stalwart_bootstrap.py --profile <private profile>`. The recovery credential, the account
   mapping and the sign-in inputs stay outside Git.
2. **Only our clients.** The bootstrap's `restrict_people` step runs at every set-up:
   - no IMAP, POP3 or ManageSieve service;
   - no SMTP except port 25, plus 465 for the sender-only service accounts on a private address;
   - people's role denied those protocols and denied making app passwords, API keys or a password.
   Set `extra_client_ids` in the private profile to accept the phone app's sign-in.
3. **Production transport:** list only ports 25 and 465 in `production_mail_ports`; the renderer refuses the
   others. Set the SMTP host name, the certificate, MX, SPF, DKIM, DMARC and PTR, and verify a real delivery
   separately.
4. **Webmail.** Build it with `tools/prepare_mail.py`. This applies our overlay to the pinned Bulwark commit, the
   locale texts and the source patches, and ships the modified source as the AGPL asks. The webmail's sign-in
   settings are rendered into the stack.
5. **Mailboxes.** For each person, set the mailbox and the native group membership deliberately. Being in the
   application group in the sign-in service does not by itself give a mailbox or send-as rights. **Who has which
   mailbox is one list** (owner, 18 December 2026, P294): the attribute `office_mailbox` on the person in the
   sign-in service (Directory, Users, the person, Attributes: `office_mailbox: <their mail login>`). The `office_mail`
   scope mapping (`deployment/scope-mappings.example.json`) returns it as the signed mailbox claim, refuses a
   signed-in person without it, and returns nothing for the anonymous evaluation the sign-in service makes at the
   discovery address, so only real refusals are logged. The ERP reads the same attribute through the sign-in
   service's API (with its issuing account, `cloud_signup_authentik`) for the Desk's "no mailbox" message and the
   phone app's `has_mailbox`; a change shows there within five minutes. SOP
   [mailboxes-and-membership](../sop/mailboxes-and-membership.md).
6. **Senders.** Run `integrations/mail/smtp_senders.py --profile <private> --output <private>`. It makes one
   service account each for the ERP and for the sign-in service: authenticate and send only, a member of the shared
   `noreply` mailbox, its app password limited to the listed source networks. In the ERP's Email Account use the
   `noreply` address, the service identity, port 465 and SSL, with no incoming mail.
7. **Retention.** Run `integrations/mail/retention.py apply` with its private profile (it restarts the server and
   verifies every setting). Run `backfill` once. Install the daily `drafts` timer. Install the `purge` timer only
   after a counting run has been reviewed.
8. **Archive reader.** Put the `archive-reader` account in the group Mail Archive Readers. It signs in with a
   passkey, to mail only.
9. **Check at the end:** sign in to webmail in the Desk; send and receive; confirm that a delete moves to Trash;
   confirm that no IMAP or submission port answers; `retention.py status` lists nothing out of place.

## 3. The workflow

1. A person opens Mail in the Desk. On a wide window it shows one left pane, with mail, calendar, contacts and
   settings in a row under the account name.
2. They attach a file from Drive with the Files picker. The picker never hands a sign-in token to Mail.
3. Every message that passes the server's SMTP stage (inbound, submitted, or sent from webmail) is copied to the
   archive.
4. **Delete** moves to Trash, and Trash never empties itself. Nobody but the admin's purge removes company mail.
5. **Drafts:** saving a draft again, or sending it, moves the replaced draft to Trash. The daily job removes unsent
   drafts that have been in Trash, and nowhere else, for a day.
6. **Notices from the ERP:** a notice still unread in the Inbox after 4 hours is mailed once from `noreply` (see
   [notifications-and-phone-alerts.md](notifications-and-phone-alerts.md)).

7. **Files go out as links (P17; built on the server 5 December 2026, off unless switched on).** A document
   mailed from the ERP's own mail dialog carries links to its PDF and its Drive-kept attachments, each with the
   line "This link is valid for 30 days, until <date>." For a mail written in a mail client, the call
   `mail_links` turns a Drive file into links for that mail's recipients; the webmail and the phone app do not
   use it yet, so the Files picker in step 2 still attaches the file itself. See
   [files-and-links.md](files-and-links.md).

**Exceptions:**
- **A full copy** of a document goes by mail only where the law requires it: to recipients outside the company,
  with a reason from the admin's list (`legal_reasons`) and a note, and it is recorded
  ([legal copy by email](../sop/legal-copy-by-email.md)).
- **After a sign-out,** Mail inside the Desk signs in again by itself; there is no "press the blue button" step
  (P139). It does so inside its own frame: the Desk and what is open in it stay (P198, 29 December 2026). If a new sign-in is needed, the Desk says
  so ([the Desk](desk-portal.md#when-a-new-sign-in-is-needed-p198-29-december-2026)); Mail's own button takes the whole window to the sign-in.
- **Reply all** names each address once and leaves out the person's own. A mail to nobody but oneself still answers oneself.
- **A person asks for a mail app on another device:** refused. Only our two clients can sign in (P18).
- **Purge:** mail older than `retention_days` is removed from every account, the archive included, and only after a
  reviewed counting run.

## 4. The rules

- **Mail only in our own clients; the server refuses other mail apps** (owner, 29 November 2026: "we dont allow
  using chat and email on other devices. its only our mobile app and desktop portal both access is controlled by
  passkeys"; decision "Mail only in our own clients", P18; register MAIL-6). Drive's own apps are not covered.
- **Company mail is kept: a journal copy, and no permanent deletion, with Stalwart Community** (24 November 2026;
  decision "Keep company mail with Stalwart Community", P69). Why: company mail must survive a user deleting it,
  and the owner chose the free edition.
- **Kept for at most seven years,** then purged everywhere (P69, `retention_days`).
- **Drafts: option A** (owner, 30 November 2026). The permanent-delete ban stays; replaced drafts move to Trash and
  are removed after a day. ~~Giving people back permanent delete (B)~~ and ~~leaving the pile-up (C)~~ were set
  aside.
- **The archive reader signs in with a passkey, to mail only** (decision "The mail archive reader signs in with a
  passkey", P69).
- **Stalwart 1.1.1 before retention** (P75): it fixes Sieve redirects that were dropped without a trace, which the
  journal relies on.
- **One sender account each for the ERP and for the sign-in service,** limited to their networks ("Sole integration
  sender", `docs/mail-smtp.md`).
- **The boot check's alert mail may connect to the mail server's private address while still checking the
  certificate** (owner, 27 November 2026; P57).
- **After a sign-out, Mail signs in again by itself inside the Desk** (owner, 1 December 2026: "mail stops here
  until i press that blue button"; P139).
- **The phone app signs in to mail through `office-mail` and keeps a refresh token** (owner "go", 6 December 2026;
  ML-2 on #225; P148; register AUTHENTIK-15). The app walks the sign-in itself, without a browser (P392); its return
  address `https://<ERP host>/mail-signed-in` stays registered at the sign-in service and is read inside the app. A
  public client with PKCE S256, so the token and revocation endpoints take the client ID alone and no secret is on
  the phone; scope `offline_access`; access token 5 minutes, refresh token 30 days,
  renewed for another 30 when used in its last 7 days. Why: short access tokens limit what a lost token can do, and
  a weekly user is not asked for a passkey every month. The `password` grant stays off. Before: the same lifetimes,
  but the refresh token was renewed only in its last hour, so in practice everyone signed in again every 30 days.
- **Mail starts its sign-in only once it is on screen** (owner "go", 5 December 2026; P180). The Desk loads Mail
  hidden for its unread number. A person with no mail session yet sees no number until they open Mail, which then
  signs in by itself, also after the Desk has been reloaded in between. Code: the webmail login page (register
  WEBMAIL-1).
- **Mail's own search stays;** the Desk has no search box (owner, 30 November 2026: "put back the apps's one
  search"; P53, P111).
- **A light JMAP mail client in the phone app** (owner, 27 November 2026; decision "Raven leaves ERPNext", P109).
  Being built.
- **Mailboxes are shared** for roles and offices (owner, 26 November 2026), and **the existing mailboxes moved from
  the old provider are personal mailboxes** (owner, 27 November 2026; decision "Moving the existing mailboxes",
  P19, paused). Being allowed into Mail does not by itself give a mailbox; membership is set by hand
  ([mailboxes-and-membership.md](../sop/mailboxes-and-membership.md)).
- **The domain move: mail only, DNS with its current provider during the move, paused until sign-up and
  enrolment are ready** (owner, 27 November 2026; P19).
- **After a person leaves, the HR Head decides who may read their mailbox** (owner, 27 December 2026; replaces ~~only the owner~~, 1 December 2026;
  the leaver SOP). It opens beside the reader's own mailbox, read only ([content privacy](content-privacy.md)).
- **Stalwart 1.2.3** (owner, 4 December 2026, P163): two high-severity flaws open to anyone on the internet are fixed
  only there. Moving from 1.1 needs one start with the role-permission update; the Exchange protocols that 1.2 adds
  stay off (people use mail only in our webmail and phone app).
- **Stalwart 1.2.4** (owner, 14 December 2026, P254: "no waiting"): two high-severity flaws in reading inbound
  report mails are fixed there. The upgrade adds two administrator permissions through one start with the
  role-permission update; people's permissions do not change. Six medium and low flaws stay open until 1.3.0.
- **Stalwart 1.3.1** (owner, 17 December 2026, P292: "ok", released in the 18 December batch): two high-severity flaws
  (reading message headers; certificate checks on outgoing mail for some MTA-STS domains) and every medium and low
  flaw open at 1.2.4 are fixed there. One start with the role-permission update adds booking, poll and video
  permissions; their public pages are not reachable through our addresses, and people's mail use does not change.
- **Stalwart 1.3.2** (owner, 21 December 2026, P361: "go" to prepare and test it on the test site; production is the
  owner's separate decision): one high-severity flaw (dynamically registered OAuth clients getting full access through
  the device grant; those endpoints are not reachable from the internet through our addresses) and four medium ones
  (app passwords made for another account, two Sieve limits, JMAP creation references) are fixed there. No permission
  changes; people's mail use does not change.
- **No password from the internet** (P168; owner, 4 December 2026, "include 245"): the mail server accepts a
  password only over the private network. People and our apps sign in with tokens and are not affected; the
  administrator's way in stays on the private entry point.

- **Start-up order** (P57; owner, 5 December 2026): the mail server reads its sign-in provider's metadata once, at
  start. After a host restart it waits up to five minutes (`MAIL_SIGNIN_WAIT_SECONDS`) for the sign-in service, then
  starts anyway so mail keeps arriving, and restarts itself once the sign-in service answers. Mail can therefore be up
  to five minutes late after a restart while sign-in is down; senders retry.
- **Webmail in the Desk** (P180): a mail page that the Desk loads hidden (for the unread number) starts no sign-in;
  opening Mail reloads it and that page signs in, in its own frame with `prompt=none` (P198; overlay `lib/cloud-frame-sign-in.ts`, the login page and
  `auth/callback`). `login_required` leads back to the sign-in page and is told to the Desk.
- **When the Desk leaves by itself** (P198, 29 December 2026): the Desk says `keep`, the composer saves its draft at once and Mail answers `kept`
  (`keepDrafts` in `lib/cloud-session.ts`); the same before Mail leaves because of a sign-out in another window. Mail also tells the Desk which account
  it is signed in as (`ready`, `account`: the login the mail server confirmed, not a sender address, and nothing for an added account). See `desk-portal.md`, "When the Desk leaves although nobody clicked".
- **Webmail version** (P163): Bulwark 1.22.1 with our overlay; upstream's own guard replaced our sign-in loop guard.

- **Links, not copies** (P17; owner, 4 December 2026; server side built 5 December 2026): every document goes as
  a link whatever its size; ~~only attachments over 200 KB~~ (24 November, replaced). Built: the ERP's mail dialog
  (site config `cloud_features.erp_mail_links`, off unless switched on) and the call `mail_links` for mail
  clients. Not built: the webmail's and the phone app's screens, refusing attachments on the mail server, and
  incoming attachments through Paperless. The mail archive keeps the untouched original.
- **A link to a file-sharing service becomes a request to its sender to upload the file to us** (P397; owner,
  26 December 2026; built, on no server yet). The mail server's script puts a copy of such a mail into a mailbox of the
  ERP, after the archive's copy. The webmail shows beside the mail whether the sender was asked. Set-up, rules and
  limits: [file requests](file-requests.md).

- **A mailbox opens only when the HR Head approved it for that person** (27 December 2026; before: the owner) (built 27 December 2026, not released): with the owner's setting
  `mailbox_approval` at `on`, a mailbox typed in the sign-in service is refused until then; at `watch`, the default, the HR Head is told. Nobody opens mail as somebody else ([content privacy](content-privacy.md)).

## 5. In the code

| Part | Where |
|:--|:--|
| Server set-up and the people's restrictions | `integrations/mail/stalwart_bootstrap.py` (`restrict_people`) |
| Sender accounts | `integrations/mail/smtp_senders.py` |
| Retention | `integrations/mail/retention.py` (`apply`, `status`, `backfill`, `purge [--apply]`, `drafts [--apply]`, `rollback`) |
| Webmail build | `tools/prepare_mail.py`, `integrations/mail/overlay/`, `locale-overrides.json`, `source-patches.json`, `upstream.json` |
| Port guard | `tools/prepare_runtime.py` (`check_mail_port`) |
| ERP mailbox administration | `erpnext_drive_integrations/cloud_integrations/` |
| Files as links in mail (P17) | `erpnext_drive_integrations/file_links/mail_links.py`, `erp_mail.py`, `mail_rules.py`; calls `file_links.api.mail_links`, `mail_full_copy` |
| Tests | `tests/test_mail_retention.py`, `tests/test_mail_clients_only.py`, `tests/test_rebuild_templates.py`, `tests/test_mail_erp_links.py` |
| File requests (P397) | `integrations/mail/file_mail.py` (`apply`, `status`, `rollback`, `history`), `overlay/components/cloud-file-request.tsx`; ERP side in [file requests](file-requests.md) |
| Upstream register | MAIL-1 to MAIL-10, WEBMAIL-1 to WEBMAIL-5 |

**Settings** (private profile unless noted):

| Setting | Default | Notes |
|:--|:--|:--|
| `retention_days` | 7 years | the purge cut-off |
| `draft_grace_hours` | 24 | how long an unsent draft stays in Trash |
| `extra_client_ids` | none | the phone app's sign-in client |
| `office-mail` token validity (sign-in service; test: `access_token_minutes`, `refresh_token_days`, `refresh_renew_days` in the test clients' profile) | 5 minutes, 30 days, 7 days | ranges 1-60 minutes, 1-90 days, 0-29 days (below the refresh days); production set by hand ([mail-in-the-phone-app.md](../sop/mail-in-the-phone-app.md)) |
| `production_mail_ports` | none | only 25 and 465 are accepted |
| Sender `allowed_networks` | required, not empty | per sender account |
| `mail_files` | none | the filter for files in mails ([files in mails](files-in-mail.md)) |
| `file_requests`: `mailbox`, `credential_file`, `slip_key_file`, `reader_networks` | none | where the ERP finds mails with file links ([file requests](file-requests.md)) |
| `cloud_features.erp_mail_links` (ERP site config) | off | every file in the ERP's own mails goes as a link ([files and links](files-and-links.md), section 8) |
| `mail_recipients_max`, `mail_files_max`, `erp_report_in_text`, `erp_mail_waiting_alert_minutes`, `company_mail_domains`, `legal_reasons` (File Link Settings, admin) | 20, 10, 1, 60, empty, empty | ranges in [files-and-links.md](files-and-links.md) |

## 6. SOPs and related guides

- SOPs: [mailboxes-and-membership.md](../sop/mailboxes-and-membership.md) (who uses which mailbox, send-as),
  [mail-sender-accounts.md](../sop/mail-sender-accounts.md), [mail-server-restart.md](../sop/mail-server-restart.md),
  [mail-archive-access.md](../sop/mail-archive-access.md), [mail-retention-and-purge.md](../sop/mail-retention-and-purge.md),
  [mail-domain-cutover.md](../sop/mail-domain-cutover.md), [legal-copy-by-email.md](../sop/legal-copy-by-email.md),
  [erp-attachments-and-mail-links.md](../sop/erp-attachments-and-mail-links.md), [invite-a-user.md](../sop/invite-a-user.md) (no password,
  app password or API key on a mailbox), [leaver-offboarding.md](../sop/leaver-offboarding.md) (step 5, mail; only
  the owner opens a leaver's mail), [mail-in-the-phone-app.md](../sop/mail-in-the-phone-app.md) (the app's
  return address, tokens and alerts).
- Notes: `docs/mail-smtp.md`.
- Guides: [notifications-and-phone-alerts.md](notifications-and-phone-alerts.md),
  [drive-and-work-photos.md](drive-and-work-photos.md).
- Work items: P18, P57, P69, P75, P109, P139, P148.
