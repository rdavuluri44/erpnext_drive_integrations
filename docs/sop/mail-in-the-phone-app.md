# Mail in the phone app: sign-in return link, alerts, and changing the alert key

**Status:** draft, applies when built (P148, P149) · **Owner of this SOP:** operator · **Last reviewed:** 6 December 2026

## Purpose
The phone app signs in to mail through the webmail's sign-in client and gets "New mail" alerts without content. Three
things depend on a person: the return link on production's sign-in client (made by hand, because production's
sign-in service is not rebuilt from the repository), the alert key on both servers, and the check that alerts arrive.
If the return link is missing nobody can sign in to mail in the app; if the keys differ, no alert arrives and the
admin inbox says so.

## Shared mailboxes
- **There is no personal mailbox** in the present setup (owner, 26 November 2026): mailboxes are shared, and a
  person reaches one or more of them through their mail login and its group memberships.
- **The app lists every mailbox the person reaches** (its JMAP session names each one) and shows each.
- **Alerts go to everyone who reaches a mailbox**: new mail in a shared mailbox alerts every member's phone, without
  sender, subject or text; reading or moving mail there quietly refreshes the members' counts (groups of at most
  the "Refresh shared mailboxes with at most" setting, default 50).
- **Who is added to or removed from a shared mailbox:** only the **admin**, in the mail server's admin (group
  membership of the person's mail login), and, where the person's login is not their own address, the private
  `cloud_mail_logins` table and the sign-in service's mail scope. A joiner is added as part of the joiner SOP (A7,
  "Joiner access app by app"; shared mailbox membership is D2); a leaver is removed in
  [leaver offboarding](leaver-offboarding.md) step 5. The alerts follow within the "Keep the list of who reaches
  which mailbox" time (default 10 minutes): a leaver's phone stops getting alerts then, and a disabled ERP user
  gets none at once.

## Who
- **Operator:** the sign-in client, the key files, the mail and ERP settings, the checks.
- **Owner:** gives the "go" for the production steps, with the release batch.
- **Admin:** reads the admin inbox alert "Mail alerts: webhook calls with a wrong signature" and calls the operator.

## When
- **Set-up:** test site first, then production with the release batch that carries P148 and P149.
- **Changing the key:** after a suspected leak, when an operator with access leaves, and once a year.
- **After a restore or a test refresh:** check the alerts again (the set-up removes any copied webhook).

## Steps
### A. The return link (production, by hand, with the batch)
1. In the sign-in service's admin, open the provider of the Mail application (`office-mail`).
2. Under redirect URIs, add `https://<ERP host>/mail-signed-in`, matching **strict**. Keep the webmail's own address.
   Remove nothing else. Grant types stay "authorization code" and "refresh token" only.
   Client type **public** (no secret on the phone). Under scopes, `offline_access` is selected next to `openid`,
   `email`, `profile` and the mail scope. Token validity (ML-2, 6 December 2026): access token `minutes=5`, refresh
   token `days=30`, refresh token threshold `days=7` (the values of `integrations/authentik/configuration.json`).
3. Save. The test site's mail client gets the same path (on the test ERP's host) from the test sign-in service's own
   set-up: `app_return_host` in the private profile of `integrations/authentik/configure_test_clients.py` where that
   script makes the test clients, or the isolated test sign-in service's private set-up where it does (the
   operations repository). Change the set-up and run it; do not edit test by hand. That script also makes the test
   client public, adds `offline_access`, drops the password grant and sets the token validity from the profile's
   `office-mail` entry (`access_token_minutes`, `refresh_token_days`, `refresh_renew_days`; defaults 5, 30, 7).

### B. The alerts (test first, then production)
1. Make the key: `umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(48))' > <key file>` on the mail
   host, and copy the same file to the ERP host, each readable only by the service's own user and outside any folder
   that is backed up or copied to test.
2. Mail profile (`integrations/mail/stalwart_bootstrap.py`): `alerts` with `url` (exactly
   `https://<ERP host>/api/method/erpnext_drive_integrations.notifications.mail.stalwart_events`, reached over the
   private entry point, see the mail README), `site`, `signature_key_file` and `reader_file` (where the set-up writes
   the account-listing login; 0600). Run the set-up. It makes the login (it only reads the lists of accounts, mailing lists and domains), the one webhook, and
   restarts the mail server when either changed.
