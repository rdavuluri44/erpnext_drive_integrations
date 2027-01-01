# The phone's key: enrolment, replacement and removal (A18)

**Status:** partly: in use on the test sign-in service since 2 December 2026; production applies when P82's
production step is done · **Owner of this SOP:** admin · **Last reviewed:** 1 January 2027

The workflow and its rules are in the guide [sign-in](../guides/sign-in.md); the technical rule is in
`integrations/authentik/app-keys/README.md`.

## Purpose

A person signs in only with the key our phone app made on their own phone (or with Apple Passwords if they are in
the Apple exception group). The sign-in service checks the key itself, but three things depend on a person: that
the invitation goes to the right person, that a lost or replaced phone's key is gone, and that a refused key is
understood before anyone retries. Skipped, a key stays on a phone nobody controls, or a person retries a phone that
can never be accepted.

## Who

- **Admin** (sign-in administrator): checks the person's account, reads the sign-in service's events, removes keys
  and ends sessions.
- **Project manager:** confirms the person and their phone in person (onboarding SOP, steps 2 to 5).
- **The ERP's sign-up service:** issues the app's one-time invitation after both approvals (automatic).
- **Employee:** enrols on their own phone.

## When

- A new person has passed onboarding ([onboarding](onboarding-identity-and-biometrics.md), steps 1 to 5).
- A person has a new or replacement phone, or the app erased its key after 5 misses in a row.
- A phone is lost or stolen, or a person leaves.
- The app shows "APP_KEY_REFUSED", "APP_KEY_INVITATION_REFUSED" or "APP_KEY_SIGNIN_REFUSED".

## Steps

**Enrolment (new person or new phone):**
1. Check in the sign-in service that the person's account exists, is active, has their full mail address as user
   name and mail address, and is in the approved-user group. The enrollment never creates an account.
2. The project manager's and your approval in the ERP release the app's invitation: it works once and for at most
   24 hours, and goes straight to the person's app. Never send an invitation by chat or mail.
3. The person opens the app and confirms with their fingerprint or face. Nothing else is asked.
4. Check the person in the sign-in service (Directory, Users, the person, MFA authenticators): **exactly one** "ERP
   Mobile phone key", plus their Apple Passwords key only if they are in the Apple group. The event log shows an
   `app_keys` event "enrolled, accepted" for them.

**Replacement (new, replaced or erased phone):**
5. Run steps 1 to 4 again, after the project manager's check of the new phone in person. The new key replaces the old
   one by itself at the moment it is enrolled; check that only the new one remains.
6. For a lost or stolen phone, end all of the person's sessions in the sign-in service at once, before the new phone
   is enrolled.

**Removal (lost phone with no replacement yet, leaver):**
7. Delete the person's "ERP Mobile phone key" in the sign-in service and end all their sessions. A leaver's keys go as
   part of the [leavers](leaver-offboarding.md) procedure.

**Suspending an administrator:** the ERP cannot do it. Another administrator switches the account off in the sign-in service
and ends its sessions there.

**A refused key:**
8. Open the sign-in service's events, filter on `app_keys` and the person, and read the reason code. Then:
   - `bootloader-unlocked`, `boot-state`, `not-secure-hardware`, `revoked`: this phone can never hold the key; the
     person needs another phone.
   - `wrong-signing-key`, `wrong-app`: the app is not our official build; the person installs it again from the
     download page.
   - `biometric-not-required`, `backup-eligible`, `format`, `aaguid`: the app made the key the wrong way; tell the
     maintainer, with the code (no personal data).
   - `invitation-expired`, `invitation-too-long`, `invitation-not-single-use`: ask the ERP's sign-up service for a new
     invitation; the person does nothing.
   - `user-unknown`, `user-not-allowed`: fix the account (step 1) first.
   - `user-protected`: the person is an administrator; only an administrator may invite them: make the invitation
     yourself, after the same in-person check. Where nobody holds full rights in daily work, ask for a window of them
     first ([full rights](../guides/full-rights.md)); the invitation also counts after the window.
   - `revocation-list-unavailable`: Google's list could not be read; try again later, and tell the operator if it
     lasts more than an hour.

## Checks

- Every person has at most one ERP Mobile phone key.
- Nobody outside the Apple exception group signs in with Apple Passwords (the sign-in service refuses it; the group
  is checked in [sign-in groups](sign-in-groups.md)).
- After a lost or stolen phone, the person has no session older than the report.

## Record

The sign-in service keeps every enrolment, refusal and sign-in decision as an `app_keys` event (with the reason
code), and every key deletion as a model event. For a lost or stolen phone, write the date, the person's role and
what was removed in the private operations repository.

## When it goes wrong

- **The person cannot enrol and the code does not explain it:** tell the operator; on the test service the events
  are read by the developers' contact.
- **Everyone is refused at once:** the sign-in rule or its settings changed. The operator checks with
  `configure_app_keys.sh <server> <profile> check` and, if needed, rolls back with the latest before-state file
  (`rollback`).
- **An administrator is locked out:** the administrators' recovery link (A3, [first administrator and emergency
  sign-in](first-administrator-and-emergency-sign-in.md)) is outside this rule and stays the backup door.

## Private companion

The sign-in hosts, the real name of the Apple exception group, and where the before-state files are kept.
