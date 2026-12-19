# Device and presence security: approvals on the phone, sign-in tied to the day's check-in

**State:** the business system's half (P173 "server rules" for P172) is built on branch `p173/erp-rules`, tested
by the unit tests, **not deployed**. The sign-in service's half (the claim `unformat_device`, the `app-keys-command`
access check of the application `app-keys-commands` for suspend, lift and end the second devices, the suspension
read on the person, the enrolled key's public key) is its `CONTRACT.md` section 8 (branch `p173/signin-devices`,
16f0edd), which `custom_hr/signin_service.py` follows. Until the app's signature-counter rule is
confirmed there, every app sign-in is `qr`: nothing is the phone on the test site yet. Work from home (P174) is
joined in the test round: an approved day (`work_from_home.approved_day`) is not "away" for the absent-day rule, and a
check-in from home follows every rule of an own check-in except the fence. Last checked against the code:
2 December 2026.

## 1. What it is for, and who uses it

The key alone cannot tell a person from someone they lend their phone or laptop to. Three routes for sharing an
account are closed:

- **a laptop kept signed in:** verify, approve and pay happen only on the person's own key phone;
- **a friend's fingerprint on the phone:** a new key needs a face match and the project manager (the sign-in
  service's half and [the re-keying SOP](../sop/app-key-enrolment-and-rekey.md));
- **a phone handed over after the morning check-in, or work on a day away:** the right to work follows the day's
  photo check-in, and acting on a day absent or on leave is flagged.

Who: everyone who signs in; HR and the admin (incidents, promoters); the owner (security settings).

## 2. Setting it up from scratch

1. **The sign-in service** sends the claim `unformat_device` (`phone`, `tablet`, `qr`, `apple`) and `auth_time` in the
   ERP's ID token, and `groups` (already mapped); the issuing account `erp-signup-issuer` runs the access check of the
   application `app-keys-commands` (its CONTRACT.md 8.2; no extra right).
2. **Site config** (from the private profile): `cloud_signup_authentik` (the issuing account the business system
   already uses for phone sign-up) and `cloud_apple_exception_group` (the Apple exception group's name, from the
   private companion).
3. **Migrate**: the registry gets its new columns (the session's device, last use, address, the Apple group; the
   phone's heartbeat), the site switches are removed (patch `photo_check_in_everywhere`, which logs the sites whose
   switches allowed less), and the new records exist: **Presence Incident** and **Promoter Exemption**.
4. **Phone App Settings** (section 5): check the defaults; the owner checks the security ones.
5. **Promoter Exemption:** the admin adds each promoter, exempt (the default), with the reason
   ([SOP](../sop/promoters-check-in-exemption.md)).
6. **Shifts:** give every person a shift (Shift Assignment or the employee's default shift) or a check-in site with
   a day shift; without one, the day starts at `presence_day_start_hour`.
7. **Check it on the test site:** approve from a phone session and from a QR laptop session (refused `phone_only`);
   submit from the laptop (works); after the grace window without a check-in (refused `no_check_in`); mark a test
   person on leave and act (sessions end, an incident waits for HR).

## 3. The workflow

**Every day:**
1. The person checks in from the key phone: the app asks the server for a cue (`check_in_cue`), the person does it
   (about a second), the phone signs the check-in with its key and sends it with the selfie. The server checks the
   signature, the cue (once, in time) and the face against the registered one.
2. Without signal, the phone keeps the check-in with its photo, capture time and its own cue, and sends it on
   reconnect; the server matches it then and counts it by its capture time. One it cannot match goes to an approver.
   While it waits, the phone shows it with its requests, and it counts.
3. After the grace window (default 60 minutes from the shift start), a person without a check-in cannot submit,
   verify, approve or pay. **One exception (P290, owner 17 December 2026):** deciding a waiting **first** face
   registration (`face_registration_decide`, Confirm or Reject) needs no check-in while the person deciding has an
   employee record but no confirmed face of their own, so a new site's project manager can confirm its first faces.
   The key phone, the signature and every other rule stay; once their own face is confirmed, the check-in is needed
   again, and every other decision keeps it. No exemption for a first registration that looked like another
   employee's face (registered as a look-alike), nor for a decider whose own face was found wrong or a registration
   of whose own face (any kind, any of their employee records) was rejected.

**At a desk:** the laptop, desktop or thin client signs in by the phone's QR code (one at a time). There the person
views, drafts and submits; verify, approve and pay say "on your phone". The second device is signed out after 30
minutes without use and 4 hours in any case. With the network rule on, it works only while the phone's heartbeat
comes from the same network (a phone hotspot counts): the server compares the address its own proxy sees for the
phone's requests (and its heartbeat, `phone_heartbeat`) with the second device's. The heartbeat is not signed by the
key (every signature needs a fingerprint); the phone's own sign-in authenticates it until the owner chooses DPoP or
a second app key (one adapter, `presence.heartbeat_authentic`).

**A day away:** a person absent or on leave (without approved work from home) who acts that day: every session ends
at once, the day's documents are listed on a **Presence Incident**, and the project manager and HR are told (Inbox,
phone). HR reviews it with the person and decides with a reason: **Suspend** (the key is suspended now; the person is
refused everywhere until HR or the admin **Lifts** it) or **Clear** (it was legitimate; the rest of the day passes).

