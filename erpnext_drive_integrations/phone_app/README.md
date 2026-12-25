# Phone app server parts

## Purpose

What the phone app needs from the server that is not attendance (P150; owner, 1 December 2026):

- **Crash reports**, received only on our own server, with no personal data.
- **Cockpit cards**: which of ERPNext's own Number Cards each role sees on the phone's Cockpit. The figures are read
  through ERPNext's own call, as the signed-in person.
- **Phone sign-up** (P82; owner, 26 November and 2 December 2026): "Request access" in the app, the project manager's
  identity check, the admin's approval, and the single-use invitation the app enrols its key with; and the **re-key**
  (P172, owner, 2 December 2026) for a person who had a key: the server's live face check, then the project manager's
  confirmation.
- **Reports from phones** (P331; owner and the MD, 21 December 2026): the app's own log and one screen picture, read
  only by the agents' reader account.

## Contents

- `api.py`: the two calls (`report_crash`, `cockpit_cards`), part of the contract fingerprint (`custom_hr/contract.py`).
- `crash_rules.py` and `cockpit_rules.py`: the rules without Frappe, with every default and range in one place.
- `crash.py` and `cockpit.py`: storing, counting, alerting and cleaning up, and the card list, on the site.
- `mobile_signup.py`: the sign-up calls (`request`, `status`, `pending`, `detail`, `confirm_identity`, `approve`,
  `refuse`, and the re-key's `rekey_request`, `rekey_cue`, `rekey_face`, `confirm_rekey`), also part of the contract
  fingerprint; `signup.py` (on the site), `signup_rules.py` (the rules without
  Frappe, with every default and range) and `signup_authentik.py` (the sign-in service's API).
- `vendor_check.py` and `www/verify_my_number.*`: a vendor's number check from a public web page (P184), two open
  calls; see "A vendor's number check, without the app".
- `number_check_rules.py` (the rules without Frappe) and `number_check.py` (on the site): the mobile number check by
  reverse SMS (P184). Its calls for the app are in `api.py` (`number_check_start`, `number_check_status`,
  `number_checks_pending`, `number_check_in_person`, a receiver phone's `number_check_receive` and
  `number_check_receiver_beat`, and the admin's `number_check_receiver_test`, `admin_number_check_receivers`,
  `number_check_receiver_add` and `number_check_receiver_remove`), part of the contract fingerprint.
- `doctype/`: **App Crash Report**, **App Crash Settings**, **Cockpit Settings** and its row **Cockpit Card**;
  **Phone Sign-up Request** and **Phone Sign-up Settings**; **Phone Number Check**.
- `test_report_rules.py` (the rules without Frappe) and `test_reports.py` (on the site): reports from phones (P331);
  the upload `upload_test_report` is in `api.py` (part of the contract fingerprint), the reader's calls are not.
- `speed_rules.py` (without Frappe): speed records from phones (P336), taken by the same upload and `test_reports.py`.
- `hooks.py`: the hourly "rising" check, the daily clean-up, and making the default cards at migrate. The sign-up sweep
  (every 5 minutes) is registered in the app's `hooks.py`, outside the feature switch.

## Requirements

Frappe and ERPNext as for the rest of this app. The admin inbox module (`admin_alerts`) for the alerts: without it,
reports are still stored and nothing fails. HRMS for the leave and employee cards, which are left out when it is not
installed.
Phone sign-up also uses custom-hr (the field sites and their project managers, the request log), the notification
service (the Inbox) and the sign-in service (authentik) with the enrolment flow `erp-mobile-enrollment`.

## Reuse

Any Frappe site can use it. Crash reports need nothing else. The card list works with any Number Card a site has, and
the defaults that name this app's records are made only where those records exist.

## Configuration

- Feature switch: `phone_app` in `cloud_features` (on unless set to `false`). Frappe module: **Phone App**.
- `bench --site <site> migrate` creates the records and the default cards.
- The settings are below: **App Crash Settings** and **Cockpit Settings**, both admin only.

## Crash reports

`POST /api/method/erpnext_drive_integrations.phone_app.api.report_crash` with `report` (a JSON object), signed in
with an account that uses the app: a desk account (System User) that is an employee or holds one of the app's roles
(Field Supervisor, Field Attendance Verifier, Field Attendance Approver, HR Manager, HR User, Accounts Manager,
System Manager).
Website and portal accounts are refused (`not_allowed`). The app keeps a report from before sign-in and sends it after
the person signs in: there is no open endpoint.

| Field | Need | What |
|:--|:--|:--|
| `report_id` | yes | a UUID the app makes for this report; a resend with the same ID answers `repeated: true` |
| `kind` | no | `crash` (default), `anr` or `native` |
| `app_version` | yes | for example `0.4.1+ab12cd` (letters, digits, `. + _ -`, up to 40) |
| `app_build` | no | the version code, a whole number below 2^31 |
| `android_sdk` | yes | the Android API level, 21 to 60 |
| `device` | no | `Build.MANUFACTURER` + " " + `Build.MODEL` only, for example `Samsung SM-A155F`; never the device name the person set, nor the Bluetooth name |
| `occurred_at` | yes | ISO 8601 with a zone, for example `2026-12-01T10:15:00Z`; stored rounded down to the hour |
| `screen` | no | the screen's code name, for example `team.mark`; no number of three or more digits (it could be an ID) |
| `stack` | yes | the stack trace |

**Nothing personal is kept:**
- Any other field is refused (`crash_field_not_allowed`).
- Of the stack, only lines that name code are kept: the exception's class (only as the first line or after
  "Caused by:" or "Suppressed:"), the frames and native frames. Messages are cut after the class name, and every other
  line is dropped (the count of dropped lines is kept). A frame's location is kept only when it is a file name
  (`File.kt:12`, `SourceFile:12`, `Unknown Source`, `Native Method`); anything else becomes `?`. A kept line is at
  most 300 characters.
- Android's random install folders in native paths (`/data/app/~~…==/package-…==/`) become `~~*` and `package-*`,
  before the report is stored and grouped.
- The sender is not stored, not even as the record's owner: the record is written as Administrator, and its times are
  rounded down to the hour. The person is counted for the hourly limit by an HMAC keyed with the site's encryption
  key, kept in the cache for an hour. Every report counts, refused ones too.
- The fingerprint that tells a repeat from a mismatch is taken of the cleaned report only, so a cut message cannot be
  guessed against it.

**Answer:** `{ok, report_id, repeated, group}`. `group` is the crash group: one fingerprint per kind of failure (the
kind, the exception class and the first six frames without line numbers).

**Refusals** carry a `code`: `crash_invalid` (a field is wrong; the sentence says which), `crash_field_not_allowed`,
`crash_too_large`, `crash_rate_limited`, `request_id_mismatch` (the same report ID with other content),
`not_signed_in`, `not_allowed` (not an account that uses the app), `not_available` (the feature switch is off).
Two copies of one report arriving at the same moment: the second answers `repeated: true`.

**Alerts** go to the admin inbox (source `phone-app`), naming code and versions only:
- a **new kind of crash** (the first report of a group) opens one alert, `crash.<group>`, up to the hourly cap;
  above it, one alert (`crashes.new_kinds`) says how many new kinds came that hour, so a made-up flood cannot fill the
  inbox;
- **crashes are rising** (`crashes.rising`) opens when the reports in an hour reach the setting, and the hourly
  check resolves it when both the hour that just ended and the current one are below the line.

**Who reads them:** the admin (System Manager), in the Desk list **App Crash Report** (filter by group, version or
kind). To let another role read them, the admin gives that role read in ERPNext's own Role Permissions Manager.

**Settings** (**App Crash Settings**, admin only, every change kept in the versions):

| Setting | Default | Range |
|:--|:--|:--|
| Days a crash report is kept (`retention_days`) | 30 | 7 to 180 |
| Largest crash report in KB (`max_report_kb`) | 64 | 8 to 256 |
| Crash reports one person may send in an hour (`reports_per_person_hour`) | 20 | 1 to 120 |
| Crash reports in an hour that raise the "rising" alert (`rising_per_hour`) | 20 | 5 to 1000 |
| New kinds of crash with an alert each, in an hour (`new_kind_alerts_per_hour`) | 5 | 1 to 50 |

The defaults and ranges are in one place, `crash_rules.py`, and are checked on save. A stored value outside its
range reads as the default. Old reports are deleted every day, for good, in one statement, also while the feature
switch is off (the clean-up is registered outside it).

The crash library inside the app is the app developer's choice, through "Choosing a tool"; the app maps its report
to the fields above.

## Cockpit cards

`GET /api/method/erpnext_drive_integrations.phone_app.api.cockpit_cards`, signed in.

Answers `{cards: [...], skipped: [...]}`. Each card carries `name`, `label`, `type`, `function`, `currency`,
`money`, `color`, `show_percentage_stats`, and `call` with `args`. The phone asks ERPNext for the figure by calling
`call` with `args`, signed in as the person: `frappe.desk.doctype.number_card.number_card.get_result`, or a Custom
card's own method only when the admin has listed that method in Cockpit Settings. ERPNext's permissions decide what is
counted, so each person sees only their own slice. No call of ours computes a figure.

- A card the person may not read (no read on its document type, ERPNext's own rule for Number Cards) is left out,
  before the twelve places are counted.
- Cards the phone cannot read are listed in `skipped` with a reason: `report_card`, `dynamic_filters` (Desk
  JavaScript), `custom_card` (a Custom card whose method the admin has not allowed: a Dashboard Manager may edit
  Number Cards, so the phone never calls a method only because a card names it), `filters_invalid`, `no_method`,
  `no_card`, `no_doctype` (the card's document type is gone).
- At most 12 cards per person.
- `money` is true for a card with a currency. Managers' Cockpit may show amounts (owner, 1 December 2026). Alerts,
  the locked screen and the phone's stored copy carry no amounts.

**Settings** (**Cockpit Settings**, admin only, every change kept in the versions):
- **Use my own table instead of the default cards** (default: unticked). While it is unticked, each role sees the
  defaults below.
- **Cards per role**: a role, a Number Card and an order. Each pair is allowed once, and Guest or All are never
  allowed.
- **Methods a Custom card may name** (default: none): one dotted method path per line, at most 20. Only the admin can
  change it. On save each must exist on the site, be whitelisted and answer GET (the phone calls it with GET); the
  general `frappe.client` calls are never allowed. A method that later stops passing these checks is dropped.

The cards themselves are edited in ERPNext's own **Number Card** screen.

**Default cards**, made once at migrate when their document type exists. An existing card of the same name is never
changed, and the made ones are remembered (a hidden field in Cockpit Settings), so a default the admin deletes stays
deleted. A card that cannot be made is logged and never stops the migrate:

| Card | Counts |
|:--|:--|
| Attendance waiting for approval | Field Attendance Entry, Submitted or Verified |
| Attendance waiting for the engineer | Field Attendance Entry, Pending Verification |
| Face captures waiting for review | Field Face Capture, Needs review |
| Check-ins waiting for HR | Field Attendance Entry, HR confirmation needed, Submitted |
| Open attendance exceptions | Field Attendance Exception, Open or Under review |
| Leave applications waiting | Leave Application, Open |
| Active employees | Employee, Active |
| Paid this month | Payment Entry, Pay, submitted, this month: the sum of the paid amount (money) |
| Open admin alerts | System Alert, Open |
| Phone app crashes this week | App Crash Report, this week |

**Default cards per role:**

| Role | Cards |
|:--|:--|
| Field Supervisor | waiting for approval; waiting for the engineer |
| Field Attendance Verifier (engineer) | waiting for the engineer |
| Field Attendance Approver (project manager) | waiting for approval; face captures waiting |
| HR Manager | check-ins waiting for HR; open exceptions; leave waiting; active employees |
| HR User | leave waiting (HR confirmations are the HR Head's, HR Manager) |
| Accounts Manager | paid this month |
| System Manager (admin) | open admin alerts; crashes this week; open exceptions; paid this month |

## The app home (P297)

`GET` or `POST /api/method/erpnext_drive_integrations.phone_app.api.app_home` with optional `versions` (a JSON object
of part to version), signed in (never with the send-only token). Answers `{cockpit, inbox, alerts, ttl_s}`:

- `cockpit`: `cockpit_cards`' answer; each `get_result` card whose function is Count also carries its count as
  `value` (null: it could not be read). Any other card (a sum, an amount) has no `value`: the phone reads it with
  `call` as before. A refused count is not logged; another failure is logged once an hour per card.
- `inbox`: `notifications.api.waiting`'s answer.
- `alerts`: `{unread}`, the person's unread notices in the bell (Notification Log).

Each part carries `version`; a part whose version the phone sent comes back as `{unchanged: true, version}`.
`versions` longer than 2,048 characters, not an object, or with other parts or values that are no text count as
none. The Inbox and the bell are kept per person for `ttl_s` (60) seconds; the cache keys carry a format version
(`app_home:v1:`). They are dropped by the notification service when it opens or closes a person's waiting records
(`service.notify`, `_close`, `forget`; a decision also drops the requester's: the document's `owner` and its
`employee`'s user, `home.requesters`; a failure there is logged and never stops the service), by a new bell notice
for its person and by notices marked read (`team_tasks.inbox.read`). An answer is kept only if the person's
generation did not move while it was computed. Cockpit's counts are kept 10 seconds and not dropped. A drop queues
the data message `home_changed` (nothing else in it, normal priority) to their phones, at most once per person every
10 seconds (`home.tickle`); a change inside that window is marked pending and `home.sweep` (every minute) sends one
more. Refusals: `not_available`, `not_signed_in`. Tests: `tests/test_app_home.py`.

## Phone sign-up (P82)

The whole flow, the calls and their refusal codes are in [`custom_hr/API.md`](../custom_hr/API.md), "Phone sign-up";
the workflow in the guide [Sign-in](../../docs/guides/sign-in.md) and the steps for people in the SOP
[Onboarding: identity check, biometrics and re-onboarding](../../docs/sop/onboarding-identity-and-biometrics.md). In
short:

1. **Request** (open, POST): mail address, mobile number, name, a face photo, the confirmation the person gave in the
   app, the app's install ID. The person is looked up among active Employees and enabled users by mail or mobile;
   exactly one must be found. The answer (a sign-up ID and a 6-digit check code) is the same, after the same minimum
   time, whether or not anyone was found, so nobody learns who has an account. Only for a person found is a **Phone
   Sign-up Request** made, and the person is told by mail at their own address on record.
2. **Identity check:** the project manager of the person's site (P159's site membership; the HR Head when the person
   has none) meets the person, checks an original identity document, checks the phone's fingerprints and faces with
   them, and types in the check code the person's phone shows. Never the person themselves, under any of their
   accounts (the same employee record, mail address or mobile number on record). The account to invite is fixed then.
3. **Approval:** an admin (System Manager), not the person and not the one who checked the identity (under any of
   their accounts). The sign-in service and its flow are checked and the person's keys noted; the person is told by
   mail.
4. **The link:** the app's first `status` after the approval makes the single-use, expiring invitation in the sign-in
   service (flow `erp-mobile-enrollment`, fixed data `{username, email, erp_signup_request}`; the user name is the
   full mail address) and hands its link in the same answer, as a verified App Link on the ERP host
   (`https://<ERP host>/erp-mobile-invite#itoken=<token>&flow=erp-mobile-enrollment`, the token in the fragment;
   `www/erp_mobile_invite` is the static page a browser sees): once, only for the install ID that asked. The business
   system keeps only the invitation's name, never the link, so nobody can read a usable link out of it (an admin's
   `frappe.client.get_password` included). A lost answer (the owner's P1): the same install fetches the same link once
   more within `link_refetch_minutes`, read back from the sign-in service by its name; both fetches are logged on the
   request. After that, the admin approves again, until the request's expiry.
5. **Enrolment** is found by reading the person's keys in the sign-in service: a key of ERP Mobile (by its AAGUID)
   that was not there at the approval and that the sign-in service's rule accepted (its entry in the person's
   `attributes.app_keys`; CONTRACT.md 5.8). Checked on the app's `status` (at most every 30 seconds) and every 5 minutes.
6. **Re-key** (P172; owner, 2 December 2026; it replaces "the same steps again" for a person who had a key: a
   fingerprint was added, a new phone, a lost key). Online only, decided by the server: `rekey_request` (open, the
   same answer for everyone; a request only for a person with a registered face who had a key through the sign-up), `rekey_cue` (a random head turn,
   left or right, with a nonce, kept by the server for one answer), `rekey_face` (a straight photo and one following
   the cue: the server checks on its own reading that both are live, that the head turned as asked, and that the
   straight photo matches the face **registered** at enrolment, never the self-update templates, at a stricter line
   than the crowd search), then the project manager's `confirm_rekey` in the app (the line manager or the HR Head when
   the project manager is not available; never the person; the role recorded). Then `status` hands the invitation as
   in 4, with the fixed data mark `rekey: true` (`signup_rules.fixed_data` and `invitation_flow`: the one place to
   change when the sign-in service's CONTRACT.md names its own re-key call). No admin approval: `approve` refuses a
   re-key. Several re-keys of one person in the window alert HR. The full sign-up stays open to them as the stricter
   way.
7. **The old keys:** the app's keys the person had at the approval (or the re-key's confirmation) are recorded as the
   old keys; the enrolment flow removes them when the new key enrols, and the ERP removes any it left (an admin alert
   if it cannot).

**The face photo** serves only the identity check: kept without the camera's metadata, not as a Frappe File (P229:
a File is downloadable by anyone who may read its record, an admin included) but in the site's `private/signup-photo/`
folder under a random name (mode 0600), which no route serves; the request's `photo` field holds only that name, at
a level no role reads. It is shown only to whoever may check the identity while the request waits for that check
(and a re-key's confirmer), on the key phone: streamed by `photo` (no-store, nosniff), or as a data URL in `detail`
for the apps of today; each view is rate limited and in the Access Log. It is deleted at the identity check, a
refusal or an expiry (once committed); the sweep deletes any stored photo no request names after an hour. It is
taken out of the request's arguments before anything else runs and is saved last, so no error report holds it and a
failed request leaves no file behind. It is not in `bench backup --with-files`. A `has_permission` hook on File still
refuses any sign-up File from before the patch `phone_app.patches.signup_photos_private` moved them.

**What the request keeps:** the name, mail address and mobile number as entered; the person found (user, employee);
who checked the identity, when, the type of document (never its number) and that the phone's list was checked; the
confirmation text version; who approved and when; the old and new keys; who refused, why, or why it expired. The
check code only as a keyed hash; the sign-up ID and install ID only as hashes; of the invitation only its name. The request is read-only in the Desk (admin): it changes only through its calls, and it is
never deleted (it is the record of who approved a phone).

**Sign-in service settings** (site config `cloud_signup_authentik`, from the private deployment profile, never Git):
`url` (the sign-in service, https), `token` (an API token of a service account in the group "App Key Invitation
Issuers" that may add and view invitations and view flows, users and WebAuthn devices, as the sign-in service's
CONTRACT.md 5.5 lists; without delete rights, an invitation or old key the ERP cannot remove raises an admin alert), `erp_mobile_aaguid` (ERP Mobile's AAGUID) and, optionally,
`flow` (default `erp-mobile-enrollment`). On the test site `tools/prepare_test_profiles.py` fills it from the
profile's `signup_authentik` (`token_file`, a root-only file; `erp_mobile_aaguid`; the address is the test sign-in
origin). Without it, approving is refused with `signin_service_not_configured`.

**Settings** (**Phone Sign-up Settings**, admin only, ranges checked on save, every change kept in the versions):

| Setting | Default | Range | Why the default |
|:--|:--|:--|:--|
| `request_expiry_hours`: hours a request waits for both approvals | 72 | 1 to 336 | a weekend and a project manager on another site; a re-key always waits at least 48 hours (P398) |
| `invitation_valid_hours`: hours the approved invitation stays valid (**owner only**) | 24 | 1 to 24 (the most the sign-in service accepts) | the person opens the app within a day; single-use, one install |
| `requests_per_address_hour`: requests from one network address in an hour | 20 | 5 to 200 | field teams share one mobile network address |
| `requests_per_install_day`: requests from one app install in a day | 5 | 1 to 20 | an app that keeps asking is stopped |
| `requests_per_person_day`: requests for one person in a day | 3 | 1 to 10 | more are answered as usual and make nothing |
| `status_per_install_hour`: status checks from one install in an hour | 360 | 60 to 3600 | one check every 10 seconds |
| `check_code_tries`: wrong check codes before the request is refused (**owner only**) | 5 | 3 to 10 | a typo or two, never a guess |
| `rekey_match_percent`: the re-key's match line against the registered face, in hundredths (**owner only**) | 55 | 50 to 95, and never below the crowd search's line (Field Face Settings) + 5, on save and at use | the right person's straight photos scored mostly 0.42 to 0.86 in the phone trial, other real people at most 0.19: 0.55 is well clear of others and keeps most of the person's photos |
| `rekey_turn_percent`: the head turn the cue needs, in hundredths of the eye distance (**owner only**) | 15 | 8 to 40 | a plain head turn moves the nose a quarter of the eye distance or more; a straight photo stays within half of it |
| `rekey_cue_seconds`: seconds a cue may be answered | 120 | 30 to 600 | time to read the cue and take two photos, too short to make a recording to order |
| `rekey_face_tries_day`: face checks with a valid cue per request in a day, and (silently, answered as a face that does not match; counted only for live photos that followed the cue; the person is told by mail) per person (**owner only**) | 5 | 3 to 10 | bad light or a helmet once or twice; more goes to an in-person registration |
| `rekeys_before_hr_alert`: re-keys of one person in the window that tell HR | 2 | 1 to 10 | a new phone a year is normal; a second re-key within the window is worth a word |
| `rekey_window_days`: the days counted for that alert | 90 | 7 to 365 | a quarter |
| `link_refetch_minutes`: minutes in which the same app install may fetch a lost answer's link once more (**owner only**; P1, owner, 2 December 2026) | 10 | 1 to 30 | the owner's choice: long enough to retry after a dropped answer, short enough that a link does not linger |
| `rekey_fallback_hours`: hours the project manager has to confirm a re-key before the line manager and the HR Head may (they are told then; **owner only**) | 24 | 1 to 72 | a working day; sooner when the person has no project manager |
| `rekey_auto`: a new phone started from a fresh passkey sign-in (`rekey_start`) is accepted at once when its face matched at the automatic line, recorded as confirmed by `auto` (P217, Q26; 1 yes, 0 no; **owner only**) | 1 | 0 to 1 | the MD's Q26: no manual step for a person who passes the passkey and the live face check; the confirmers can undo it. Set to 0 on sites updated before P371, as it ran (owner, 23 December 2026; release patch `operations/patches/decided_settings_values.py`) |
| `rekey_auto_match_percent`: the face line for that automatic accept, in hundredths (**owner only**; O6) | the re-key line + 5 (60) | 50 to 100, never below `rekey_match_percent` (on save and at use) | five above the line a project manager confirms at; below it the re-key waits for the project manager (`face_mismatch_review`) |
| `rekey_undo_hours`: hours in which the confirmers may undo a new phone accepted at once (**owner only**; O6) | 72 | 1 to 168 | covers a weekend and a confirmer away for a day |
| `rekey_signin_minutes`: minutes the passkey sign-in on the new phone stays fresh for `rekey_start` (**owner only**) | 10 | 1 to 30 | the person starts the re-key right after signing in |
| `rekey_auto_passkey`: which passkey sign-in counts for the automatic accept (O5; **owner only**): 2 a synced passkey on the new phone or a sign-in through the old phone's QR code (the ID token's `amr` holds `hybrid`), 1 only the QR sign-in | 2 | 1 or 2 | the owner's answer (11 December 2026): both. The live, cue-following face match on the server is always required and the project manager gets the notice with Undo; a sign-in whose `amr` shows no passkey (none, `pwd`, `otp`, unrecognised words; a passkey is `hwk`, `swk`, `webauthn` or `passkey` without a knowledge factor) goes to the project manager. The request keeps the way used in `rekey_signin_way` (synced, hybrid, unknown) |
| `rekey_auto_cooldown_days` (owner only) | 30 | 1 to 365 | P217 (S10, review S8): after an Undo of a person's new phone, their next new phone always waits for the project manager for this many days. |
| `rekey_undo_watch_hours` (owner only) | 24 | 1 to 72 | P217 (S10, review M2): an enrolment already under way at an Undo can still finish; until the invitation's end plus these hours, every sweep removes any new key of the undone re-key and alerts the admin. |
| `rekey_prove_minutes` (owner only) | 15 | 5 to 60 | P217 (S10, fifth review): while an undone new phone is watched and a later new phone that a person confirmed still waits, a new key first seen after that phone got its link is left this long for its proof (`status` with `key_pk`, `key_proof`), signing nothing meanwhile; then it is removed, the person signed out everywhere and the waiting request closed as expired. A key seen before the link goes at once. |
| `number_check_code_minutes`: minutes a number check's code stays valid (P184) | 10 | 5 to 30 | an SMS usually arrives within a minute; ten leaves room for a weak signal |
| `number_check_tries_day`: number checks a person may start in a day, each a new code; after them the project manager verifies in person (**owner only**) | 5 | 3 to 10 | the owner's five |
| `number_check_inbound_per_sender_hour`: messages read from one sending number in an hour; the rest are dropped unread | 10 | 3 to 60 | a person needs one or two; a phone trying codes is stopped |
| `number_check_receiver_beat_minutes`: minutes between a receiver phone's check-ins; the admin is told after three missed ones | 5 | 1 to 30 | fifteen minutes of silence is more than a short loss of signal |
| `number_check_late_hours` (**owner only**): hours a message the receiver phone hands over late still counts after its code ended; the receiver phone keeps a waiting message as long (`keep_s` in the check-in's answer); P310 | 24 | 1 to 72 | a receiver without data for a day still hands its messages over |
| `number_check_receivers_max`: receiving numbers that may be on at once | 5 | 1 to 10 | a few share the load and stand in for one another |
| `vendor_check_tries_day`: vendor number checks that may be started for one typed number in a day (P184) | 5 | 3 to 10 | a vendor needs one or two; a person cannot be told from someone typing another's number, so the number is limited |
| `vendor_check_per_address_hour`: vendor number checks that may be started from one internet address in an hour | 20 | 5 to 200 | an office or a shared phone network may hold several vendors |
| `vendor_check_status_per_address_hour`: status polls from one internet address in an hour | 600 | 120 to 3600 | the page polls every four seconds while it waits, up to the code's ten minutes, for several vendors at once |
| `vendor_check_token_minutes`: minutes after the match in which the verified number may be attached to an onboarding record | 60 | 10 to 1440 | long enough to fill the first form; then the vendor verifies again |
| `photo_views_per_hour`: views of the sign-up photo stream (`photo`) per person in an hour; over it `rate_limited` (P232) | 30 | 5 to 300 | a confirmer opens a few photos a day; a stream far beyond that is someone copying them |
| `photo_detail_views_per_hour`: photos in `detail` (the data URL for the apps of today) per person in an hour, counted apart from the stream; over it the photo is left out of `detail` | 60 | 30 to 600 | an app that refreshes its list often never uses up the stream's count |
| `photo_orphan_hours`: hours after which a stored sign-up photo that no request names is deleted by the sweep | 1 | 1 to 24 | younger, a save may still own it |

The defaults and ranges are in one place, `signup_rules.py`. A stored value outside its range reads as the default.
The fifteen security numbers (`invitation_valid_hours`, `check_code_tries`, `rekey_match_percent`, `rekey_turn_percent`,
`rekey_face_tries_day`, `rekey_fallback_hours`, `link_refetch_minutes`, `number_check_tries_day`, `rekey_auto`,
`rekey_auto_match_percent`, `rekey_undo_hours`, `rekey_signin_minutes`, `rekey_auto_passkey`, `rekey_auto_cooldown_days`, `rekey_undo_watch_hours`, `rekey_prove_minutes`) are changed only by the owner (`custom_hr.access.is_owner`); the admin changes the rest.
Fixed in code (P172): the re-key's cues are head turns only (the server cannot check a blink from its detector's five
points); both photos must reach the face engine's live line `live_ok` and never less than 0.80 (`REKEY_LIVE_FLOOR`,
which the site config cannot lower); the turned photo must reach the crowd search's match line; a re-key is only for
an account whose earlier sign-up enrolled. The re-key's straight photo is kept, as the sign-up's photo is, only for
the one who confirms it (`detail`), and deleted at the confirmation, a refusal or an expiry.
Fixed in code: every accepted request takes at least 1.5 seconds (`MIN_ANSWER_SECONDS`), found or not.

