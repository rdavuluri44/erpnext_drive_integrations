# The phone app (UNformat ERP)

Every decision behind the phone app and its server side, in the six-part layout of the workflow guides ("Every
decision written down", owner, 1 December 2026; P162). The app's own code and build guide are in `mobile-native/`;
this guide covers what the server and the people around the app must know. Field attendance itself is in
[field attendance](field-attendance.md).

## 1. What it is for, and who uses it

**One app** (owner and management, 1 December 2026: "its only one app. not two") for every employee: what a person's
roles allow on the web, they can do in the app (owner, 22 November 2026). The face part is an add-on download for the
people who mark attendance or register faces. Used by every employee; built by the developer (the colleague's team);
set up by the admin; signed by the owner with the owner's release key (owner, 12 December 2026, P228; replaces "my
colleague signs the app and we exchange the keys after the development", 1 December 2026).

## 2. Setting it up from scratch

1. **The sign-in client and the app link** ([native app link](../sop/native-app-link.md)): the private profile names
   the app's client ID, package (`in.unformat.erp`) and signing-key fingerprints; the migrate makes the OAuth client
   by code and the server answers `/.well-known/assetlinks.json`.
2. **The release key** ([app signing](../sop/app-signing.md), P228): the owner makes it once and keeps it in their
   password manager; its SHA-256 goes, before the pilot, into production's attestation setting and `assetlinks.json`
   in the same deploy. Release builds come from the private repository's build from `main`; the owner signs them on
   their own computer with `tools/sign_app_release.sh`. Developers' computers make test builds only.
3. **The minimum version** (`mobile_minimum_app_version`), raised when a release needs it.
4. **Phones that mark attendance:** [field phones](../sop/field-phones.md).
5. **The test site:** the test client, made-up accounts per role and the debug key's fingerprint (private
   handover).

## 3. The workflow

1. The person installs the app and signs in once in the phone's browser through the sign-in service (passkey); the
   app gets its token by PKCE S256 and returns through the verified link.
2. `bootstrap` tells the app who the person is, what they may do at each site, the server's version and clock, and
   the settings.
3. The app works offline within its limits, keeps every save in an outbox with its request ID, and sends it again
   until the server answers; a resend gets the first answer back.
4. An older app is told "update needed"; a restored server is noticed by the restore marker.

## 4. The rules (logic)

- **Native, not a web app:** the Android app is rebuilt in Kotlin with Jetpack Compose (developer, agreed by the
  owner, 26 and 27 November 2026); ~~the Expo app~~ stays only until the native one does everything it does; ~~an
  offline web app~~ (P23) is not built (26 November 2026).
- **Built like a production app** (owner, 22 November 2026: not "vibe-coded"): one build loop for every screen, with a
  second review by a different model for sign-in, security, payments and personal data (owner, 26 November 2026;
  P100).
- **Its name and ID:** "UNformat ERP", app ID `in.unformat.erp` from `brand.json` (owner, 28 November 2026).
- **Its places:** Cockpit, Tasks, Inbox, Chat, More, opening on Cockpit (owner, 29 November 2026); ~~Today, Inbox,
  My HR, Menu~~ (22 November 2026). Cockpit's figures are ERPNext's own number cards, read as the person (owner,
  1 December 2026).
- **Settings, not fixed values** (developer and owner, 30 November 2026): every operational choice is a server
  setting with a default; fixed in the app: every decision for someone else is signed with the fingerprint, and the
  lock stays within 1 to 30 minutes away, 3 to 10 misses, 1 to 24 hours without a connection.
- **The lock and the offline window** (owner, 27 November 2026): the fingerprint again after 3 minutes away, 5 misses,
  12 hours without a connection; photos kept offline at most 200 MB and 7 days, of the person's own sites.
- **Sign-up** (owner, 27 November 2026): the user name is the full mail address; 6-digit codes by our own mail and
  WhatsApp, 10 minutes, 5 tries, a new one after 60 seconds.
- **Sign-in** (owner, 30 November 2026; P134): the app's OAuth client is made by code, public, PKCE S256 required;
  a native sign-in lasts at most 30 days from the passkey (owner, 1 December 2026; setting 1 to 90).
- **HR's requests for other people** (P283; Q6 on #383, 15 December 2026; decided by the owner, 16 December 2026): in "People in HR", HR asks for a day off for
  holiday work (compensatory leave), on-duty or work-from-home days (attendance request) or a shift for a person, each
  with the fingerprint and a reason; the person's approver on record who is HR (HR when none, and for a shift) approves or rejects it under "Requests waiting for a decision" on HR's home (an approver without an HR role cannot yet: open for the owner); a waiting request HR does not decide says why, without buttons;
  the one who asked never decides it (and never submits a day off or an attendance request on the Desk either). A
  rejected request is kept, with the reason (the person reads it on their day off or attendance request; on a shift,
  only with the Employee role, else HR reads it). Only the one who asked withdraws a request
  not decided yet; a decided one is cancelled by the one who decides it. Never on one's own or the owner's record, never twice for the same days,
  no attendance request or shift on days payroll is done (a day off for holiday work is allowed), no attendance request
  for a field worker, work from home only on approved work-from-home days. Calls: `custom_hr/API.md`
  "HR's requests for other people".

- **HR's work for other people** (developer, 14 December 2026; P282; decided by the owner, 16 December 2026): HR asks for leave for an employee and withdraws or
  cancels it, marks or corrects an office employee's day, and changes an employee's emergency contact and addresses,
  each as a signed decision on the key phone with a reason, never on their own record, and never for a field worker's
  attendance (the site's marking and the exception path stay the only way). Calls: `custom_hr/API.md` "HR's work for
  other people". The owner's answers on #383 (15 December 2026): HR also gives leave days (Leave Allocation) and changes
  an employee's mobile and personal mail; a mobile another active employee has is refused (one number, one person),
  and after a new mobile the person verifies it with "Verify my number" in More (a duplicate mobile is refused on the
  Desk too). Marking and correcting days on the phone waits for the owner's switch `hr_attendance_on_phone` (off by
  default: HR marks days on the computer's Attendance screen); Work From Home only on an approved work-from-home day.
  The owner's records are never changed from the phone. The HR person who asked for a leave for someone never
  approves it, on the phone or the Desk. A write made without signal and sent later is marked "made offline at
  <time>" in the Activity Log. Guide [HR acting for someone](hr-writes.md); every text in [the texts](hr-writes-texts.md).
- **Site entry and exit times for a missed check-in** (owner, 17 December 2026; P288; agreed on #225): on the key
  phone of a person who checks themselves in, only while the owner's switch `fence_times` is on and the person allowed
  location "all the time", the phone's geofencing notes when it entered and left the person's own site, during the
  shift and its margin; never a position or a route. Kept 45 days (`fence_keep_days`), then deleted. "I was at the site
  but missed my check-in" in HR sends an attendance request the approver decides with that day's times. Guide
  [site entry and exit times](fence-times.md); every text in [the texts](fence-times-texts.md).
- **The contract and the version** (owner, 27 November 2026; P104): the server answers a fingerprint of the calls
  the app uses and the minimum version; the app shows "update needed"; the server refuses no call by version.
- **Every save once** (owner and management, 1 December 2026: "like how Razorpay works"; P103, P157): a request ID on
  every write, a resend gets the first answer, the same ID with other content is refused.
- **First-release server points** (owner, 1 December 2026; P158): codes on every refusal, the app version on every
  saved entry, the server's clock and time zone, the restore marker, HR and the admin without an Employee record,
  real memberships per site.
- **Alerts** carry a sort and a mark, never the document or the site (owner, 28 November 2026); the rules are in the
  notifications guide on the documentation branch.
- **A late removal never takes a newer alert away** (2 December 2026, S5 on #225): every alert and removal for a
  mark carries `seq`, the order of its waiting record; the phone ignores a removal lower than the alert it shows.
  Why: a removal goes at normal priority and an alert at high, so a removal can arrive after the thing waited again.
- **Settings have fixed types** (2 December 2026, S1): yes/no settings are the words `"yes"` and `"no"`, numbers
  are JSON numbers; the table is in `custom_hr/API.md`, held to the code by a test.
- **Offline and on a lost phone** (owner, 23 to 29 November 2026): an offline entry goes to the approvers and nothing
  is kept longer than a day; deciding waits for a connection; payslips and leave are never kept on the phone, and are
  not shown in screenshots or the app switcher; attachments open inside the app, and "Save to phone" is a setting,
  off by default, that only the admin switches on.
- **The approvals Inbox** (owner, 23 November 2026): longest waiting first, amber after 1 day and red after 2.
- **No Allow/Deny screen for our own app** (owner, 21 November 2026, on the test client; made by code with no consent
  page wherever the app is live, 30 November 2026).
- **Computer sign-in by QR** (owner, 26 November 2026; P82, not built): through our own app on every phone, keeping
  the Bluetooth check, over the public relay the standard names (Google's); an unused phone key is removed after the
  days the admin sets per group (default 7). The independent security review by a second model (Codex) comes before
  any real sign-in and is the first step of building it. Adding a fingerprint destroys the app's key; removing one
  does not (the correction of 26 November 2026: the record first said "adding or removing").
- **The approvals in the app** (owner, 28 November 2026): Approve and Reject, the workflow's own actions for other
  ERPNext approvals; delegation is a work item of its own (P110); proof that a fingerprint was used, for every
  decision, waits for P82.
- **Faces on the phone** only on an attested company phone, only the person's own sites' faces, sealed to its key
  (owner, 1 December 2026; P135, P159).

- **Crash reports go only to our own server, with nothing personal kept** (owner and management, 1 December 2026;
  P150): only the listed fields, the stack trace's code lines (messages cut), times rounded to the hour, the sender
  not stored; signed-in app users only; alerts to the admin inbox for a new kind of crash and for rising crashes.
  Settings on App Crash Settings (`docs/sop/phone-app-settings.md` step 5).
- **Cockpit's figures are ERPNext's own Number Cards, read as the person** (owner, 1 December 2026, S7): our call only
  lists which cards a role sees (Cockpit Settings); a Custom card calls only a method the admin listed.
- **Leave from the phone, own requests only** (P145, P237; S-A on #225, 13 December 2026): the person asks for leave,
  reads their own requests and withdraws one still Open, on Frappe HR's own Leave Application as themselves; the
  employee is always their own, a resend never makes two (`request_id`), a request made without signal goes later
  (late save); an approved leave is cancelled by the leave approver or HR. Own check-ins are read by month and the
  team sheet in pages of 500, so nothing needs the web because of a size limit.

- **The home in one answer** (P297, 19 December 2026): on opening, and when the server says its home changed, the
  app asks `app_home` once instead of Cockpit's cards, each count, the Inbox and the bell separately. Every part
  comes from the call the app used before, run as the person, so the business system's permissions decide as
  before; only a count carries a figure there (any other card, an amount, the app reads itself). The Inbox and the
  bell are kept per person in the system's own cache for at most 60 seconds and dropped at once when they change:
  a decision waiting or closed (the notification service), a bell notice, notices marked read in the app. A decision
  also drops the requester's: the document's maker and, when it has an employee (leave entered by HR), that
  employee's user. Cockpit's counts are kept 10 seconds and not dropped by changes, so a morning of check-ins does
  not recompute everyone's home; they are at most 10 seconds old. The app sends the versions it holds and gets back
  only the parts that changed. When a person's home is dropped, their phone gets a data message `home_changed` that
  carries nothing else, at normal priority (it shows nothing), at most one every 10 seconds; a change inside that
  window gets one more message at the next minute's run, so the last change always reaches the phone. Notices
  marked read on the Desk (the business system's own bell) are at most 60 seconds old in the app.
- **The locked phone** (MD, 18 December 2026): with its send-only token the background check may read only how many
  decisions wait and each one's mark (`waiting` answers `{count, items: [{mark}]}` then); `app_home` needs the open
  app.

## 5. In the code

- **Server:** `custom_hr/api.py` (`bootstrap`), `custom_hr/contract.py` (the fingerprint, tested by
  `tests/test_mobile_contract.py`), `custom_hr/handshake.py` (version and clock), `custom_hr/request_log.py`
  (`once`, `request_status`), `custom_hr/face_phone.py` (attestation, the face part), `portal/native_app.py` and
  `portal/mobile.py` (the OAuth client, the app link, the token gate), `mobile_push/` (alerts), `phone_app/home.py`
  (`app_home`, tested by `tests/test_app_home.py`).
- **Calls the app makes:** `bootstrap`, `request_status`, the field attendance calls, `face_phone_challenge`,
  `face_phone_register`, `face_phone_status`, `face_download`, `face_sync`, `face_reregistration_request`,
  `face_standing`, `face_addon_manifest`, `face_addon_file`, `leave_apply`, `leave_cancel`, `my_leave`, the team tasks
  and Inbox calls, the notification and push calls. Answers and codes: `custom_hr/API.md`.
- **Codes the app handles:** `no_access` (403), `account_disabled` (401, a disabled user, in the body and in the header `X-Unformat-Code`; the app wipes the faces it holds only on this code, never on a 401 without it), `sign_in_expired` (401), `refresh_reused` (401, P216: an old renewal token was used again after its newer pair; the sign-in was ended for safety, the person signs in again), `refresh_raced` (401, P216: another renewal of the same token won; ignored when the app's other request holds the new pair), `client_revoked` (401, P216: the app may not sign in now; nothing was ended, the app tries again later), `in_progress` (409), `request_id_used`,
  `limit_reached` (429), `phone_not_registered`, `phone_not_attested`, `phone_revoked`, `phone_key_unsupported`,
  `face_part_not_granted`, `attestation_list_stale`, `challenge_expired`, `phone_sync_too_old`, `offline_too_old`,
  `clock_invalid`, `mock_location`, and the attendance codes in [field attendance](field-attendance.md).
- **Release signing (P228):** `tools/sign_app_release.sh` (refuses: a file whose SHA-256 is not the build's, a
  commit not on `main`, a `-test` version, a key item without exactly one key store, a result without exactly one
  signer or without a v2 or v3 signature); tested by `tests/test_sign_app_release.py`. The unsigned build: the private
  repository's workflow "App release build (P228)".
- **Settings:**

| Where | Setting | Default | Range |
|:--|:--|:--|:--|
| Site setting | `mobile_minimum_app_version` | none (`0.0.0`) | `number.number.number` |
| Native Sign-in Settings (owner) | maximum age of a native sign-in | 30 days | 1 to 90 |
| Field Face Settings (owner) | `days_without_sync_stop`, `days_without_contact_wipe`, `attestation_list_max_days` | 2, 7, 3 | 1 to 3, 1 to 30, 1 to 14 |
| The app (`core` `AppSettings`), until `bootstrap.settings` (P141) | lock minutes away, misses, hours offline | 3, 5, 12 | 1 to 30, 3 to 10, 1 to 24 |

## 6. SOPs and related guides

- SOPs: [app signing](../sop/app-signing.md), [app release](../sop/app-release.md), [native app link](../sop/native-app-link.md), [field phones](../sop/field-phones.md),
  [own check-in](../sop/own-check-in.md), [team capture](../sop/team-capture.md),
  [onboarding](../sop/onboarding-identity-and-biometrics.md), [leavers](../sop/leaver-offboarding.md), and "how we use
  the system" (the developer's, being rewritten on #212).
- Guides: [field attendance](field-attendance.md); sign-in and notifications on the documentation branch (#230);
  [test reports from test phones](test-phone-reports.md) (P331, test site only).
- Work items: P50, P82, P100, P103, P104, P110, P134, P135, P141, P142, P143, P150, P157, P158.
