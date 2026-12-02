# Sign-in: single sign-on with passkeys

**State:** live for the Desk and every web application; the phone app's sign-in is live on the native-client
route. The phone-held keys (P82): the sign-in rule and the app's enrollment flow run on the test sign-in service
since 2 December 2026 (`integrations/authentik/app-keys`); the app's own key provider is being built; production
follows with P82's production step. The device rules of P172 on the sign-in side (P173) are on branch `p173/signin-devices`. Last checked against the
code: 2 December 2026 (branch `p173/signin-devices`).

## 1. What it is for, and who uses it

Everyone signs in once, through the sign-in service (authentik), with a passkey, and that one sign-in opens the
Desk and every application behind it (the business system, Drive, the DMS, mail, chat). Nobody has a password.

- **Staff and approved collaborators** sign in.
- **The admin** (sign-in administrator) manages accounts, groups and invitations.
- **The operator** (whoever deploys) keeps the sign-in service's configuration in step with the repository.
- **The owner** decides the approved passkey providers and the exception groups.

## 2. Setting it up from scratch

1. **Deploy the identity stack** from the repository (`deployment/stacks/identity.compose.json`). Keep upstream's
   bootstrap password set until step 2 has run. After a loss, rebuild it with production's own secret key and
   database password (see [disaster recovery](../disaster-recovery.md)), or every application treats every user as new.
2. **Choose the first administrator** with `integrations/authentik/first-admin/first-admin.sh <server container>`:
   their mail address and name, no password, and a one-time 24-hour link that registers their passkey. It switches
   off the built-in `akadmin`. Then remove the bootstrap password from the environment.
3. **Apply the blueprint** (`integrations/authentik/configuration.json`) with `tools/authentik_blueprint.py`. This
   creates:
   - the **approved-user group** (portable name `Workspace Users`; map it to the deployment's name with
     `public_replacements`);
   - the passkey sign-in flow and its gate;
   - the providers and applications of the business system, Drive, the DMS and mail;
   - the scope mapping that sends the **approval claim**.
4. **Check the approved passkey providers** in `integrations/authentik/passkey-providers.json`. If you change it, run
   `tools/sync_passkey_providers.py`, which rewrites every copy the sign-in service needs.
5. **Apply the app-keys rule** (`integrations/authentik/app-keys/configure_app_keys.sh <server container> <profile>
   apply <backup dir>`, after its `check`): every passkey step gets its gate, the passkey steps admit only "Unknown
   devices" and Apple Passwords, and the app's enrollment flow `erp-mobile-enrollment` is made. Never apply the
   provider list without it.
6. **Install the invitation companion** (`integrations/authentik/invite-recovery/`, `install_native.py` in `ak shell`,
   after an inventory and backup of the native flows). Both **Invite users** and **Invitations** must show under
   Flows and Stages afterwards.
7. **Set the business system's site config** (section 5): turn on `cloud_sso_enforced`, set `cloud_oidc_issuer` to
   the ERP provider's issuer, and keep `cloud_approved_claim` unset, or matching the claim the mapping sends.
8. **Render the runtime** with the private profile: `landing_url` (the company website), the brand, the template
   prefix and the logo.
9. **Check it in a browser:** sign in once with a passkey in a fresh session, sign out, and see that you land on
   the company website. Do this after **every** business-system or sign-in deployment, because the unit tests
   cannot see the live mapping (SOP A8).

## 3. The workflow

**Signing in on a computer (today):**
1. The person opens the company website, then "Employee Zone" (or any application address, which leads to the Desk).
2. The business system sends them to the sign-in service, which asks for the passkey once.
3. The sign-in service checks four things: the account is active, it is in the approved-user group, the passkey
   comes from an approved provider, and the passkey was really used (not only present).
4. The business system accepts the sign-in only when:
   - the ID token carries the approval claim as a literal `true`;
   - the mail address is set and matches the person's identity;
   - the account exists and is enabled;
   - the passkey sign-in is less than 10 minutes old.
5. The browser is bound to that person: a browser that signed out, or belongs to someone else, must start a new
   single sign-on session.
6. The Desk opens. Every application inside it uses the same sign-in session.

**Signing in on the phone app (today):**
- The app opens the sign-in in the phone's own browser (Custom Tabs) and gets a code with PKCE S256, which it
  exchanges for a token.
- The token is bound to the browser session it came from. When that session ends, or the account is disabled, the
  token stops working.

**Signing out:**
- Sign out from the Desk's person button, which ends every application's session and the sign-in service's session
  (see [the Desk](desk-portal.md)).
- Every sign-out ends on the company website.
- A back-channel sign-out from the sign-in service also ends the business system's session.