3. Copy `reader_file` to the ERP host as the ERP's `account_reader_file` (0600, Frappe user).
4. ERP site config `cloud_mail_alerts`: `signature_key_file`, `jmap_url`, `account_reader_file`; and
   `cloud_mail_logins` when people's mail logins are not their own addresses. Restart the ERP workers.

### C. Changing the reader login's app password (once a year, or when someone with access leaves)
1. On the mail host, delete `reader_file` (the set-up then cannot sign in with it) and run the set-up: it removes the
   login's app passwords and writes a new one to `reader_file`.
2. Copy `reader_file` to the ERP host as `account_reader_file` (0600, Frappe user). `reader_file` is the one source
   of the secret; the ERP's file is only its copy, made in this step and nowhere else.
3. Check that a test mail alert still arrives (the ERP reads the account list with the new login).

### D. Changing the key
1. Make the new key file on both hosts next to the old one.
2. On the ERP, set `previous_signature_key_file` to the old file and `signature_key_file` to the new one.
3. On the mail host, point `signature_key_file` in the mail profile at the new file and run the set-up (it sees the
   new fingerprint and restarts the mail server).
4. After the check below passes, remove `previous_signature_key_file` and delete the old files on both hosts.

### Notes for the operator
- **A code in a log is useless on its own** only because the app sends PKCE S256 and the sign-in proxy refuses a mail
  sign-in request without it (register AUTHENTIK-15). The ERP's nginx does not log `/mail-signed-in`; the proxy's
  access log, where it is on, must drop query strings or be off for the ERP host.
- **Volume:** the webhook runs at level `trace` so the two events pass the level filter; only those two are sent.
  Every change of mail in the webmail is one `jmap.method-call` event (batched once a second): on a busy day that is
  many small posts to the ERP, each answered from the cache. If it is too many, raise "Refresh counts at most every".
- **The reader login** can read the stored records of every account's app passwords (not the plain passwords). The
  owner accepted this risk on 1 December 2026, on these conditions, which the admin keeps:
  - `reader_networks` names only the ERP's addresses (required on production; the set-up refuses without it);
  - `reader_file` and the ERP's `account_reader_file` are readable by their owner only (0600);
  - its app password is changed once a year and whenever someone with access to either host leaves (section C);
  - if the login is ever seen used from anywhere else, change its app password at once and tell the owner.

## Checks
- A test phone signs in to mail inside the app: no browser opens, and the Mail page shows the mailbox (P392).
- The app's token answer carries a `refresh_token`; a refresh with only the client ID (no secret) gets a new access
  token, and a revocation of the refresh token with only the client ID makes the next refresh fail with
  `invalid_grant`. A token request with `grant_type=password` is refused.
- Mail from outside to a made-up mailbox makes the test phone sound once; a second mail within a minute is silent.
- Reading it in the webmail clears the phone's count within half a minute.
- Opening `https://<ERP host>/mail-signed-in?code=x` in a browser shows "Open the app" and the address bar no longer
  shows `code`.
- The admin inbox has no open "wrong signature" alert.

## Record
The release record: the date, which steps ran on which tier, the key's fingerprint (`X-Cloud-Key-Id`, twelve
characters; never the key), and the check results.

## When it goes wrong
- **The app says "Mail could not be opened. Tap Sign in to mail to try again.":** the app walks the sign-in itself and
  reads the return inside the app (P392), so `assetlinks.json` plays no part in it. Check that `office-mail` lists
  `https://<ERP host>/mail-signed-in` exactly (part A) and that the app build's return path is `/mail-signed-in`.
- **No alerts:** the ERP's error log has a fixed line "Mail alerts: ..."; the admin inbox alert names a wrong
  signature. Compare the key fingerprints on both sides, run the set-up again, and check that the mail server can
  reach the ERP's private route.
- **Leak of a key:** change it at once (part D), then tell the owner.

## Private companion
Host names, the key and reader file paths, and the production provider's exact name are in the private operations
repository.