**Alerts** (admin inbox, source `phone-app`): a request with nobody to check the identity; requests for one person
over the day's limit (the person may be locked out until tomorrow, or someone asks in their name); an invitation the
sign-in service could not remove yet (retried every 5 minutes); an old key it could not remove; a link handed but no
enrolment found before it expired; a request that could not be made; a re-key whose face matched with nobody to confirm
it; a re-key whose face check failed more often than `rekey_face_tries_day`; a person who re-keyed several times (HR
is told too).

## Mobile number check (P184)

The person's own phone sends an SMS with a one-time code to the company's receiving number; the server matches the
code and the sender with the number on the person's record (owner, 4 December 2026). It proves control of the
number, nothing more. The calls and their answers are in `custom_hr/API.md`, "Mobile number check"; the in-person
fallback is the SOP [number check in person](../../docs/sop/number-check-in-person.md).

- **No site config.** The receiving numbers are the admin's (owner, 5 December 2026): the record **Number Check
  Receiver** (Desk, System Manager): a person, the number of the SIM in their own key phone, on or off. At most
  `number_check_receivers_max` are on. The service writes the rest (state, check-in, battery, last use). The role
  **SMS Receiver** (made at migrate; it gives nothing in the Desk) is given and taken by the service as the list
  changes (`sync_role`), never by hand. The admin also adds and removes (switches off) a receiver from the key phone
  (MD-2, 10 December 2026: `number_check_receiver_add`, `number_check_receiver_remove`; an approval, with a reason,
  in the Activity Log). A receiver added again waits for its test message again. The phone's list shows the number
  as its last four digits only and a `silent` mark (NP-16).
