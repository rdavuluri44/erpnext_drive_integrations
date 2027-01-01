# App keys: only our phone app's keys sign in (`authentik-app-keys`, P82)

The sign-in service (authentik) accepts a passkey only when our phone app made it, in the phone's secure hardware,
or when it is Apple Passwords and the person is in the Apple exception group. Everything else is refused: Google
Password Manager, Samsung Pass, Bitwarden, Chrome on Mac, security keys, and sign-ins with a code or a password.

## Purpose

Synced passkeys travel with a person's account: whoever gets the account login gets the key, and a key saved on a
shared computer stays there for the next person. A key that only our app can make, that never leaves one phone and
that needs the owner's fingerprint or face at every use cannot be shared or left behind (owner, 25 November and
2 December 2026). This module is that rule, built from authentik's own parts (expression policies, deny steps,
an enrollment flow); no change to authentik's code.

### The rule

A sign-in passes only if **every** passkey verified in it passes, and there is at least one:

- **(a) an app key:** its AAGUID is the app's (`3afe8bda-553a-4a9d-bf07-f7a98be90bd6`), and it was enrolled through
  the app's enrollment flow, where its attestation was checked in full:
  - format `android-key`, a certificate chain to Google's hardware attestation roots (the ones authentik ships), no
    certificate on Google's revocation list;
  - the attestation names the app's package (`in.unformat.erp`) and only allowed signing-certificate digests;
  - the key was generated in the secure hardware (TEE or StrongBox), for signing only, on a phone with a locked
    bootloader and a verified boot;
  - it needs a strong biometric at every use (no PIN, no time window);
  - it is not backup-eligible and not backed up (flags BE and BS off), and the user was verified (UV);
  - the attestation was made for this flow's own challenge, for this sign-in host.
  The enrolled key gets a signed record on the person (`attributes.app_keys`) that also keeps the chain's serial
  numbers. At every sign-in the stored certificate's contents are checked again against today's settings (removing a
  signing digest stops that key) and the recorded chain against Google's revocation list as it is that day.
- **(b) an Apple key:** its AAGUID is Apple Passwords and the person is in the Apple exception group.

### Devices (P173: the server rules of P172)

Every sign-in through the rule gets one device class, which the ERP reads as the ID-token claim `unformat_device`:
`phone` (the phone key, the app signing itself in), `tablet` (an admin-approved tablet key on its tablet), `qr` (a
computer signed in through the phone) or `apple` (the Apple group). The app marks its own sign-in with an odd
signature counter and a computer's with an even one; the counter is signed by the key, so a computer cannot pass for
the phone. Then:

- **one second device:** a new `qr` or `tablet` sign-in ends the person's other second-device sign-ins when it opens its
  first application; the phone's sign-in is never ended by one. A login that opens none ends nothing: that is how a
  computer's lock hears who unlocks it, and the sign-in behind the lock stays. Whoever opens an application with such a
  login ends the other computer like any new sign-in;
- **4 hours:** a second device's sign-in session ends 4 hours after the sign-in (authentik has no idle timeout: the
  ERP enforces idle, 15 to 60 minutes, and its own 4 hours);
- **tablet:** its own enrollment flow `erp-tablet-enrollment`, an invitation from an administrator or the tablet
  issuers' group, only for a person with a phone key, one tablet per person, never for a QR sign-in;
- **suspension:** the ERP suspends a person's keys (sign-in refused with `APP_KEY_SUSPENDED`, every session and token
  ended, no invitations) and lifts it, and ends a person's second devices, through the command policy. Only the ERP's
  service account may call;
- **re-key:** the phone's enrollment flow with a re-key invitation replaces the old phone key.

The interface for the ERP (the claim, the calls, the rights, the public key) is `CONTRACT.md` section 8; re-key and
tablet invitations section 9.

### Why the attestation is sent twice

