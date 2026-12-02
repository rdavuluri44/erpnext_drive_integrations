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

### Why the attestation is sent twice

authentik keeps only the first attestation certificate and not the attestation format, and its own check of a
"packed" attestation accepts any certificate chain. So what authentik stores cannot prove where a key came from: a
self-made "packed" attestation can carry a copy of an Android certificate. The app therefore hands the same
attestation object and client data to the flow's next step as well, and the enrolled gate checks them in full
against the key authentik just stored (same credential, same public key, same certificate). See
`docs/upstream-customizations.md`, AUTHENTIK-16 and AUTHENTIK-17.

## Contents

- `app_keys.py`: the rule. Rendered into four authentik expression policies (`<namespace>-signin`, `-setup`,
  `-invitation`, `-enrolled`): pure checks first (tested offline), the authentik part last.
- `configure_app_keys.py` and `configure_app_keys.sh`: check, dump, apply, rollback and inspect (one person's keys,
  what was stored and verified, their last decisions) through `ak shell`.
- `app-keys.example.json`: a profile with every setting.
- `CONTRACT.md`: exactly what the app sends, and what the ERP's sign-up service sends.
- `test_native.py`: the gates inside a real authentik, in a transaction that is rolled back.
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
3. **Sign-ins that never meet a flow are closed:** no proxy provider reads a password or token from the
   Authorization header (`intercept_header_auth` off); people's app passwords and API tokens are deleted
   (administrators' tokens and service accounts stay, and `check` lists them); and, unless the profile sets
   `end_existing_sign_ins` to false, every sign-in made before the rule ends (sessions, people's OAuth tokens, flow
   tokens).
4. **The app's enrollment flow** (`erp-mobile-enrollment`): invitation (10), invitation gate (15), the key (20), the
   attestation step (30, two text fields the app fills), enrolled gate (40). No sign-in at the end: the app signs in
   with the new key right after. The previous phone key of the person is removed when the new one is recorded (one
   phone per person).
5. **Two groups**, made empty if missing: the Apple exception group and the invitation issuers.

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
4. `configure_app_keys.sh <container> <profile> apply <backup dir>`: saves a full dump and the before-state,
   root-only, then applies. `rollback <before file>` restores the before-state.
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
| `exempt_flows` | none | slug: reason | flows outside the rule (federated sign-in whose upstream applies its own rule, a closed first-run page) |
| `setup_login_flows` | none | slug: reason | flows that sign in right after a new key, which their setup gate checks (an administrator's bootstrap link) |
| `protected_groups` | `["authentik Admins"]` | group names | people in these groups (and every administrator) get an app key only through an administrator's invitation |

Outside `settings`:

- `expect_base_url` (optional): the tool refuses to run on any other instance.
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
(for example `provider-refused`, `not-enrolled`, `format`, `untrusted-root`, `wrong-signing-key`). Admins read the
reason there; the app sees only the deny message (see `CONTRACT.md`).

Only this tool adds the "Unknown devices" type to a passkey step, and only where it also puts a gate: the copies of
`passkey-providers.json` (blueprint, invitation installer, first administrator) list Apple Passwords only.

## Tests

- `tests/test_app_keys.py`: the attestation check (formats, chain, roots, revocation, flags, AAGUID, package and
  digest, hardware, boot, biometric, challenge, origin, signature), the sign-in decision (records, Apple group,
  refused providers, code-only sign-in), invitations, settings and rendering.
- `test_native.py` (`configure_app_keys.sh ... native-test`): the rendered policies inside authentik, rolled back.
- `smoke.sh`: a self-made key through the real enrollment flow, an invitation through the API, and sign-ins with
  an unenrolled app-AAGUID key and a Google key, all refused.

On an authentik upgrade: run `native-test` and `smoke.sh` on the test service, and re-read the stage and model code
named in AUTHENTIK-16 and AUTHENTIK-17.

## Licenses

- authentik — MIT (core; enterprise features separately licensed) — https://github.com/goauthentik/authentik
- py_webauthn (inside authentik; its bundled Google roots are read, nothing is copied) — BSD-3-Clause —
  https://github.com/duo-labs/py_webauthn
- cryptography (inside authentik) — Apache-2.0 or BSD-3-Clause — https://github.com/pyca/cryptography

This module's own code: AGPL-3.0-or-later (`LICENSE`).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent
test → production workflow and are accepted by the owner (see AGENTS.md).