**Apple users** (until the iPhone app): a member of the Apple exception group signed in with Apple counts as their
key phone for verify, approve and pay while the owner's switch is on; each such action is recorded as
`apple-signin` (Activity Log), the person is told on their devices (a bell notice pushed to the phone, and the Inbox),
and the owner gets the day's list every morning (the admin alert inbox and mail). A payment above `apple_pay_limit`
(default ₹25,000), or one that is not one amount (a payroll, a payment order), needs the key phone (AP1 to AP3).

## 4. The rules

| Rule | Who decided, when, why |
|:--|:--|
| Verify, approve and pay only on the key phone; submit on any signed-in device. Fixed in code. | Owner, 2 December 2026 (P172): closes the "laptop kept signed in" route. |
| A tablet with its own key is a second device: it views, drafts and submits; it never approves. | Owner, 2 December 2026 ([second devices](../sop/second-devices.md)). |
| A session without the device claim (a password session, an API key, a session from before) is never the phone. | Built so (fail closed), 2 December 2026. |
| No check-in today after the grace window: no submit, verify, approve or pay. | Owner, 2 December 2026. |
| A check-in counts by its capture time once it arrives; one waiting to sync, or waiting for an approver, counts. | Owner, 2 December 2026 (D1). |
| Absent or on leave with activity: sessions end and the day is flagged at once; the key is suspended only after HR confirms. | Owner, 2 December 2026 (D2), replacing "suspend at once". |
| Photo self check-in everywhere from the key phone, signed by its key, with the server's random cue online; the site switches are gone; a check-in without a location stays allowed at a Poor GPS site, with the photo and the face match. | Owner, 2 December 2026. |
| With a signal the server matches the own check-in; ordinary staff phones download no face files; offline the check-in is matched on arrival, unmatched to an approver. | Owner, 2 December 2026 (the developer's option b), replacing an own-template download. |
| Promoters are exempt from check-in, "no check-in, no work" and the absent-day rule (exempt by default); everything else applies. | Owner, 2 December 2026 ([SOP](../sop/promoters-check-in-exemption.md)). |
| Apple-group members approve from their Apple sign-in until the iPhone app, recorded; an owner switch ends it; payments only up to a limit (default ₹25,000), each one told to the person's devices, the day's list to the owner (AP1 to AP3, owner, 2 December 2026). An Apple Passwords key syncs to the person's iPad and Mac: the rule means "the person's Apple devices". | Owner, 2 December 2026 (the risk accepted for the Apple group on 30 November 2026). |
| Second devices: one at a time; idle 15–60 minutes (default 30) and a hard cap of 4 hours, enforced by the business system (the sign-in service has no idle time). | Owner, 2 December 2026. |
| A face is registered only under the agreement in force (version 5, 2026-12-5). | Owner, 7 December 2026 (agreement version 5 approved; version 4 of 2 December before it). |
| Every verify, approve and pay from the key phone's app is signed by the phone key (`X-Signed-Decision`, kind `decision`, over the person, the call, the request ID, the body's digest and the time; once, within `decision_signature_seconds`). Switching it off (`decision_signature` = no) is the owner's alone; since the owner's exception of 14 December 2026 it is allowed on production until the app that signs ships, with a standing notice "Phone-key signatures are switched off" in the admin alert inbox while it is off (replacing "refused outside a test site", O1 of 10 December 2026). An Apple-exception sign-in cannot sign: its decisions go unsigned only while `apple_signin_approvals` is on, each in the owner's daily summary (O2). The phone's web pages cannot sign and stay refused (`decision_web_view_unsigned` = no, O3): signed approvals are on in production only when no decision is made from a web view, so every decision screen is native before production. | Owner, 11 December 2026 (P217, S10, MDD-2; O1 agreed: off only on a test site; O2 and O3 answered on #225). |
| A decision approved with the fingerprint that failed on the network is sent again by the app by itself, with no second fingerprint: the same request with the same signature counts up to `decision_resend_hours` (24) after the fingerprint, once; a carried-out one gets its first answer. A payment too; only a Payment Entry made and paid online in the same request is not resent (its name, the payout's key, may change), and the person does it again. | MD, 11 December 2026 (money decision). |
| A save kept on the phone goes out on the signature the phone key made when it was saved: one fingerprint, not two (a correction needs no check-in signature of its own). The owner switches each kind off (`late_signature_kinds`: `correction`, `check_out`, `tasks`). | Owner, 11 December 2026 (P217, S10, BG-S11, BG-S12, O4). |
| What the phone already made is sent while it is locked or the app is closed, with a send-only token from the key phone's app sign-in; nothing is shown, read or decided that way. | Owner, 6 December 2026 (the developer's BG-1b on #225), replacing "send only when the app is open and unlocked". See "Sending while the phone is locked". |

## 5. In the code

**Where:**
- `custom_hr/presence_rules.py`: the rules without Frappe; `custom_hr/presence.py`: on a site;
  `custom_hr/presence_hooks.py`: the hooks, loaded always (root `hooks.py`, beside the pay privacy hooks);
- `portal/sso.py` (`claim_device`, `session_device`, `apple_member`, `end_sessions`, the second-device slot) and
  `portal/mobile.py` (the device on the phone app's codes and tokens, `end_tokens`);
- `custom_hr/signin_service.py`: the sign-in service's calls (its CONTRACT.md 8.2 and 8.3: `check_access` of
  `app-keys-commands`, answered `passing` only; a suspension confirmed on the person);
- `custom_hr/service.py` (`self_capture`, `self_correct`), `custom_hr/api.py` (`check_in_cue`, `phone_heartbeat`,
  `presence_incidents`, `presence_incident_decide`);
- signed decisions (P217, S10): `presence.require_signed_decision` and `once_only` (called by `guard` for verify,
  approve and pay), `presence_rules.decision_problem` and `body_digest`; settings `decision_signature`,
  `decision_signature_seconds`, `decision_resend_hours`, `decision_web_view_unsigned` in `app_settings.py`; tests
  `tests/test_presence_gates.py` (`SignedDecisions`), `tests/test_custom_hr_app_settings.py`;
- `notifications/entry_points.py`: the paying routes that may queue work (bulk submit, `run_doc_method`, REST
  document methods, Data Import).

**Where verify, approve and pay are checked:** the attendance calls (`verify`, `review`, `review_many`,
`hr_confirm`, `attendance_exception_review`, `attendance_exception_record_day`), face registration confirm, the face queue, team requests, the phone
sign-up decisions, P118's `approval_decide`, P238's `approval_amend`, the incident decision; every save that moves a workflow state by a
decision and every submit of a payment document (Payment Entry, Payment Order, Payroll Entry, Salary Slip, a bank or
cash Journal Entry), whatever route saves it (Desk, `frappe.client`, REST v1 and v2, `run_doc_method`, the workflow's
mail links); Frappe's bulk workflow approval and its submission queue in the request that queues them; an Auto Repeat
that submits payments; a Data Import of payment documents. Background jobs and the scheduler are checked where their
request queued them. Also: the payment apps' own paying calls (`bulk_pay_and_submit`, `make_payout_with_razorpayx`);
a decision in Frappe HR's own approval fields (Leave Application `status`, Expense Claim `approval_status`, Shift
Request `status`); a bulk update or an import that sets a workflow state; vendor onboarding and its amendments, the
Employee Profile's document and change reviews, and the face phone's lift and unblock.

**Settings** (Phone App Settings; checked on save; every change in the version history; owner-only ones marked):

| Setting | Default | Range | Who |
|:--|:--|:--|:--|
| `check_in_grace_minutes` | 60 | 15–240 | admin |
| `presence_day_start_hour` | 9 | 0–23 | admin |
| `same_network_rule` | no | yes, no | admin |
| `same_network_check_minutes` | 15 | 15–30 | admin |
| `check_in_cue_seconds` | 30 | 10–120 | owner |
| `check_in_offline_allowed` | yes | yes, no | owner |
| `second_device_idle_minutes` | 30 | 15–60 | owner |
| `second_device_max_hours` | 4 | 1–4 | owner |
| `apple_signin_approvals` | yes | yes, no | owner |
| `apple_pay_limit` | 25000 | 0–1000000 (rupees) | admin |
| `signout_on_unauthorized_client` | no | yes, no | admin |
| `send_wake_after_minutes` | 30 | 15–240 | admin |

**Site config:** `cloud_apple_exception_group`, `cloud_signup_authentik`.

**Refusal codes:** `phone_only`, `no_check_in`, `away_today`, `key_suspended`, `session_idle`, `session_expired`,
`network_mismatch`, `cue_invalid`, `cue_expired`, `cue_failed`, `cue_needed`, `offline_check_in_off`,
`signature_needed`, `signature_invalid`, `signature_mismatch`, `key_check_unavailable`, `network_needed`,
`agreement_outdated`; incidents: `decision_invalid`, `reason_needed`, `not_found`, `not_allowed`,
`changed`, `decided`, `signin_service_error`; Apple sign-in: `apple_pay_limit`; the send-only token: `send_only`,
`send_token_invalid`. What each call answers: [API.md](../../erpnext_drive_integrations/custom_hr/API.md).

**Tests:** `tests/test_presence_rules.py`, `tests/test_presence_gates.py`, `tests/test_send_token.py`.

**Limits, said plainly:** a person who is present and willing can still lend their phone with their own
fingerprint (accountability, not technology, answers that); an Apple Passwords key is on all of the person's Apple
devices; the device is a label the sign-in service gives the session, not a signature by the key on each action
(the review's H6: a person who copies their phone browser's session, or redeems a phone sign-in's code elsewhere,
carries "phone" with it; closing it needs the key to sign each verify, approve and pay, an owner's decision); the
heartbeat proves only the phone's sign-in; one public address proves the same internet exit, not nearness.

## The admin's phone: block a person now and the lists (owner, 6 December 2026)

**Workflow.** The admin, on their key phone after the day's check-in, can block one person at once, with a reason
([SOP](../sop/block-a-person-now.md)), and has four read-only lists to act from: face phones (revoke, lift), blocked
tablets (allow again), the SMS receivers of the number check (add and switch off, with a reason: MD-2, 10 December
2026; numbers by their last four digits and a silent mark: NP-16), and the sign-up requests (with whether the number
was verified). Setup: nothing beyond the sign-in service's own setup; the lists need `cloud_signup_authentik` to be
readable for tablets.

**Logic.** *Block* does three things and reports each: the person's face phones are revoked (as `face_phone_revoke`),
their phone key is suspended at the sign-in service (as an HR-confirmed incident does, but without an incident
record), and every session of theirs ends (in this system at once, with their app tokens; at the sign-in service in
every application, as the kill switch does, but the phone too). One failing step never hides the others; the answer
says `done`, `nothing_to_do` or `failed` with a code for each, and a failure is alerted as critical. Never for
oneself. Another admin is blocked only while a second admin with an enrolled phone key is left (`last_admin`), and a
sign-in service that cannot be read refuses rather than guess. An admin may block one of the owner's accounts; every
owner is then told at once in their ERP notifications (a push, no names) and by mail (P242, owner, 14 December 2026);
when no owner could be told, a critical alert says so and the Activity Log row reads "owners not told". Lifting stays as before. The lists are for the admin
only (the face phones list also for the HR Head, who already removes and lifts a face phone; NP-14, 10 December
2026) and from the key phone only (an Apple sign-in never counts), capped at 500, no names in any push. A tablet list
that cannot be read is a refusal (`signin_service_error`), never an empty list. No operational setting: who may do
it and the three steps are the product's rule.

**Code.** `custom_hr/admin_tools.py` (`block_person`, `face_phone_list`, `blocked_tablets`, `request_trace`),
`custom_hr/signin_service.py` (`blocked_tablets`, reading `attributes.app_keys_tablet_blocked`: `since`, `reason`),
`phone_app/number_check.py` (`receiver_listing`, `receiver_add`, `receiver_remove`), `phone_app/signup.py`
(`number_verified` on each `pending` item).
Calls: `person_block`, `number_check_receiver_add`, `number_check_receiver_remove` (POST), `admin_face_phones`,
`admin_blocked_tablets`, `admin_number_check_receivers`, `admin_request_trace` (GET; TR-1, P216: one person's newest app request outcomes, or that person's phone sign-ins, `portal/trace.py`, also
the Desk report "App Request Trace"; the person shown carries their name and role word, S4's `service.role_word` without
a site: Admin, HR Head or none, none for a disabled account);
what each takes and answers: [API.md](../../erpnext_drive_integrations/custom_hr/API.md). Refusal codes:
`phone_only`, `not_allowed`, `own_request`, `reason_needed`, `not_found`, `last_admin`, `signin_service_error`, and
those of every approval (`no_check_in`, `away_today`, `key_suspended`); for the trace also `person_needed`,
`phone_mismatch`, `device_invalid`, `limit_invalid`. Tests: `tests/test_admin_phone_tools.py`, `tests/portal/test_request_trace.py`,
`tests/test_number_check.py` (`TheAdminsPhone`).

**Setup checklist.** (1) The admin is enrolled on a phone key and checks in. (2) The sign-in service can be asked
(`cloud_signup_authentik`). (3) At least two admins have enrolled keys, so one can be blocked if needed.

## The admin's phone: people, settings and site setup (P242, needs 8, 9, 10 on #225)

**Workflow.** Every admin job can be done from the admin's key phone too (MD, 8 December 2026): **People** (search a
person, see their roles, give or take one role, switch an account off or on), **Settings** (each setting with its
value, default and range; change one) and **Sites** (make or change a site, the standard shifts). Each change needs
the day's check-in, the fingerprint (the phone key signs the request), a reason and is written in the Activity Log
(subject `admin-phone: ...`). The computer's Desk pages stay as they are.

**Logic.** Only roles on the owner's list `phone_admin_roles` (Phone App Settings, owner only; System Manager only if
the owner adds it; Frappe's own roles never) are given or taken. Nobody changes their own account; Administrator and
Guest are never changed, the owner's accounts only by the owner; the last admin with an enrolled phone key keeps the
role and the account (`last_admin`; Administrator stays the fallback on the server). Names are matched in any case.
Switching an account off ends its sessions here at once but **not** at the sign-in service: the person's mail and
files still work. Their phone is then answered `account_disabled` and wipes its faces and unsent work (DA-1); *block*
wipes nothing on the phone. To cut a person off completely use *block* above. An account holding a role outside the
owner's list (System Manager, for one) is switched back on by the owner only. An admin may block an owner's account,
and every owner is told at once (above); role and on/off changes of the owner's accounts stay the owner's. In the app,
switching off is shown as "ERP access off" (P242, owner, 14 December 2026). A setting is changed through its page's own
checks, as on the Desk; a security setting by the owner only (`owner_only`), and on the phone also who reviews and
when (`no_location_review_count`, `reminder_days`, `away_check_in_approver`). Tables (modules by role, Cockpit
figures) and the integration pages stay on the Desk.

**Code.** `custom_hr/admin_phone.py` (`users`, `set_role`, `set_enabled`, `settings`, `change_setting`,
`site_change`), `custom_hr/api.py` (`admin_users`, `admin_role_set`, `admin_user_enable`, `admin_settings`,
`admin_setting_set`; `save_site` and `create_shifts` take the phone's path first), the setting in
`custom_hr/app_settings.py`. What each takes and answers: [API.md](../../erpnext_drive_integrations/custom_hr/API.md).
Tests: `tests/test_admin_phone_jobs.py`, `tests/test_presence_gates.py` (`WhereItIsChecked`).

**Setup checklist.** (1) The owner checks `phone_admin_roles` (Phone App Settings). (2) The admin is enrolled on a
phone key and checks in. (3) At least two enabled admins, so neither is the last.

## Sending while the phone is locked: the send-only token (owner, 6 December 2026)

**Workflow.** The person works on their key phone as before; what they finish without signal (an own check-in, team
captures, a correction, a task added or moved) waits on the phone. At each unlocked sign-in the app asks the server
for a **send-only token** and keeps it sealed by a second hardware key that needs no fingerprint (the phone's side,
BG-1c). When the network returns, Android's job scheduler (BG-1d) sends what waits, with the phone locked or the app
closed, using only that token. Nothing is shown, read, downloaded or decided that way; decisions stay with the app
open and unlocked. At sign-out the app ends the token. Setup: nothing beyond the phone app's sign-in; the token's
longest life is the admin setting `late_save_max_days` (Phone App Settings, default 7, 1 to 30), the same limit as a
late save, so a token never outlives the entries it may send.

**Logic.**
- *Decision.* The owner, 6 December 2026, in their words: "the offline submission is important and we dont need the
  user to do another signin to send what he already submitted. its how we want the app need to work. it can't wait
  for next release". It accepts the developer's BG-1 (BG-1b is the server's part) and replaces "entries go only when
  the app is next opened and unlocked".
- *Accepted risk (owner, 6 December 2026).* Someone holding the phone cannot read or change anything through the
  token, but entries already made on it can be sent without a new fingerprint: a stolen phone can only send what its
  owner already made, until sign-out, the kill switch or the admin's block ends the token.
- *Who gets one:* only the key phone's own app sign-in (not a tablet, a laptop signed in by QR code, an Apple sign-in
  or the phone's browser), one live token per person, issuing again replaces it.
- *What it may do:* only the calls that send what the phone already made: the offline own check-in (never an online
  one: that needs the live cue of an unlocked app), the offline own check-out (BG-S1, owner, 6 December 2026: like the
  check-in; an online check-out needs the unlocked app), `face_sync`, the late saves (`self_correct`; task `add` only
  for the person themselves; task `act` only `start`, `wait` and `done` on the person's own task, BG-S4, owner,
  6 December 2026: confirming, reopening, cancelling, giving to someone else and moving the date are a checker's or a
  manager's acts, taken with the app unlocked), `phone_heartbeat`, `request_status` for those calls only, its own
  revoke, and a number-check receiver's two calls (`number_check_receive`, `number_check_receiver_beat`; RV-S1,
  10 December 2026: a locked receiver phone keeps handing messages over; who is a receiver is decided as before).
  Every other call, Frappe's own routes, pages, and the token beside any other sign-in are refused `send_only`;
  inside an allowed call, every verify, approve and pay is refused `send_only`, with one exception: the receiver's
  hand-over (`number_check_receive`) marks a number check Matched, and is allowed because each one must carry the
  receiver phone's own device-key signature (the MD, 10 December 2026, option A), so a copied token alone marks
  nothing; its check-in (`number_check_receiver_beat`) is signed by the same key, so a copied token cannot keep a
  dead receiver looking alive either. The receiver phone registers that key, made in its hardware without user
  authentication, with the full session only; a key Google lists as revoked is removed by the daily sweep. Every check those calls make applies
  unchanged: the offline check-in is still signed by the key, which needed the fingerprint when it was made.
- *A signature per late save (BG-S6; owner, 6 December 2026, on the developer's proposal):* a token is a secret that
  lives for days; copied out of a broken phone it could make new writes. So every late save sent with it
  (`self_correct`, `self_check_out`, task `add` and `act`) carries the phone key's signature made when the entry was
  saved (the fingerprint the person gave then), over its content, its request ID and its time, with a prefix of its
  own per call (`unformat-late-self-correct-v1`, `unformat-late-self-check-out-v1`, `unformat-late-task-add-v1`,
  `unformat-late-task-act-v1`), so neither a check-in's signature nor another write's can be replayed. Without it, or
  with one that does not verify or match, nothing is done. The token alone can then only send the heartbeat, ask
  `request_status` and revoke itself; `face_sync` captures are not signed by the person's key (they are tied to the
  attested face phone and re-checked on the server), as before. Without the token nothing changes.
- *A wake-up to send (BG-S9, 10 December 2026, the MD's yes):* a key phone with a live token that has not been heard
  for `send_wake_after_minutes` (admin setting, default 30, 15 to 240) gets one data message with nothing in it but its kind (`send_wake`, high priority, kept by Google
  for a day), so it sends what it holds as soon as it is back in signal instead of waiting for Android's next
  window. One per silence (tried again while it reached none of the person's phones); no name, amount, place or
  count in it. High priority for a message that shows nothing is an exception to the owner's P158 rule, accepted by
  the owner on 11 December 2026 (#225; the same for `receiver_wake`).
- *One request, whichever credential (BG-S5):* a request ID belongs to the person and the call, not to the credential:
  sent under the token and again with the session after an unlock, it gets the first answer.
- *What ends it:* a new token, the app's revoke, the end of the phone app's sign-in it came from (sign-out, the
  sign-in service's logout, the sign-in's maximum age; checked at every use), a disabled user or an Employee no longer
  Active, a suspended key, every session of the person ended (a suspension, an away-today incident, the admin's
  block), the kill switch, a new phone key (a re-key or replacement; also checked against the key enrolled at issue),
  and its time. Each issue and end is written in the Activity Log (subject `send-token`).
- *Why a token of its own:* the full session must stay behind the fingerprint; a token that can only send, cannot
  read, and is tied to the phone's sign-in and key keeps the loss to "entries already made" if the phone is taken.

**Code.** `custom_hr/send_token.py` (`issue`, `revoke`, `authenticate`, `end`, `why_not`, `expire_job`), the DocType
**Phone Send Token** (digests only: the token, the sign-in's browser, the phone key; the person, the times and
`end_reason`), `custom_hr/presence_hooks.py` (`auth_hooks`: the token first, then the presence check; User and
Employee `on_update`; the hourly expiry), `custom_hr/presence.py` (`request_device` is the phone under the token;
`guard` refuses verify, approve and pay; `end_all_sessions` ends the token), `custom_hr/kill_switch.py` (`end`),
`phone_app/signup.py` (an enrolled re-key or replacement), `custom_hr/request_log.py` (`status`); the late saves'
signature: `send_token.late_signature_problem` with `presence_rules.LATE_KINDS` and `late_save_mismatch`, called from
`custom_hr/api.py` (`self_correct`, `self_check_out`) and `team_tasks/api.py` (`add`, `act`; the own-task check in
`team_tasks/service.act`, `own_only`). Calls:
`send_token_issue`, `send_token_revoke` (POST); the header `X-Unformat-Send-Token`; what each takes and answers:
[API.md](../../erpnext_drive_integrations/custom_hr/API.md), "Sending while the phone is locked". Refusal codes:
`send_only`, `send_token_invalid`, `phone_only`, `key_suspended`, `key_check_unavailable`, `signature_needed`,
`signature_invalid`, `signature_mismatch`, `late_signature_off`. Settings: `late_save_max_days` (admin; 7; 1 to 30),
`late_signature_kinds` (owner; all three kinds). Tests:
`tests/test_send_token.py`, `tests/test_late_saves.py` and `tests/test_team_tasks.py` (`SendOnlyToken`).

**Setup checklist.** (1) The phone app's sign-in works (the native client). (2) The sign-in service can be asked for
the phone key (`cloud_signup_authentik`), or a token cannot be issued or used (`key_check_unavailable`). (3) The
proxy passes a request with only the header `X-Unformat-Send-Token` and no sign-in to the ERP's `/api/method/` for the
calls above (checked on the test site). (4) A lost phone: the admin's [block a person now](../sop/block-a-person-now.md)
ends the token with the sessions.

**Limits, said plainly:** within its life a taken phone can send what its owner made on it before it was taken
(the accepted risk); a re-key is seen at the token's next use within the phone key's cache time (10 minutes) if the
enrolment check has not ended it first; the server checks the sign-in at each use, so a token cannot outlive it.

## 6. SOPs and related guides

- **SOPs:** [second devices](../sop/second-devices.md), [enrolment and re-keying](../sop/app-key-enrolment-and-rekey.md),
  [promoters exempt from check-in](../sop/promoters-check-in-exemption.md), [work from home](../sop/work-from-home.md),
  [face attendance agreement](../sop/face-attendance-agreement.md),
  [block a person now](../sop/block-a-person-now.md).
- **Guides:** [sign-in](sign-in.md), [field attendance](field-attendance.md), [the phone app](phone-app.md).
- **Work items:** P172, P173, P174, P82.

AI-assisted by Claude Code.