- **Vendors use the same receivers:** a vendor's check from the public page (`vendor_check.start`) goes to any
  confirmed receiver, chosen as for staff; there is no separate tick for outsiders (owner, 6 December 2026). With
  no confirmed receiver the page answers `number_check_not_configured`.
- **Android only, and confirmed before use:** saving refuses a person with no phone registered for alerts
  (`receiver_no_phone`) or with an iPhone (`receiver_not_android`). A new receiver, or one whose person or number
  changed, waits for its test message: the Desk's button "Show the test message" (`number_check_receiver_test`)
  gives the SMS to send to that number from any phone; when that person's phone hands it over the receiver is
  Confirmed. The test code is kept as a seed and a keyed hash, like a check's.
- **Which receiver a check goes to** (`number_check_rules.choose`): confirmed and on; first those checking in, then
  those in good shape (charging, or 15 percent and more), then not the one this person's last check went to, then
  the one used longest ago. When none is checking in, the one heard last. No confirmed receiver:
  `number_check_not_configured`. The check keeps `receiver` and `sent_to`; a code counts only when it is handed
  over by that receiver. Starting a check queues `wake`: one silent data message (`receiver_wake`, high priority) to
  every receiver that is on.
- **A receiver's phone** hands each SMS that begins with the fixed word (`VERIFY`), a space and a code (at most 500
  characters; RV-S2) to `number_check_receive` (`sender`, `text`, optionally `received_at` as
  `2026-12-05T06:10:00Z`) and is answered `{ok: true}` for every message; the server decides the match, drops any
  other message unread, looks up only the code after the word, and the phone keeps no code. Only a person with a
  receiver that is on, from our app on their key phone (P172's device): anything else is `not_allowed`. The two
  receiver calls also take the send-only token (RV-S1), so a locked phone keeps working. Every hand-over carries
  `request_id` and the receiver phone's device-key `signature` over `rules.signed_receive` (MD, 10 December 2026,
  option A; `receiver_key_needed`, `receiver_signature_needed`, `receiver_signature_bad`), so a copied token alone
  marks nothing; the phone registers that key with the full session (`number_check_receiver_key_challenge`,
  `number_check_receiver_key_register`, attested as a face phone's, kept with its SHA-256 and chain serials; a Desk
  insert never carries one, switching off or another person removes it, and the daily `key_sweep` removes one Google
  revoked). The check-in is signed by the same key over `rules.signed_beat` (`request_id`, `sent_at` within 15
  minutes). An
  SMS of ours on the other SIM of a dual-SIM receiver counts as on that receiver: harmless, the proof is the sender's
  number as signed by the receiver's own device key (RV-S6).