**Enrolling a phone's key (P82; on the test sign-in service since 2 December 2026):**
1. The person asks for access in the app; the project manager checks them in person; the admin approves
   ([onboarding](../sop/onboarding-identity-and-biometrics.md)).
2. The ERP's sign-up service creates a one-time invitation (at most 24 hours) for the person's existing account and
   hands it to the app.
3. The app opens the enrollment flow `erp-mobile-enrollment`, makes the key in the phone's secure hardware (strong
   fingerprint or face at every use), and sends its Android key attestation twice: to the key step, and again to the
   attestation step that follows, because the sign-in service keeps only part of it.
4. The sign-in service checks the attestation in full: Google's roots and revocation list, our package and signing
   key, secure hardware, a locked phone with a verified system, a biometric at every use, never backed up, made for
   this flow's challenge. It records the key on the person, signed, and removes their previous phone key.
5. The app signs in with the new key, by itself on every Android version (the only way on Android 9 to 13), or a
   computer signs in through the phone. Every sign-in checks that the key is the recorded one, that its certificate
   still meets today's settings and that Google has not revoked its chain since. App passwords and API tokens of
   people do not exist under the rule, and no proxy takes a password from a request header. Exact steps for the app
   and the ERP's sign-up: `integrations/authentik/app-keys/CONTRACT.md`.

**Decided, not built (P82):** a computer signs in by scanning a QR code with the phone; the phone app and the Desk
allow one phone and one computer session per person; sessions end after 30 minutes without activity.

**Exceptions:**
- **The passkey prompt appears twice:** it should not. The business system accepts a sign-in from the last
  10 minutes.
