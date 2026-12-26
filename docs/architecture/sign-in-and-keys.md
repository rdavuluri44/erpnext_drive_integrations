# Sign-in and keys

Guides: [sign-in](../guides/sign-in.md), [device and presence](../guides/device-and-presence.md),
[inviting and onboarding](../guides/invite-and-onboard.md), [leavers](../guides/leavers.md). SOPs:
[app key and re-key](../sop/app-key-enrolment-and-rekey.md), [second devices](../sop/second-devices.md),
[lost phone](../sop/lost-phone-end-all-sessions.md), [block a person](../sop/block-a-person-now.md).

## What it does for a person

They ask for access on the phone, get one key in the phone's secure hardware, and use one fingerprint to sign in on the
phone and, by QR code, on a computer. The same fingerprint opens the locked app.

## Entry files

- App, `core`: `SignIn.kt` (the sign-in's paths, its limits, the known contracts), `AuthFlow.kt`, `WebAuthn.kt`,
  `Signup.kt`, `StartAgain.kt`, `AccessWatch.kt` (when a changed access is read again, P396), `Lock.kt` (when it locks),
  `Seal.kt` (how things are sealed), `Hybrid.kt` (QR sign-in).
- App, Android: `Account.kt` (sign-in, renewal, start answer, wipe), `AppKey.kt` (the passkey), `KeyFlow.kt`,
  `SignUp.kt`, `PhoneLock.kt` (the lock and its key), `Safe.kt` (sealed storage), `SendSafe.kt` (the second, smaller one).
- The app's own update (P384): core `SelfUpdate.kt` (its rules, path table and sentences), app `AppUpdate.kt` (the
  download, the checks, Android's installer) and `UpdateCard.kt` (the card and its buttons).
- Server: `portal/sso.py` (sessions, sign-out), `portal/mobile.py` (the app's tokens tied to the passkey session),
  `portal/native_app.py` (the app's client and link file), `custom_hr/presence.py` with `custom_hr/presence_rules.py`
  (which device may do what), `custom_hr/signin_service.py`, `custom_hr/kill_switch.py`, `custom_hr/app_start.py` and
  `custom_hr/handshake.py` (the start answer), `custom_hr/access_number.py` (its number for the person's access),
  `phone_app/signup.py` (access and re-key). `presence_hooks.py` loads
  whatever features a site switches off.
- Sign-in service: `integrations/authentik`.

## Server functions

- Start: `custom_hr.api.bootstrap` (who the person is, settings, what the app shows, the contract).
- Sessions: `custom_hr.api.my_sessions`, `custom_hr.api.end_other_sessions`, `custom_hr.api.tablet_allow`.
- Access and re-key: `phone_app.mobile_signup.request`, `phone_app.mobile_signup.status`,
  `phone_app.mobile_signup.confirm_identity`, `phone_app.mobile_signup.approve`,
  `phone_app.mobile_signup.rekey_request`, `phone_app.mobile_signup.rekey_face`, `phone_app.mobile_signup.confirm_rekey`.
- The sign-in itself uses the framework's own OAuth calls (code with PKCE, a public client without a secret).

## Records

`Native Sign-in Settings`, `Phone Sign-up Request`, `Phone Sign-up Settings`, `Phone App Settings`, `Presence Incident`,
`Promoter Exemption`, `Phone Send Token`; the framework's OAuth Bearer Token. Keys and passkeys are kept by the sign-in service.

## Kept on the phone

The passkey and the lock's key, both in the phone's keystore and never exported; the sign-in's tokens in the sealed
file; who was signed in, the lock's numbers and times. Android's backup is off for all of it. `Account.wipe` lists
everything a sign-out, a key erase or a deactivation removes.

## Roles

Everyone signs in the same way. The project manager confirms who a new person is, the admin (System Manager) approves
([roles and access](../guides/roles-and-access.md)).

## Rules that must not be broken

- The key never leaves the phone, needs a strong fingerprint or face for every use, and dies when a new one is added (P82).
- One phone per person, a tablet only where the admin allows it; computers sign in by QR. Verify, approve and pay happen on
  the key phone (P172, P173).
- A renewal token works once; any other reuse ends that sign-in (P216).
- Days without contact hide and lock; they do not wipe (P158, N31(b)).
- A new phone or a new fingerprint goes through the re-key, and the server decides it, never the phone (P172, P217).
- A signature's first line names its use, and is the same on the phone and on the server; one is never accepted for another (P217).

## Tests

`tests/portal/test_mobile.py`, `tests/portal/test_native_app.py`, `tests/test_phone_signup.py`,
`tests/test_presence_rules.py`, `tests/test_presence_gates.py`, `tests/test_kill_switch.py`,
`tests/test_native_bootstrap.py`, `tests/test_mobile_contract.py`; in the app `SignInTest.kt`, `AccountTest.kt`,
`AppKeyTest.kt`, `PhoneLockTest.kt`, `LockTest.kt`, `SealTest.kt`, `SignUpTest.kt`, `WebAuthnTest.kt`.

## What breaks if you change it

- **What a person may do:** a new fact of the start answer about the person belongs in `custom_hr/access_number.py` too, or an
  open app finds its change only at the next start answer (P396).
- **The start answer:** every screen is chosen from it. A changed field renews the contract (`custom_hr/contract.py`), and
  the app's contract lists follow, or older and newer versions hide features.
- **The sealed files or the lock's key:** unsent work, chat, mail and faces are sealed with the same key. A change without
  a way for what is already stored loses it.
- **The signed text of a key's use:** decisions, late saves and zones are refused until both sides agree again.
- **Something new kept on the phone** belongs in the list at `Account.wipe`, in the same pull request.
- Chat and Mail have their own sign-in and session (`ChatLink.kt`, `MailLink.kt`), and are only in test builds and the phone
  test's release (P387).
