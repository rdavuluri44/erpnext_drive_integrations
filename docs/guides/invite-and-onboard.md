# Inviting a person, first sign-in, onboarding and recovery

> **Planned change (owner, 3 December 2026, P178, not built):** the sign-up code over WhatsApp is replaced; onboarding messages to outsiders go through the bot. See [Outside communication](outside-communication.md).

**State:** invitations with 1 to 5 attempts and passkey recovery are live. Onboarding in the phone app ("Request
access", the project manager's identity check, the admin's approval, a key held in the phone) is decided, not built
(P82). Last checked against the code: 1 December 2026 (main `00630bb`).

## 1. What it is for, and who uses it

A person gets access only through a passkey created from an invitation (today) or from an approved access request
in the phone app (when P82 is built). The system fixes the mail address and checks the passkey provider. Only
people can check that the person is who they say they are, and that the phone carries only their own fingerprints.

- **The person's manager or HR:** asks for access and confirms who the person is and which mail address is theirs.
- **The project manager:** checks the person and their phone in person, for onboarding and for every recovery.
- **The admin** (sign-in administrator): creates the invitation, or approves the request. Then gives the access each
  application needs.
- **The new person:** opens the link on their own device, creates the passkey, and signs in from the Desk.

## 2. Setting it up from scratch

1. Sign-in is set up as in [sign-in](sign-in.md), with the invitation companion installed. Both **Invite users**
   (the simple form) and **Invitations** (native management) must show under Flows and Stages.
2. The sign-in service's mail sender works: the SMTP-only sender account (see `docs/mail-smtp.md`), checked from the
   server and the worker without sending mail.
3. To offer 1 to 5 attempts, the site's `invite-mode.mjs` sets `attemptsAvailable`, after its invitation policies
   are updated. Without it, the form makes single-use links.
4. The invitation pages and mails use the deployment's brand and template prefix from the profile
   (`identity_brand`, `identity_template_prefix`).
5. On the test site, the test sign-in service has its own enrollment flow. Test invitations go to the
   administrator's mailbox, because made-up addresses receive no mail.
6. Check: invite a made-up account on the test site, open the link on a phone, create a passkey from an approved
   provider, sign in from the Desk, and see the link refused afterwards.

## 3. The workflow

**Inviting a person (today, SOP A1):**
1. The manager or HR sends the request: the person's full name and work mail address. A request from the person
   alone is not acted on.
2. The admin opens **Invite users**, chooses the person and the approved-user group, and chooses how many times the
   link may be opened (1 to 5, default 5; the fewest that is practical).
3. The link goes to the person's own work mail address only, never to a chat group, a ticket or a shared mailbox.
4. The admin tells the person, by phone or in person, to open the link on the device they will use, create the
   passkey in an approved provider, then sign in from the Desk (not through the link again).
5. After the person has signed in, the admin gives the access each application needs (see
   [roles and access](roles-and-access.md)). That is SOP [A7, a joiner's access](../sop/joiner-access.md).

**What the system enforces:**
- The link is tied to one mail address and one account.
- It expires, and it must have been made by an active administrator.
- An account that already has a passkey cannot use a first-time link.
- Each opening counts once.
- The link ends at the last attempt, or as soon as setup succeeds.

**Recovery after a lost device or passkey (today, SOP A2):**
1. The project manager meets the person, checks their phone in person, and confirms the request to the admin. A
   message, mail or call is never enough.
2. The admin notes who confirmed and when, then sends a **recovery** invitation from the same screen.
3. The person registers a new passkey from an approved provider.
4. The old keys are removed only after the new one has been registered **and used**. An abandoned recovery keeps
   the old keys, and a key added meanwhile is never removed.

**Onboarding in the phone app (decided, not built: P82, SOP A9 to A11):**
1. The person installs UNformat ERP and taps **Request access**: work mail, mobile number and a face photo (for the
   identity check only, never kept).
   - The mail address is verified by a 6-digit code from our own mail server, the mobile number by a 6-digit code
     over WhatsApp. Codes expire after 10 minutes, allow 5 tries, and can be asked again after 60 seconds.
   - The user name is the full mail address.
   - The app refuses phones without strong biometrics.
2. The project manager meets the person, compares them with an original identity document and the photo, and has
   every fingerprint and face that is not theirs removed from the phone.
3. The person confirms in writing that only their own fingerprints and face are enrolled. The proposal is to
   confirm it in the app with their own fingerprint, the project manager then ticking that they saw the list.
4. The project manager approves the identity, then the admin approves in the sign-in service.
5. The key is made in the phone's secure hardware, and the person is signed in.

**Re-onboarding** repeats steps 2 to 5. It is needed after 5 wrong fingerprints in a row, a key removed after
7 unused days, or a new, lost or replacement phone.

**Exceptions:**
- **The link expired or the attempts are used up:** make a new invitation. Never extend the old one.
- **Wrong device, or the passkey saved in the wrong provider:** use a recovery invitation.
- **The invitation reached the wrong person:** delete it at once. If a passkey was created, remove it, end the
  account's sessions and tell the owner.
- **No mail arrived:** check the sender account (SOP D1) before sending again.

## 4. The rules

| Rule | Who decided, when, why | Decision log |
|:--|:--|:--|
| Access only through a passkey created from an invitation tied to one mail address; the link is the proof of the mail address. | Owner, from the first sign-in design; the companion is part of the build since P49 (24 November 2026). | "Invitation controls are part of the Authentik build (P49)" |
| The administrator chooses 1 to 5 attempts per link, default 5; the link ends after the last attempt or when setup succeeds; 1 is a native single-use link. | Owner, 25 November 2026 (P78): a single-use link was consumed when opened, so one failed prompt meant a new invitation. | "Invitation links allow 1 to 5 attempts (P78)" |
| A request for access comes from the manager or HR, never from the person alone; the link goes only to the person's own work address. | Owner, SOP of 26 November 2026 (P96). | "Standard operating procedures are written alongside the build (P96)" |
| Recovery only after the project manager has checked the person's phone in person; nothing is re-issued on a message, mail or call. | Owner, 26 November 2026: recovery is the easiest way around a strong sign-in, so it gets the same in-person check as onboarding. | "Recovery only after the project manager checks the phone in person…" |
| Recovery removes the old keys only after the new key is registered and used; a key added meanwhile is kept. | Agent design, retained from the earlier integration and accepted with P49. | "Invitation controls are part of the Authentik build (P49)" |
| Onboarding: the person requests access in the app; the project manager checks identity in person; the admin approves; the key unlocks only with strong (Class 3) biometrics; 5 misses in a row erase it. | Owner, 26 November 2026 (P82): identity must be checked by someone who knows the person, and the key accepts every fingerprint on the phone. **Decided, not built.** | "Onboarding through the project manager and the admin; strong biometrics only; 5 misses erase the key (P82)" |
| Sign-up: first name required, surname optional; the user name is the mail address; 6-digit codes by our mail server and WhatsApp, 10 minutes, 5 tries, 60 s before a new one. | Owner, 27 November 2026 (P50, P82, P04). **Decided, not built.** | "Native app Phase 1 and sign-up…" |
| Adding a fingerprint or face destroys the key; removing one does not. | ~~Adding or removing destroys it~~: corrected after the trial on two phones (owner's yes, 26 November 2026). | "Correction: removing a fingerprint does not destroy an ERP Mobile key (P82)" |
| The person confirms that only their own fingerprints and face are enrolled, in the app with their fingerprint; kept while employed and 3 years after. | **Proposal, owner to confirm** (SOP, 26 November 2026). | — |
| The first administrator of a fresh sign-in service is chosen at setup (mail and name, no password, 24-hour passkey link); `akadmin` is switched off, not deleted. | Owner, 25 November 2026 (P77): deleting `akadmin` would reopen upstream's setup page. | "Choose the first administrator at setup; switch off `akadmin` (P77)" |

## 5. In the code

**Where:**
- `integrations/authentik/invite-recovery/`: the companion pages; `native_recovery.py` and the policies; the
  installer `install_native.py`; `recovery_guard.py`;
- `integrations/authentik/configuration.json`: the guard policies, with `MAX_ATTEMPTS = 5`, the approved providers
  and the recovery and enrollment flow slugs;
- `integrations/authentik/first-admin/`;
- `tools/sync_passkey_providers.py`;
- `docs/invitation-configuration.md`.

**Settings:**

| Setting | Default | Allowed | Who changes it |
|:--|:--|:--|:--|
| Attempts per invitation (in the form) | 5 | 1 to 5 | admin, per invitation |
| `attemptsAvailable` in the site's `invite-mode.mjs` | off | on once the policies are updated | operator |
| `appleGroup` in the site's `invite-mode.mjs` | Apple Passwords Exception | the same group as `apple_group` of the app-keys rule; under that rule nothing is sent to a person outside it | operator |
| Approved providers (`passkey-providers.json`) | the five listed in [sign-in](sign-in.md) | any list; every copy is rewritten by the sync tool, and a test fails on a difference | owner decides, operator applies by pull request |
| `identity_brand`, `identity_template_prefix` | `Cloud`, `cloud-` | the names the sign-in service's database refers to | operator |
| First administrator: `FIRST_ADMIN_EMAIL`, `FIRST_ADMIN_NAME`, `FIRST_ADMIN_YES`, `FIRST_ADMIN_BASE_URL` | asked at the terminal | — | operator |

**What the guards refuse** (each refusal sends the flow to a Deny stage):
- a link that is not expiring, expired, from a non-administrator, or for a different flow;
- a mail address that is not exactly one active approved account;
- an account with a passkey on a first-time link;
- a replacement key from a provider not on the list;
- a replacement registered before the recovery began, or never used.

**Tests:**
- `tests/test_invitation_configuration.py`;
- `invite-recovery/test_recovery_guard.py` and `test_invitations.mjs` (in CI);
- `invite-recovery/test_native.py` (on a throwaway sign-in service);
- `tests/test_first_admin.py`.

## 6. SOPs and related guides

- **SOPs:**
  - [invite a user](../sop/invite-a-user.md) (A1, A2);
  - [onboarding to UNformat ERP](../sop/onboarding-identity-and-biometrics.md) (A9, A10, A11; draft, applies when
    built);
  - [first administrator and emergency sign-in](../sop/first-administrator-and-emergency-sign-in.md) (A3);
  - [a joiner's access, application by application](../sop/joiner-access.md) (A7).
- **Guides:** [sign-in](sign-in.md), [roles and access](roles-and-access.md), [leavers](leavers.md).
- **Work items:** P25 (real device and mail acceptance, open), P49, P77, P78, P79, P82, P96.