- **The check-in and the alerts:** the phone calls `number_check_receiver_beat` (optionally `battery_pct`,
  `charging`) every `number_check_receiver_beat_minutes`; a handed-over message counts too. `number_check.watch`
  (every five minutes) first wakes every receiver late by 1.5 check-ins (`receiver_wake`; the check-in it answers
  with counts, RV-S3; one never heard from at most three times), then tells the admin inbox (source `phone-app`) once per receiver that missed three check-ins or
  never checked in (a warning, key `number-check-receiver-<its name>`, with the number's last four digits and its last battery), and
  once, as critical, when no confirmed receiver is checking in (key `number-check-receiver`). The next check-in
  resolves them. SOP: [the receiver phones](../../docs/sop/number-check-receiver-phone.md).
- **The record** Phone Number Check keeps the person, the number on record, the state, the times, the sender seen
  (the last four digits only of a sender that is not the person's) and, for the fallback, who verified in person
  and why. It never holds the code: a random seed and a keyed hash only. Changed only by its service; the admin
  reads it.
- **The hourly sweep** (`number_check.sweep`): a check still waiting `number_check_late_hours` (a day by default)
  after its code ended becomes `Expired`. Until then it stays, so a message a receiver's phone hands over late is still matched.
- **Settings:** the five `number_check_*` rows in the table above (Phone Sign-up Settings).
- **Fixed in code:** the code is 8 characters without 0, 1, I and O; a used code stays used; one waiting code per
  person; at most five codes are looked up from one message.

### A vendor's number check, without the app (P184)

A vendor has no account and no number on record yet, so the number **typed** is the number checked: the SMS must come
from exactly it. Everything else is the staff flow (same code, same receivers and choice, same match by the receiver
phone's `number_check_receive`). Record: a Phone Number Check of `kind` Vendor, with no user, a `token_digest`
and, once used, `attached_to` and `attached_at`.

- **The page** `/verify-my-number` (`www/verify_my_number.*`, route rule in `hooks.py`), open, for a link or a public
  QR code. The vendor types the number; the page shows the receiving number, the text, a button that opens the
  phone's SMS app filled in (`sms:<number>?body=<text>`) and, for a person on a computer, a QR code of the same
  link (drawn on the server by `custom_hr/app_release.qr_svg`; without its library the link and the text show
  plainly). It polls `status` every four seconds until matched, expired or wrong number.
- **Two open calls** (`vendor_check.py`; POST only; no cookie; the proxy lets exactly these paths and the page
  through, `cloud-native-vendor-check-*` in `cloud-native-clients.yaml`):
  - `start(mobile)` answers `check` (an opaque token, random, kept only as a keyed hash), `state`, `to`, `text`,
    `sms`, `qr`, `expires_at`, `expires_in_s`. The code is in this answer only, in `text`. Refusals: `not_available`,
    `rate_limited`, `mobile_invalid`, `number_check_not_configured`.
  - `status(check)` answers `state` (`waiting`, `matched`, `expired`, `wrong_number`), `usable` (matched, not
    attached, within `vendor_check_token_minutes`) and, while waiting, `expires_at`. Never the code. A token that
    does not exist is `not_found`, the same for every wrong token.
- **Limits:** per internet address and hour (`vendor_check_per_address_hour`), per typed number and day
  (`vendor_check_tries_day`), polls per address (`vendor_check_status_per_address_hour`) and per check
  (`status_per_install_hour`), and the existing limit on messages read per sender. The number is counted by a keyed
  hash, never by itself. Whoever types another's number can use up that number's tries for the day: the limit holds
  the cost; the vendor then tries tomorrow, or a staff member calls (SOP).
- **Reaching onboarding:** `onboarding/mobile_check.attach_number(key, check)` (POST, the onboarding link's key and
  the check's token) attaches a matched check once, once per record, within `vendor_check_token_minutes`; an invited
  vendor (`invite_mobile` set) only with the invited number (`number_mismatch`). Refusals: `not_found`,
  `not_verified`, `already_attached`, `token_expired`, `number_mismatch`. The Vendor Onboarding record keeps
  `mobile_verified_number`, `mobile_verified_on`, `mobile_verified_how`; staff cannot change them. This call is not
  yet open to the internet (see the decision log).
- **Fixed in code:** a vendor check matches nothing but the typed number; a token attaches once. SOP:
  [the vendor's number check](../../docs/sop/vendor-number-check.md).

## Reports from phones (P331)

Guide: [reports from phones](../../docs/guides/test-phone-reports.md).

`upload_test_report` (POST, the phone's sign-in, header `X-Request-ID` = `report_id` when sent): one JSON object,
every value text or null, at most 2.5 MB in all.

| Field | Rule |
|:--|:--|
| `report_id` | UUID v4; a resend carries the same one (answered `repeated: true`; other content under it: `request_id_mismatch`) |
| `kind` | `request`, `crash`, `anr`, `native` or `error` (kept and counted apart from the others, P388) |
| `occurred_at`, `taken_at` | ISO 8601 with a zone; at most 10 minutes ahead, 31 days back |
| `app_version` | 1 to 40 of letters, digits and `. + _ -` |
| `app_build` | 1 to 10 digits |
| `android_sdk` | 2 digits, 21 to 60 |
| `device` | maker and model (as `report_crash`), or null |
| `screen` | the screen's code name, 1 to 60 of letters, digits and `. _ -`, or null |
| `screen_captured` | `1` (then `screenshot` is given and `screen_note` is null) or `0` (then no `screenshot`, and `screen_note` says why: `not_open`, `app_ended`, `busy`, `too_large`, `failed`, `private_screen`, `camera`) |
| `screenshot` | base64 of one JPEG, at most 1.5 MB |
| `process_started_ms` | digits, or null |
| `log` | text, at most 2 MB (UTF-8); redacted again on the server |
| `log_cut` | `1` or `0` |
| `exits` | a JSON array as text, at most 10 objects with only `at`, `reason`, `status`, `importance`, `pid`, `pss_kb`, `rss_kb`, `description` (redacted again), or null |

A test version of the app also sends a report by itself at a red error sentence (P388), with the kind `error`: it has the
newest `test_reports_kept_per_phone`, the hour and the day for itself, and gives its place when the store is full. A server from
before P388 refuses that kind (`report_invalid`) and the phone deletes the report: update the server first. It comes
without its picture where pay or a document's amounts may show (`private_screen`), or when the page with the error was
left before the drawing (`not_open`).

Any other field: `report_field_not_allowed`. While `phone_report_screens` is no the picture is dropped, the log is
kept and the answer says `screen_kept: false` (`screen_note` stored as `server_off`).

The reader's calls (`test_reports.py`; only the account named in site config `phone_report_reader`, holding only
`Phone Report Reader`, a Website User, signed in by its API key, at the call's own `/api/method/` path (never the `cmd` form), from an address in `phone_report_reader_networks`,
without `X-authentik-*` headers): `reports(user)`
(GET, metadata), `report_log(name)` (GET, `{report, log, exits}`), `report_screen(name)` (GET, `image/jpeg`;
`screens_off` while the owner has the screen part off), `send_now(user)` (POST, the data message `test_report`, normal
priority, at most one a minute per phone, 30 an hour per reader). `read_log()` (a bench command) lists every reader
call (separate append-only file, one year); `test_report_reads.report_reads()` (GET, System Manager only) answers
the same read log on the desk, never a report. On the server, `bench_reports`, `bench_report_log`,
`bench_report_screen` and `bench_send_now` do the same with bench (no web request; logged as `bench`). The public ERP
host refuses `.../phone_app.test_reports.*` at the gateway (`cloud-native-phone-report-reader-denied`; path forms only, the `cmd` form is refused in
the code); the upload has its own bearer router with a 3 MB body cap (`cloud-native-phone-report-upload`). Only an owner gives or takes the reader role or changes its keys
(`guard_reader_account`, User validate).

## Speed records (P336, step 1)

`upload_test_report` with `kind` = `speed`: how fast the app worked on one phone, once a day. **Times, sizes, counts and
fixed code words only**: every field of a row has its own check in `speed_rules.py` (`ROWS`), and a row with anything
else is dropped whole and counted.

| Field | Rule |
|:--|:--|
| `report_id`, `occurred_at` (the first row), `taken_at`, `app_version`, `app_build`, `android_sdk`, `device` | as a report's; the two times by the server's clock (the phone adds `clock_offset_s` when it knows it), as a time more than 10 minutes ahead is refused |
| `clock_offset_s` | server clock minus phone clock, whole seconds as text, or null |
| `rows_dropped` | rows the phone dropped (its own caps, a write that failed), digits |
| `speed` | base64 of gzip (one or more members) of the rows, one JSON object a line: at most 1 MB zipped, 20 MB and 30,000 rows unpacked (never unpacked further), 1,000 characters a row; more than 1 % bad rows refuse the batch |

A server call (`k` = `call`):

| Field | What |
|:--|:--|
| `call` | the method's name (`erpnext_drive_integrations.`, `frappe.` or `hrms.`), or `mail`, `mail_file`, `signin:token`, `signin:revoke` (the mail sign-in's own), `other`. Checked by its form only, not against the calls that exist: data from the phone, never an instruction. The steps of the app's sign-in are never recorded: nobody is signed in yet |
| `id` | the call's `X-Request-ID` (a UUID); left out for mail and its sign-in |
| `at` | when it began, the phone's clock, epoch ms |
| `turn`, `connect`, `out`, `first`, `ms` | from the beginning, in ms: its turn among the app's own calls came (at most 4 at once, decisions and sign-in steps 2 more), connected (name lookup and TLS included), the body written, the answer's first byte, the end; the first four left out when not reached. A connection that was still open connects in a few ms |
| `up`, `down` | bytes of the body sent and of the answer read (after unzipping) |
| `sent` | 1 when the request was written, 0 when it was not |
| `status`, `end`, `err` | the answer's status; why it has none or was cut: `no_answer`, `unsafe`, `past_limit`, `held` (the app waited for a busy server and did not ask); the error's class name from a fixed list |
| `net`, `metered`, `band`, `signal` | `wifi`, `mobile`, `other`, `none`; 0 or 1; the phone's own estimate of the downlink in six bands; Wi-Fi bars 0 to 4 where Android gives them. Never a network's name |
| `private`, `open` | its connection was opened through the private network (0 also when none was opened); the app was in front |

A wait of the offline send queue (`k` = `wait`): `call`, `id`, `at` (when it left the queue), `waited` (ms since the tap),
`end` (`done`, `refused`, `past_limit`, `dropped`), `offline` (it was made without signal), `open`.

On arrival each row is matched with that person's own App Request Trace rows by request ID and call name; the nearest
in time when a resend used the ID again. A matched row gets `server_ms`; the batch keeps the counts `matched`,
`answer_lost`, `not_arrived` and `slow_outside` (on Wi-Fi, more than 3 seconds outside the server, `turn` aside).

At most 4 uploads a day per account (all its phones together), not counted with the reports; at most 512 MB on the site, apart from the reports'
cap. Kept as the reports are (`private/test-phone-report/speed/sp-<32 hex>`, rows encrypted, 14 days). Refusals: the
reports' codes, and `speed_off` (417) while the owner has `speed_record` off for all or for this person.

Reader call: `speed_batches(user, name)` (GET, the reports' reader rules): the batches' metadata and counts; with `name`
that batch and its rows. With bench: `bench_speed_batches`. Every read is in the read log.

## Tests

Each file runs on its own, as CI runs them (`tools/run_unit_tests.py`): each fakes Frappe for itself, so the two do
not run together in one process.

    PYTHONPATH=. python tests/test_phone_app_crash.py
    PYTHONPATH=. python tests/test_phone_app_cockpit.py
    PYTHONPATH=. python tests/test_phone_signup.py
    PYTHONPATH=. python tests/test_number_check.py
    PYTHONPATH=. python tests/test_vendor_number_check.py
    PYTHONPATH=. python tests/test_phone_test_reports.py
    PYTHONPATH=. python tests/test_phone_speed.py

### Not tested here

- the vendor page in a real browser and on a real phone (the `sms:` link opening the SMS app filled in on Android
  and iPhone, the QR code scanned from a screen, the polling), the proxy routes of the page and its two calls on
  production, and the attach call against a real onboarding form.

The offline tests fake Frappe (`tests/test_phone_app_crash.py`, `tests/test_phone_app_cockpit.py`). These are checked
on the test site:
- ERPNext's `get_result` with the `Timespan` filters;
- that the test accounts the app uses are System Users (a Website User is refused with `not_allowed`), and Redis's
  pipeline through `frappe.cache`;
- the default cards being made at migrate;
- a forced crash on a test phone arriving with nothing personal in it;
- phone sign-up against the real test sign-in service: the invitation API, the key list's AAGUID field, the
  enrolment flow (the other half of P82) and the old key's removal; the proxy route of the five open calls; Frappe's
  File storage and the password store for the invitation;
- the number check with a real SMS on a real SIM: how a receiver's phone writes the sender (country code,
  alphanumeric senders), the SMS app opening with the number and text filled in on Android and iPhone, a
  receiver's calls from a real key phone (and their refusal from a tablet or a browser), the Number Check
  Receiver form and its button, the role given and taken as the list changes, the platform a real Android phone
  registers with, the silent wake-up, the alerts reaching the admin inbox and its mail, and Redis's counts for
  the day's tries;
- the re-key against the real face engine (AuraFace's `examine_points`) with real photos from a phone: the live line,
  the head-turn measure and its direction on photos the app sends unmirrored, the registered-face line; and whether
  the sign-in service accepts the `rekey` mark in the invitation's fixed data (its CONTRACT.md does not name it yet).

## Licenses

Our code: as `LICENSE`. Frappe Framework (MIT). ERPNext's Number Card and its `get_result` call are used as they are,
not copied.

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude Code). Changes follow the repository → permanent
test → production workflow and are accepted by the owner (see AGENTS.md).