authentik keeps only the first attestation certificate and not the attestation format, and its own check of a
"packed" attestation accepts any certificate chain. So what authentik stores cannot prove where a key came from: a
self-made "packed" attestation can carry a copy of an Android certificate. The app therefore hands the same
attestation object and client data to the flow's next step as well, and the enrolled gate checks them in full
against the key authentik just stored (same credential, same public key, same certificate). See
`docs/upstream-customizations.md`, AUTHENTIK-29 and AUTHENTIK-30.

## Contents

- `app_keys.py`: the rule. Rendered into seven authentik expression policies (`<namespace>-signin`, `-setup`,
  `-invitation`, `-enrolled`, and from P173 `-suspended`, `-session`, `-command`) and one scope mapping
  (`<namespace>-device-claim`): pure checks first (tested offline), the authentik part last.
- `configure_app_keys.py` and `configure_app_keys.sh`: check, dump, apply, rollback and inspect (one person's keys,
  what was stored and verified, their last decisions) through `ak shell`.
- `app-keys.example.json`: a profile with every setting.
- `CONTRACT.md`: exactly what the app sends, and what the ERP's sign-up service sends.
- `test_native.py`: the gates inside a real authentik, in a transaction that is rolled back.
- `test_apply.py`: `apply`, `check` and `rollback` on a throwaway authentik, and the calls over HTTP. Never on a real one.
- `test_gateway.py`: a program with a name and an app password at authentik's own gateway, before and after an apply, on the
  same throwaway one.
- `smoke.sh`, `smoke_flows.py`, `smoke_device.py`: end-to-end refusals through the live flow API, on a test
  service only, with throwaway accounts that are removed afterwards.
- `testvectors.py`: made-up attestations with a fake root, for the tests only.
- `tests/test_app_keys.py`.

What it applies (`apply`):

1. **Every passkey step** (all setup and sign-in stages): device types "authentik: Unknown devices" plus the two Apple
   types; user verification required; no "recently signed in" shortcut (`last_auth_threshold` 0). The app's own setup
   step admits "Unknown devices" only.