- **"APP_KEY_...REFUSED" in the app:** the sign-in service refused the key, the invitation or the sign-in; the
  admin reads the reason in its events (`app_keys`) and follows [the phone's key](../sop/phone-key.md), step 8.
- **"This identity is not approved":** the account is not in the approved-user group, or the mapping sends another
  claim name. Check the account first, then the mapping (section 5).
- **"Start a new SSO session":** the browser was signed out or belongs to another person. Sign in again from the
  website.
- **A page goes stale after the computer slept:** the page offers to reload after you copy any unsaved text (the
  idle recovery in `public/session.js`).

## 4. The rules

| Rule | Who decided, when, why | Decision log |
|:--|:--|:--|
| Sign-in goes only through the sign-in service, with a passkey; a password sign-in on the business system is refused. | The owner, from the first move to single sign-on; enforced by `cloud_sso_enforced`. | "Sign-in settings the ERP depends on are one setting each" |
| The business system admits only an identity whose approval claim is a literal `true` (active, and in the approved-user group). | Owner and agent, 20 November 2026 (P49): production's mapping sent an older name and new sign-ins failed for days, so the name is one setting and a test compares the two sides. | "Sign-in settings the ERP depends on are one setting each, and tested against authentik (P49)" |
| Only keys made by our phone app (Android key attestation to Google's roots, our package and signing key, secure hardware, a strong biometric at every use, never backed up), and Apple Passwords for the Apple exception group. Google Password Manager, Samsung Pass, Bitwarden, Chrome on Mac, security keys and codes are refused, and so is a sign-in without a passkey. The administrators' recovery link stays outside the rule as the backup door. | Owner, 2 December 2026 (P82): "no short cuts, let's take the full app to the trials"; a security key or a synced passkey can be handed on, a personal phone's key cannot. On the test sign-in service since 2 December 2026; production with P82's production step. SOP: [the phone's key](../sop/phone-key.md) (A18). | "Only our app's keys sign in: the app-keys rule on the sign-in service (P82)" |
| ~~Only approved passkey providers: Apple Passwords, Bitwarden (also with Vaultwarden), Google Password Manager, Chrome on Mac.~~ Replaced on 2 December 2026 by the rule above (production keeps it until P82's production step). | Owner, 25 November 2026 (P79). | "Approved passkey providers are one setting (P79)" |
| One passkey prompt per sign-in: the business system accepts an authentication from the last 10 minutes. | Owner, 20 November 2026 (P56): with "0 seconds" a one-second-old sign-in counted as too old and the person was asked twice. | "Logout ends on the website; one passkey prompt per sign-in (P56)" |
| Every sign-out ends on the company website. | Owner, 20 November 2026 (P56); on the test site too from 1 December 2026 (P133). | "Logout ends on the website…", "Sign-out ends on the landing page on the test site too (P133)" |
| Mail and chat are used only in the Desk and our phone app; the servers refuse other apps. | Owner, 29 November 2026 (P18, P73): "both access is controlled by passkeys". | "Mail only in our own clients: the server refuses other mail apps (P18)" |
| Mail and chat sign in again by themselves inside the Desk after a sign-out. | Owner, 1 December 2026 (P139). | "After a sign-out, Mail and chat sign in again by themselves inside the Desk (P139)" |
| A phone app's token works only while the browser sign-in it came from is alive; PKCE S256 is required; only listed apps get this route. | Agent design, accepted with the native app (P50); the switch was renamed when Raven left (P108, 27 November 2026). | "Removing Raven: the phone sign-in keeps working under a neutral name…" |
| Frappe's old `?cmd=` call is refused on every address. | Security audit, 11 November 2026: it reached guest methods without passing the sign-in service. | — (code note in `portal/guard.py`) |
| The sign-in service runs a patched version (2026.8.7): a failing policy closes the door instead of being skipped. | Agent, accepted by the owner, 26 November 2026 (P83): a critical flaw let someone skip the passkey gate. | "Upgrade authentik to 2026.8.7 for its security fixes (P83)" |
| Sign-ins from unusual places alert the admin (not blocked at first); locations kept 90 days, seen only by the admin. | Owner, 26 November 2026 (P82). **Decided, not built.** | "Sign-ins from unusual places alert the admin (P82)" |
| The phone holds the key: made in the phone's secure hardware, unlocked only by strong biometrics, never copied; computers sign in by QR from the phone. | Owner, 25 and 26 November 2026 (P82). **The sign-in service's check is built and on test (2 December 2026); the app's key and the QR sign-in are being built.** | "Onboarding through the project manager and the admin…", "Computer sign-in by QR runs through our own app…", "Only our app's keys sign in…" |
| ~~One phone and one computer session per person; the newest of a kind ends the older. A tablet only on request, approved by the admin.~~ Replaced on 2 December 2026 by the second-device rule below (P172). | Owner, 25 and 30 November 2026 (P82). | "Apple users: Apple Passwords until the Apple app…" |
| ~~Sessions end when the browser closes, on sign-out, or after 30 minutes without activity.~~ Replaced for second devices on 2 December 2026 by the idle and 4-hour rule below (P172). | Owner, 25 November 2026 (P82). | P82 in the work list |
| Every sign-in carries its device: `phone` (the phone key in the app), `tablet` (an admin-approved tablet key on its tablet), `qr` (a computer signed in through the phone), `apple` (the Apple group); the ERP reads it as the claim `unformat_device`. The app tells its own sign-in from a QR sign-in in the signed counter (odd, even), so a computer cannot pass for the phone. | Owner, 2 December 2026 (P172): verify, approve and pay only on the phone. **Sign-in side built (P173), on the test sign-in service since 2 December 2026; the ERP side is P173's ERP half; the app's counter rule is for the app's developer.** SOP: [second devices](../sop/second-devices.md). | "Device and presence security… (P172)", "The sign-in service's device rules (P173)" |
| One second device at a time (a QR computer or a tablet): a new one ends the old one; the phone's sign-in is never pushed out. A tablet key only for an executive, issued by an administrator (or the tablet issuers' group), never for a QR sign-in. | Owner, 2 December 2026 (P172). **Sign-in side built (P173).** SOP: [second devices](../sop/second-devices.md). | "The sign-in service's device rules (P173)" |
| A second device is signed out after 15 to 60 minutes without use (default 30, the ERP's owner-only setting) and after 4 hours in any case: the ERP enforces both on its sessions; the sign-in service ends a second device's sign-in 4 hours after it was made. | Owner, 2 December 2026 (P172); authentik has no idle timeout, so idle is the ERP's. **Sign-in side built (P173).** | "The sign-in service's device rules (P173)" |
| A person absent or on leave who acts that day: the ERP suspends their keys (sign-in refused with `APP_KEY_SUSPENDED`, sessions and tokens ended, no invitations), and lifts the suspension on the decision of the project manager and HR. | Owner, 2 December 2026 (P172). **Sign-in side built (P173).** | "The sign-in service's device rules (P173)" |
| A re-key (after the face match and the project manager's confirmation, decided by the ERP) is an invitation with the re-key mark; the new key replaces the old phone key, always online. | Owner, 2 December 2026 (P172). **Sign-in side built (P173).** SOP: [enrolment and re-keying](../sop/app-key-enrolment-and-rekey.md). | "The sign-in service's device rules (P173)" |
| A phone key not used for 7 days is removed by the sign-in server; the admin can set other periods per group. | Owner, 26 November 2026 (P82). **Decided, not built.** | "ERP Mobile keys not used for 7 days…", "Unused-key grace days are set per group…" |
| Apple users keep Apple Passwords, in an exception group, until the Apple app exists. | Owner, 30 November 2026 (P82, P50). In use by group membership. | "Apple users: Apple Passwords until the Apple app, then one key per device (P82, P50)" |
| Computer sign-in by QR runs through our own app on every Android version, keeping the Bluetooth nearness check; it is retired when no active phone below Android 14 is left. Before any real sign-in, its encryption code is reviewed by a second AI agent (Codex), with the owner accepting the report. **The review is scheduled before the QR sign-in is built** (owner, 1 December 2026, "as recommended"): it is the first step of building it (P82). | Owner, 26 November 2026 (P82): staff on older phones must sign in on a computer too; temporary, about a year. **Decided, not built.** SOP: [device and session review](../sop/device-and-session-review.md) step 7. | "Computer sign-in by QR runs through our own app on every phone…" |
| Office computers are bound by company certificates from our own certificate authority, checked against the admin's allow-list; phones need none. | Owner, 26 November 2026 (P82): only free tools; the paid stage was refused. **Decided, not built.** SOP: [office computer certificates](../sop/office-computer-certificates.md) (A17). | "Office computers are bound by company certificates…" |
| Sign-up in the phone app: full name, the full mail address as the user name, a 6-digit code by our own mail and one over WhatsApp (10 minutes, 5 tries, a new code after 60 seconds). | Owner, 27 November 2026 (P82, P04). **Decided, not built.** SOP: [onboarding](../sop/onboarding-identity-and-biometrics.md) step 1. | "Native app Phase 1 and sign-up…" |
| After a rebuild or upgrade of the sign-in service, both **Invite users** and **Invitations** must be present. | 24 November 2026 (P49): without them nobody can be invited. SOP: [sign-in check after a deploy](../sop/sign-in-check-after-deploy.md) step 7. | "Invitation controls are part of the Authentik build" |
| Top-level admin rights for one short session (about an hour), approved by a second person the owner names, never self-approved; signing in as another user follows the same rule; it covers the server, deployment-tool and database administrators too. Until built, the owner is told every time. | Owner, 1 December 2026 (P28). **Decided, to be built.** | "The owner's answers to the open points of the SOPs" |
| ~~The business system's sign-in sends `prompt=login` with `max_age=0`.~~ Replaced on 20 November 2026 by the 10-minute window. | — | "Logout ends on the website…" |

## 5. In the code

**Where:**
- `erpnext_drive_integrations/portal/sso.py`: the sign-in callback, browser binding, global sign-out and landing page;
- `portal/mobile.py`: the phone app route;
- `portal/guard.py`: the `cmd=` refusal;
- `portal/combined.py`: user creation on a combined site;
- `integrations/authentik/`: the blueprint, providers list, first administrator and invitations;
- `integrations/authentik/app-keys/`: the phone-key rule (the gates, the phone's and the tablet's enrollment flows)
  and its contract with the app and the ERP (`CONTRACT.md`). P173 adds: the device class at every sign-in gate, the
  suspension gate (after the sign-in gate and first in every authorization flow), the session gate after the sign-in
  step (4 hours, one second device), the device claim on the ERP's provider, and the command policy the ERP calls
  (`suspend`, `lift_suspension`, `end_second_device_sessions`, `status`; CONTRACT.md section 8);
- `deployment/stacks/identity.compose.json`.

**Settings (site config of the business system):**

| Setting | Default | Allowed | Who changes it |
|:--|:--|:--|:--|
| `cloud_sso_enforced` | off | on or off; on in every real deployment | operator, through the profile |
| `cloud_oidc_issuer` | none (sign-in refused without it) | must start with the sign-in service's origin + `/application/o/` | operator |
| `cloud_approved_claim` | `cloud_approved` | letters, digits and `_`, starting with a letter | operator; must match the mapping (tested) |
| `cloud_sso_auto_provision` | off | on or off | operator |
| `cloud_combined_site` | off | on or off | operator |
| `cloud_cookie_host_only` | off | on for a test or separately hosted Desk | operator |
| `cloud_test_identity_origin` | none | one `https://host` origin, test copies only | operator, test site |
| `cloud_native_mobile_enabled` | off (the old name `cloud_raven_mobile_enabled` is still read) | on or off | operator |
| `cloud_native_mobile_clients` | empty | the phone apps' OAuth client IDs | operator |
| `landing_url` (profile) | `https://www.<domain>/` | any https address | operator |
| `identity_brand`, `identity_template_prefix` (profile) | `Cloud`, `cloud-` | names the sign-in service's templates use | operator |

**App-keys settings** (the deployment's private app-keys profile; every setting, default and range in
`integrations/authentik/app-keys/README.md`): the app's AAGUID and package, the allowed signing digests (debug key on
test, release key on production), the Apple group, the revocation check (on, fail closed), the security floor
(TEE), boot states (verified only), biometric at every use (on), the invitation's longest life (24 hours), the
issuers' group, and the flows outside the rule with their reason; P173: the tablet's enrollment flow
(`erp-tablet-enrollment`), the tablet issuers' group (`Tablet Key Invitation Issuers`, empty by default), and the
providers that get the device claim (`device_claim_providers`). Changed by the operator through the profile, with
the owner's word for any security number; `counter_route` (`off` until the app's developer confirms the counter rule:
until then no sign-in counts as the phone). Fixed in code (owner, P172): a second device's sign-in lasts at most 4
hours; odd counter = the app's own sign-in, even = a computer.

**Fixed in code:**
- the fresh-sign-in window, 600 s (`FRESH_WINDOW`);
- a phone code expires after 600 s;
- a back-channel sign-out event must be less than 300 s old.

**Identity stack tuning:**
- `CI_IDENTITY_SERVER_AUTHENTIK_WEB__MAX_REQUESTS`: 1000;
- policy caching off (`AUTHENTIK_CACHE__TIMEOUT_POLICIES=0`, origin unknown; changing it is a separate, measured
  decision);
- PostgreSQL `jit = off`;
- 3 GB for the server.

**Refusals the person or the app can see:**
- `sso.py`:
  - "Only Authentik sign-in is permitted";
  - "Your sign-in attempt is invalid or expired";
  - "Fresh passkey authentication is required. Start sign-in again.";
  - "This identity is not approved";
  - "This account is disabled on this app";
  - "This account is not enabled on this app";
  - "Sign in through Authentik with your personal passkey";
  - "Start a new SSO session";
  - configuration errors: "Invalid approval claim setting", "SSO issuer configuration is missing", "Invalid test SSO
    origin".
- `mobile.py`:
  - "Authorize the mobile app through a fresh Authentik passkey session";
  - "Mobile sign-in requires PKCE S256";
  - "Mobile authorization has expired or was signed out; start again";
  - "Native mobile access is not enabled";
  - "A native mobile token is required";
  - "Invalid native token";
  - "Invalid native mobile token";
  - "Native mobile token expired";
  - "The originating SSO session has ended".
- `guard.py`: "Not found" for any `cmd=` call.
- the app-keys gates (sign-in service): "APP_KEY_SIGNIN_REFUSED", "APP_KEY_REFUSED", "APP_KEY_INVITATION_REFUSED",
  "APP_KEY_PROVIDER_REFUSED", "APP_KEY_SUSPENDED", "APP_KEY_SESSION_REFUSED", each with a plain sentence; the reason
  code is only in the service's events. The ERP's calls answer "APP_KEYS_OK" or "APP_KEYS_REFUSED <code>".

**Tests:**
- `tests/test_signin_settings.py` (the claim on both sides; branding; tuning);
- `tests/test_logout_and_signin.py`;
- `tests/test_passkey_providers.py`;
- `tests/portal/test_mobile.py`;
- `tests/test_first_admin.py`;
- `tests/test_app_keys.py`, and on the sign-in service `configure_app_keys.sh ... native-test` and `smoke.sh`.

## 6. SOPs and related guides

- **SOPs:**
  - [invite a user](../sop/invite-a-user.md) (A1, A2);
  - [onboarding to UNformat ERP](../sop/onboarding-identity-and-biometrics.md) (A9 to A11, when built);
  - [how we use the system](../sop/how-we-use-the-system.md);
  - [admin alerts](../sop/admin-alerts-and-daily-checks.md) (A15).
  - [first administrator and emergency sign-in](../sop/first-administrator-and-emergency-sign-in.md) (A3),
    [changing the providers](../sop/passkey-providers-change.md) (A5), [the sign-in check after a
    deploy](../sop/sign-in-check-after-deploy.md) (A8), [device and session review](../sop/device-and-session-review.md)
    (A12, draft), [dual approval](../sop/super-admin-dual-approval.md) (A13, draft), [office computer
    certificates](../sop/office-computer-certificates.md) (A17, draft), [the phone's key](../sop/phone-key.md) (A18).
- **Guides:** [invite and onboard](invite-and-onboard.md), [roles and access](roles-and-access.md),
  [leavers](leavers.md), [the backup door](backup-door.md), [the Desk](desk-portal.md).
- **Work items:** P08, P25, P49, P56, P77, P78, P79, P82, P83, P133, P139.