2. **A gate after every passkey step**, in every flow except recovery flows and the exempt ones: a deny step bound
   with the gate's policy negated, failure result true, so the flow stops unless the gate returns true, and an error
   in the gate stops it too.
   - after a **sign-in** step: the sign-in gate (the rule above);
   - after a **setup** step in any other flow: the setup gate deletes at once a new key the rule does not accept
     (never used, not an enrolled app key, not an Apple key of a group member) and stops the flow.
   A flow whose sign-in step has no passkey sign-in step before it (or shares its order with another step) makes
   `apply` refuse, unless the profile lists it in `exempt_flows`, or in `setup_login_flows` when the sign-in follows
   a new key that its setup gate checks (an administrator's bootstrap link), each with the reason. Recovery flows
   are outside only when they have no sign-in or passkey step, or are listed. Passkey steps that no gate follows
   admit Apple Passwords only, never "Unknown devices".
   A step that only leads on into a flow with its own rule (the sign-in page's for outside readers) stays between the
   passkey and our gate: who is not led away meets the gate behind it. So does the outside readers' own passkey step there,
   which takes only the answer of a guest's phone: it keeps its own list (Google Password Manager too) as long as exactly its
   rule `outside-reader-answer` stands on it. Without that rule it gets the staff's list and a gate like any passkey step.
3. **Sign-ins made before the rule:** unless the profile sets `end_existing_sign_ins` to false, every sign-in made before the rule ends (sessions, people's OAuth tokens, flow
   tokens). App passwords and API tokens stay at every apply, everybody's; `check` counts them. Their rule is
   `../app-passwords/` (P360). `intercept_header_auth` is turned off on every proxy provider; in authentik 2026.8.7 that decides only
   how its gateway answers an unknown header. Which applications give a program a token for a name and an app password is set by
   their grants (`client_credentials`, `password`), which this tool lists and does not change. Only a suspension (CONTRACT.md 8.2) ends the suspended person's own.
4. **The app's enrollment flow** (`erp-mobile-enrollment`): invitation (10), invitation gate (15), the key (20), the
   attestation step (30, two text fields the app fills), enrolled gate (40). No sign-in at the end: the app signs in
   with the new key right after. The previous phone key of the person is removed when the new one is recorded (one
   phone per person).
5. **Three groups**, made empty if missing: the Apple exception group, the invitation issuers and the tablet issuers.
6. **Devices (P173):** after every sign-in gate the suspension gate, and after every sign-in step of a gated flow the
   session gate; the suspension gate first in every authorization flow (every app's sign-in through the service); the
   tablet's enrollment flow (`erp-tablet-enrollment`, the phone flow's steps and gates, shared); the session gate
   also right after the suspension gate in every authorization flow (an authorization flow is never exempt); the
   suspension gate after the setup gate of a flow in `setup_login_flows`; in the full phase only, the command policy
   bound only to the application `<namespace>-commands` (no provider, in nobody's library; the ERP calls it through
   that application's access check, and no right is given to anyone), and the device claim on the providers in `device_claim_providers` (and on no other). `apply` refuses a
   named provider that is missing or that another mapping already gives the claim to.

**Flows of our other tools** are known by name (`OWN_RULES` in `configure_app_keys.py`). Their own check must stand
before the login, or the flow counts as an uncovered way in and a full apply changes nothing. `exempt_flows` does not
skip that look. None of our gates is put into them. The guard is found by its name, and must be the only rule on its step;
what it says is the other tool's own check.

| Flow | Tool | Its own check | Our gates it copies in |
|---|---|---|---|
| `outside-reader-signin`, `outside-reader-passkey` | `../outside-reader/` | `outside-reader-key`, `outside-reader-made` | none; their passkey steps keep their own list |
| `computer-signin` | the phone's code on a computer (P422) | `phone-signin-admit` | `app-keys-suspended`, `app-keys-session` |
| `computer-unlock` | the same | `phone-signin-admit-unlock` | `app-keys-suspended`; never `app-keys-session` |

`computer-proof` has the ordinary passkey step and is gated like every flow. When one of our gates is missing in such a
flow, `check` says "RUN ... AGAIN": the other tool runs after this one, each time.

What it never touches: the administrators' recovery link (`ak create_recovery_key`,
then `/recovery/use-token/...`), which logs in directly without any flow and stays the backup door; flows listed as
exempt; existing passkeys (they are refused at sign-in when the rule does not accept them, never deleted).

## Requirements

Modules: `authentik-identity` (the sign-in service and its passkey list).

authentik 2026.8.7 (made and tested against it; see the upgrade check below), run under `ak shell` in the server
container. The policies use authentik's bundled `cryptography` and `py_webauthn` (for Google's roots) and reach
`android.googleapis.com` for the revocation list.

## Reuse

1. Copy `app-keys.example.json` into the deployment's private profile and fill in its values (see Configuration).
2. `configure_app_keys.sh <server container> <profile> check`: which flows will be gated, exempt or outside the
   rule. A flow reported as an ungated sign-in path must be gated or listed in `exempt_flows`.
3. On the test service first: `configure_app_keys.sh <container> <profile> native-test` (rolled back) and
   `smoke.sh <container> <profile> <sign-in flow>`.
4. **Every full apply signs everybody out, also a repeated one,** unless the profile says `end_existing_sign_ins` false:
   choose a quiet moment. `configure_app_keys.sh <container> <profile> apply <backup dir>`: saves a full dump and the before-state,
   root-only, then applies. `rollback <before file>` restores the before-state. Sign-ins that an apply ended
   (`end_existing_sign_ins`) do not come back with it: people sign in again.
   After an apply and also after a rollback, which takes our gates out of `computer-signin` and `computer-unlock`,
   run the other tools again, in the order of `../signin-page/README.md` (`../login-claim/` wants `app-keys-device-claim` under its
   `reviewed_mappings` first), and make the fingerprint of `../full-rights/` new.
5. Add people who use an Apple device to the Apple group; give the ERP's sign-up service an account in the issuer
   group (see `CONTRACT.md`).

Another app or AAGUID: change `app_aaguid`, `app_package` and `signing_digests`.

## Configuration

The profile's `settings` (defaults in `app_keys.py`, checked when the policies render and every time they run):

| Setting | Default | Range | What it is |
|---|---|---|---|
| `app_aaguid` | `3afe8bda-553a-4a9d-bf07-f7a98be90bd6` | a real AAGUID, not Apple's | ERP Mobile's AAGUID |
| `app_package` | `in.unformat.erp` | required | the Android package the attestation must name |
| `signing_digests` | none | 1 to 5 SHA-256 digests (keytool form accepted) | the app's signing certificates: the debug key on test, the release key on production. Public, not secrets |
| `apple_aaguids` | Apple Passwords, managed Apple Passwords | | the Apple providers of rule (b) |
| `apple_group` | `Apple Passwords Exception` | a group name | the Apple exception group (the deployment's real name is private) |
| `attestation_roots` | `authentik-bundled` | `authentik-bundled` or PEM certificates | the trusted roots; a real profile keeps the default |
| `revocation` | `required` | `required` or `off` | refuse when Google's revocation list cannot be read (fail closed) |
| `revocation_cache_minutes` | 60 | 5 to 1440 | how often the list is fetched again |
| `revocation_stale_hours` | 24 | 1 to 168 | how long the last good copy is used, and said to be used, when Google cannot be reached; after that a key is refused |
| `signin_revocation` | `check` | `check` or `strict` | at sign-in, when no copy of the list is usable: `check` lets an enrolled key through and records "revocation-unchecked"; `strict` refuses |
| `min_security_level` | `TrustedEnvironment` | `TrustedEnvironment` or `StrongBox` | never Software |
| `boot_states` | `["Verified"]` | subset of Verified, SelfSigned | a phone with a custom system would need SelfSigned |
| `require_locked_bootloader` | true | true or false | |
| `biometric_every_use` | true | true or false | strong biometric at every use, no PIN (owner, 26 November 2026) |
| `invitation_max_hours` | 24 | 1 to 72 | the longest an app invitation may run |
| `invitation_issuer_group` | `App Key Invitation Issuers` | a group name | who besides administrators may issue app invitations |
| `user_groups` | none | group names | when set, the invited person must be in one |
| `enrollment_flow` | `erp-mobile-enrollment` | a slug | the app's enrollment flow |
| `namespace` | `app-keys` | a prefix | names of the policies, deny steps and stages this module owns |
| `exempt_flows` | none | slug: reason | flows outside the rule; not for the flows of our other tools, which are known by name (federated sign-in whose upstream applies its own rule, a closed first-run page) |
| `setup_login_flows` | none | slug: reason | flows that sign in right after a new key, which their setup gate checks (an administrator's bootstrap link) |
| `protected_groups` | `["authentik Admins"]` | group names | people in these groups (and every administrator) get an app key only through an administrator's invitation: one made with full rights, or in an approved window of them (`../full-rights/`), also after it has ended |
| `tablet_flow` | `erp-tablet-enrollment` | a slug, not the phone's flow | the tablet keys' enrollment flow (P173) |
| `tablet_issuer_group` | `Tablet Key Invitation Issuers` | a group name, or empty for administrators only | who besides administrators may issue tablet invitations (empty by default; the ERP's account only if the owner adds it) |
| `counter_route` | `off` | `off` or `parity` | `parity` once the app's developer confirms the counter rule (CONTRACT.md section 3); until then every app-key sign-in is `qr` and a tablet key cannot sign in |

Fixed in code (owner, P172, 2 December 2026): a second device's sign-in lasts at most 4 hours
(`SECOND_DEVICE_HOURS`); the counter's parity is the route (odd: the app's own sign-in; even, or 0: a computer); the
classes are `phone`, `tablet`, `qr` and `apple`, and `qr` and `tablet` are second devices.

Outside `settings`:

- `expect_base_url` (optional): the tool refuses to run on any other instance.
- `device_claim_providers` (P173, default none): the names of the OAuth2 providers (the ERP's) whose tokens carry the
  claim `unformat_device`.
- `end_existing_sign_ins` (default true): at a full apply, end every sign-in people made before the rule (their
  sessions, OAuth refresh and access tokens, flow tokens). Service accounts' sessions and tokens stay.
- A profile must keep `attestation_roots` authentik-bundled and `revocation` required; other values exist for the
  tests only and the tool refuses them.
- `phase`: `full` (default) applies everything; `enrollment` makes only the app's enrollment flow, its two gates and
  the groups, and leaves every other flow and passkey step as it is. People can then enrol their app keys while
  they still sign in the old way, and the full rule is switched on in one step once everyone has a key (a cut-over
  with no mixed period on the new rule).
- A profile still missing a required value (for example production's release key) can be checked, never applied.

Events: every gate decision is an authentik event `custom_app_keys` with the gate, the result and the reason code
(for example `provider-refused`, `not-enrolled`, `format`, `untrusted-root`, `wrong-signing-key`; from P173
`tablet-not-for-qr`, `suspended`, `user-suspended`, `no-phone-key`, `no-session`, and for the ERP's calls `caller`,
`command`, `reason`; an accepted sign-in records its `device_class`). Admins read the
reason there; the app sees only the deny message (see `CONTRACT.md`).

Only this tool adds the "Unknown devices" type to a passkey step, and only where it also puts a gate: the copies of
`passkey-providers.json` (blueprint, invitation installer, first administrator) list Apple Passwords only.

## Tests

- `tests/test_app_keys.py`: the attestation check (formats, chain, roots, revocation, flags, AAGUID, package and
  digest, hardware, boot, biometric, challenge, origin, signature), the sign-in decision (records, Apple group,
  refused providers, code-only sign-in), invitations, settings and rendering.
- `test_native.py` (`configure_app_keys.sh ... native-test`): the rendered policies inside authentik, rolled back.
- `smoke.sh`: a self-made key through the real enrollment flow, an invitation through the API, and sign-ins with
  an unenrolled app-AAGUID key and a Google key, all refused; from P173 the ERP's calls through the command application's access check
  as an issuing account (status, suspend, lift, end second devices, refusals); a lost answer after the key step
  (the same session resumes at the attestation step, a new session finds the invitation spent), an enrolment given up
  after the key step (its key is removed when the next invitation is opened), and sign-ins with no, another person's and
  the person's own `userHandle` (no handle and the person's own pass on to the sign-in gate; another person's is
  refused at the passkey step). No handle is accepted since 18 December 2026 (owner): authentik's own flow page posts
  `userHandle: null` on every browser and QR sign-in, so requiring it refused them all.
- P173 in `tests/test_app_keys.py` (Devices): the counter's route, the four classes, a tablet never for QR, the claim
  only from the login record, suspension failing closed, the 4-hour end, the calls, the invitation purposes; in
  `test_native.py`: tablet and re-key enrolment, the classes through the real gate, one second device, the 4 hours,
  the claim in the ERP's ID token built by authentik, the calls, suspension at sign-in and at invitations, and that
  a policy test with a context of its own changes nothing.

`.github/workflows/full-rights-real.yml` runs `test_native.py` and `test_apply.py` on a throwaway authentik of the version we run.

On an authentik upgrade: run `native-test` and `smoke.sh` on the test service, and re-read the stage and model code
named in AUTHENTIK-29, AUTHENTIK-30 and AUTHENTIK-31.

## Licenses

- authentik — MIT (core; enterprise features separately licensed) — https://github.com/goauthentik/authentik
- py_webauthn (inside authentik; its bundled Google roots are read, nothing is copied) — BSD-3-Clause —
  https://github.com/duo-labs/py_webauthn
- cryptography (inside authentik) — Apache-2.0 or BSD-3-Clause — https://github.com/pyca/cryptography

This module's own code: AGPL-3.0-or-later (`LICENSE`).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent
test → production workflow and are accepted by the owner (see AGENTS.md).
