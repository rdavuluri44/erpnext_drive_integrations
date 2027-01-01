# Custom HR: what each call takes and answers

For people building a client (the phone app, the field team web page) against the attendance functions of this
module. It covers the person's own check-in and check-out, team attendance, verification and approval, and the face
functions. The rules behind them are in the [module README](README.md).

Written from the code (`custom_hr/api.py`, `service.py`, `access.py`, `domain.py`, `face_service.py`,
`face_queue.py`, `attendance_exception.py`, `exception_rules.py`, `handshake.py`; phone sign-up from
`phone_app/mobile_signup.py` and `signup.py`) by the owner's AI agent (Claude). The code is the authority: a change to a call updates this page in
the same pull request.

## How to call

- **Address:** `/api/method/erpnext_drive_integrations.custom_hr.api.<name>`, as the signed-in person. The calls of
  on-phone face attendance (P135, at the end of this page) are at
  `/api/method/erpnext_drive_integrations.custom_hr.face_api.<name>`.
- **Method:** given per call. "POST" means POST only; "GET" means GET only; "any" accepts both.
- **From the native app** (P134): the same address with `Authorization: Bearer <access token>` and nothing else (no
  cookie). Reading calls go as GET with their arguments in the address (`bootstrap`, `my_attendance`, `team`,
  `my_records`, `entry`), saves as POST. The proxy lets such a request in only after `portal.mobile.check_access`
  has checked the token (see the portal README). A sign-in older than the owner's maximum age (Native Sign-in
  Settings, 30 days by default) ends: its refresh at `frappe.integrations.oauth2.get_token` answers **401 with the
  code `sign_in_expired`**, its tokens are revoked, and the person signs in again in the browser. The age counts
  from the passkey sign-in of the browser session, not from the app's authorization.
- **Do not rely on the id_token.** Frappe signs it with HS256 using the client's secret, which a public app never
  has, so the app cannot verify it. Who is signed in comes from `bootstrap`, read with the access token.
- **App version** (P158): the app sends its own version in the header `X-App-Version` (for example `1.4.0`; at most
  40 of `A-Z a-z 0-9 . _ + -`) with every call. The server keeps it on the request log row of a save with a
  `request_id` and on the Field Attendance Entry it saves (`app_version`), so a fault can be traced to the app
  version that made it. Without the header nothing changes.
- **Answer:** Frappe wraps every answer as `{"message": <answer>}`. The tables below show `<answer>`.
- **Lists and objects as arguments** (`payload`, `names`, `photos`, `consent`) may be sent as JSON or as a JSON string.
- **Times** are strings on the server's clock, `YYYY-MM-DD HH:MM:SS` (some with fractions of a second).

### Who a person is, in these calls

- **A user** (the sign-in ID) names the person who acts: `user`, `captured_by`, `responsible_supervisor`,
  `verified_by`, `supervisor`, `supervisors[].user`.
- **An Employee ID** names the person whose attendance it is: `employee`.
- The sender of an attendance entry is `captured_by`, a user. A worker recorded by a supervisor usually has no user.

### How a call refuses

Frappe's standard answers, by the kind of refusal:

| Status | When | Examples |
|---|---|---|
| 401 | Not signed in, or the user is disabled | "Please sign in again." A disabled user's 401 carries the code `account_disabled`, in the body and in the header `X-Unformat-Code` (DA-2); not being signed in has no code |
| 403 | Signed in, but not allowed | no access to the site; not the person's own submission |
| 404 | The record named does not exist | an unknown entry name; an entry with no photo |
| 409 | The same request is still being carried out | a resend with the same `request_id` while the first has not finished (`in_progress`, P157) |
| 417 | A rule refused the request | outside the fence; location too old; already submitted; record changed |

The sentence is in the answer's `_server_messages` (and `exception`). A client can tell the kinds apart by status.
Within 417 one case has a name of its own: a decision on a record that changed since the person opened it answers
with `exc_type` `TimestampMismatchError` and, since P158, the code `changed` (see "Request IDs and revisions").

**Refusal codes (P122):** a refusal of the person's own check-in, correction or check-out also carries `code` at
the top of the answer, beside the sentence. A team mark (`save_capture`, `face_capture`) taken with a made-up
location answers `mock_location` too (P136):

| Code | Why |
|---|---|
| `outside_fence` | the place is outside the site's fence |
| `location_inaccurate` | the location is less accurate than the site allows |
| `location_old` | the location is older than five minutes |
| `location_needed`, `location_invalid` | no usable location was sent (and no `no_location`); or (owner, 2 December 2026) `no_location` at a site that is not marked "Poor GPS site" (own check-in, check-out and correction) |
| `mock_location` | the phone reported a made-up location |
| `photo_needed` | the site wants a selfie and none was sent; for a team mark, a photograph of a present worker (P134) |
| `no_access` | `bootstrap` (403): the account may not use the app (P134) |
| `account_disabled` | the calls of this module that need a signed-in person, `bootstrap` among them (401; other modules' calls such as push and notifications do not carry it yet): the user is disabled (DA-1, 7 December 2026); also sent as the response header `X-Unformat-Code: account_disabled` (DA-2, 10 December 2026), because a POST's 401 may reach the app without its body. The phone app wipes the faces it holds only on this code, never on a 401 without it (a bad or expired token) |
| `already_checked_in` | a check-in for this shift and day exists |
| `not_a_site_shift`, `no_shift` | the shift sent is not one of the site's; the site has none |
| `offline_too_old`, `time_future`, `time_needed`, `clock_invalid` | an offline time that cannot be accepted |
| `too_old_to_save`, `time_invalid` (also `time_future`, `clock_invalid`) | a late save (see "A late save"): made longer ago than `late_save_max_days`; a `made_at` that cannot be read (owner, 6 December 2026) |
| `online_only` | a decision sent as a late save (with `made_at`): decisions are made online only (owner, 6 December 2026; the team tasks' `confirm` and `reopen`) |
| `send_only`, `send_token_invalid` | a request with the send-only token (header `X-Unformat-Send-Token`): a call or a use it does not cover (an online check-in or check-out, a decision, a task action other than the person's own `start`, `wait` or `done`, a task for someone else); a token that is unknown, ended or expired (owner, 6 December 2026; see "Sending while the phone is locked"); a late save sent with it also needs its signature (`signature_needed`, `signature_invalid`, `signature_mismatch`), or is refused `late_signature_off` when the owner left its kind out of `late_signature_kinds`) |
| `checkout_before_check_in`, `closed_automatically`, `no_open_check_in` | check-out |
| `not_yours`, `not_returned`, `reason_needed` | a correction |
| `no_employee`, `supervisor_records`, `not_your_site`, `company_mismatch` | who may check in where |
| `request_id_needed`, `request_id_used`, `remarks_too_long` | the request itself; `request_id_used` also for a request ID used by someone else or for another call (P157) |
| `request_id_mismatch` | the same request ID (or `capture_id`) sent again with other content, or a header and an argument that differ (P157) |
| `payload_invalid` | a `payload` that is no object (P157 review) |
| `in_progress` | 409: the first call with this request ID has not finished, or the database undid this call; send the same call again in a moment (P157) |
| `return_off`, `decision_unknown` | `review`: `Return` is no longer possible (P156); a decision that is not `Approve` or `Reject` |
| `not_allowed` | the person may not do this: for example `move` or `team_request` by anyone but the project's HR Exec, the HR Head or the admin (P159), `review` of a check-in that is confirmed through `hr_confirm`, `hr_confirm` by anyone the approval screen does not name, `team_request_decide` by anyone it does not name (owner, 1 December 2026) |
| `no_team` | `save_capture`, `face_capture`: the worker has no approved team yet (P159) |
| `other_department`, `not_your_team` | `save_capture` (and the face calls that mark): the worker belongs to another department than the ones the person marks for; or neither side names a department and the worker is not in the person's team (P159). `face_reregistration_request` answers `other_department` the same way (5.9) |
| `already_marked` | `save_capture`: another supervisor recorded this worker for the shift first (P159) |
| `shift_moves_off` | `move` with `This shift`: workers are not moved for one shift any more (P159) |
| `no_department`, `same_team`, `supervisor_needed`, `request_pending`, `other_site`, `company_mismatch`, `site_disabled`, `already_assigned`, `own_request`, `approver_unknown`, `version_needed` | team requests (P159, see `team_request`) |
| `under_18`, `birth_date_missing` | nobody under 18 (P421, 417): saving an employee record, `face_enrol`, `face_registration_decide` (Confirm), `face_reregistration_request`, `team_request_decide` (Approve, first team), `save_site` (a member who joins), the phone sign-up's `confirm_identity` and `approve`; `team_request` (first team) only for a web page or an app from `mobile_age_codes_from_version` on. Never a check-in, a check-out or a mark |
| `self_added` | `save_site` (and the Field Site form): the person saving adds themselves to the member list; another admin does it (P159) |
| `not_for_hr`, `already_decided` | `hr_confirm`: the check-in needs no HR confirmation; it was decided already |
| `pm_also_marks` | `save_site` (and the Field Site form): one person is the site's project manager and also a supervisor, engineer or HR Exec (owner, 1 December 2026; HR Exec since P159) |
| `changed` | `review`, `verify`, `self_correct`: the entry changed since the person opened it (417, `TimestampMismatchError`; P158) |
| `not_allowed` (also) | `verify` (403): not the engineer assigned to the entry's supervisor (P158) |
| `not_approver`, `own_record` | `review`: not an approver of the site; the person's own attendance, own submission, or an entry they verified (P158), also an earlier version of it (P325) |
| `not_pending`, `not_ready` | `verify`: the entry no longer waits for the engineer; `review`: the entry is not ready for approval (P158) |
| `attendance_exists` | `review` (`Approve`): HR attendance for that worker, date and shift exists already; nothing is overwritten (P158) |
| `selection_size` | `review_many`: not 1 to 200 entries (P158) |
| `not_found`, `employee_inactive` | the entry or its employee does not exist; the employee is no longer active (P158) |
| `request_id_invalid` | a `request_id` that is not 16 to 80 of `A-Z a-z 0-9 _ -` (P158) |
| `refused` | any other rule; the supervisors' screens still answer only this, except `mock_location` (P136) |

Inside `review_many` the code of each entry is in its own result, never at the top (see `review_many`). The team
tasks keep their own form: a refusal by their rules is an ordinary answer (HTTP 200) `{"ok": false, "code", "message"}`
(team tasks README).

### Request IDs and revisions (P103)

**Every save answers with the request ID the client sent**, as `request_id`.

- The calls that make an entry (`self_check_in`, `save_capture`) need one and keep it on the entry, as before.
- The calls that only change an entry (`submit`, `self_check_out`, `verify`, `review`, `review_many`), and
  `face_registration_decide` and `face_enrol` for a face registration and `attendance_exception_review` for an
  attendance exception, take
  `request_id` as an optional argument (`self_check_out`: inside `payload`). With it, the call is carried out
  **once**: a repeat with the same ID changes nothing and answers the first answer again, with `repeated: true`.
  An ID is 16 to 80 characters of `A-Z a-z 0-9 _ -`. It belongs to the person and the call that used it first;
  used by someone else or for another call it is refused ("This request identifier is already used.", code
  `request_id_used`). When a call is refused, its ID is not used up: the same ID can be sent again after the
  correction. IDs are kept 90 days.
- **A resend while the first call still runs** (P157, owner 1 December 2026: "like how Razorpay works") waits for
  the first call and then answers its answer, with `repeated: true`; it is never carried out a second time. When
  the first call has not finished by the time the database stops waiting, or the database cannot show its answer
  to this resend yet, the resend is answered 409 with the code `in_progress` ("This request is still being carried
  out. Wait a moment and send it again."): nothing was done by it, and the app sends the same call, with the same
  ID, again, which then gets the first answer.
- Without `request_id` these calls behave as before, and their answers are unchanged.

**Every write, once (P157; owner, 1 December 2026; the developer's S-I1 to S-I9).** Since P157 every write the
phone app makes is carried out once per ID, the same way:

| Call | The key it is kept under | `X-Request-ID` |
|:--|:--|:--|
| `save_capture` | `capture_id` in `payload` (the attempt; `request_id` names the entry and stays across a Draft's corrections) | not read, not compared |
| `face_capture` | `capture_id` in `payload` | not read, not compared |
| `face_identify` | `attempt_id`; a pick (with `employee`) under `<attempt_id>:pick`, so it may reuse the attempt ID of the face check before it. A pick without `attempt_id` is refused (`attempt_id_needed`); a check without one writes nothing | not read, not compared |
| `drive_store.api.upload_photo` | `client_id` in `payload` | not read, not compared |
| `self_check_in`, `self_correct`, `self_check_out` | `request_id` in `payload` | used when `request_id` is missing; refused when different |
| `submit`, `verify`, `review`, `review_many`, `hr_confirm`, `attendance_exception_review`, `attendance_exception_record_day`, `attendance_day_cancel`, `attendance_closing_enter`, `attendance_closing_late_seen` | `request_id` | used when missing; refused when different |
| `face_enrol`, `face_registration_decide`, `face_queue_resolve`, `face_queue_reject` | `request_id` | used when missing; refused when different |
| `face_api.face_sync`, `face_reregistration_request`, `face_phone_register`, `face_phone_revoke`, `face_phone_lift`, `face_unblock` | `request_id` | used when missing; refused when different |
| `team_tasks.api.add`, `team_tasks.api.act`, `team_tasks.inbox.read` | `request_id` | used when missing; refused when different |
| `mobile_push.api.register_device`, `unregister_device` | `request_id` | used when missing; refused when different |

`request_status` takes the key: for a pick, `<attempt_id>:pick`.

- **The phone app always sends one** (owner, 1 December 2026: there is no older phone app; the first release is the
  first). A write from the app (`X-App-Version` sent) without its ID is refused: "This request has no request
  identifier. Update the app.", code `request_id_needed`. The web pages, which send no app version, work without one,
  as before. **The app sends `X-App-Version` only from its own API client**, never from web content it shows (a
  page in a web view or a browser tab sends none), so a page the app hosts is treated as a web page. The calls kept under `capture_id`, `client_id` or `attempt_id` refuse a missing one with their own
  message, as before.
- **The header:** a call sent without the argument takes its ID from the `X-Request-ID` header, when that is an ID
  (16 to 80 of `A-Z a-z 0-9 _ -`; anything else in the header is ignored, never refused). **Both sent and different
  is refused** (`request_id_mismatch`): send the same value in both, or only one. The calls kept under `capture_id`,
  `client_id` or `attempt_id` neither read nor compare the header (see the table); the own check-in calls compare it
  with the payload's `request_id`. One ID belongs to one write: the same ID sent to another call is refused
  (`request_id_used`). That refusal tells only that the ID is taken, never by whom or for what; `request_status` of
  someone else's ID answers exactly as an unknown one. IDs are random, so this tells nobody anything about another
  person's work.
- **The content:** a SHA-256 of what the call was sent is kept beside its first answer (only the hash). A repeat
  with the same content answers the **full first answer** with `repeated: true` (also `self_check_in` and
  `save_capture`); the same ID with **other content** is refused: "This request identifier was already used for a
  different request. Make a new one for this request.", code `request_id_mismatch` (417 in Frappe's terms, a
  validation refusal). The order of keys does not matter.
- **How long:** IDs and their first answers are kept `request_keep_days` (admin setting in Field Face Settings,
  default 90, range 90 to 365). After that a repeat is carried out again, and the record's own state decides (an
  own check-in or a capture answers its entry, with `repeated: true`; a decision answers `not_ready` or `changed`).
- **A resend carries the identical payload.** Keep each write in the outbox exactly as it was first sent (frozen:
  the same photo bytes, the same times, the same `session_attempts`), and send it again unchanged. A payload rebuilt
  for the resend is another request (`request_id_mismatch`).
- **Drop outbox items older than `keep_days`** (in every `request_status` answer): the server has forgotten their IDs,
  so a resend would be carried out again. Ask `request_status` first, and show the person what was not sent.
- **Fields that describe now are read again on a repeat** (P157 review): `face_phone_register` and `face_sync`
  answer a repeat with the first answer, but `phone_state`, `limits`, the clock (`server_now_utc`, `time_zone`),
  `data_epoch` and the face part's `version` are today's. A phone whose face part was taken away since learns it
  from the repeat too.
- **Rate limits count new calls only:** a resend that gets its kept first answer is not counted towards the hourly
  limits (`face_enrol`, `face_identify`, `face_capture`, `face_sync`, `register_device`, `unregister_device`).
- **A payload that is no object** (a list, a text, unreadable JSON) is refused plainly: "The request could not be
  read. Update the app.", code `payload_invalid`, rather than failing as a server error.
- **Undone by the database:** when two transactions collide, the database can undo everything a call wrote. Such a call is
  answered `in_progress` (409), not with a result: nothing of it is kept, and the same call sent again carries it out. An
  online own check-in and a face phone's registration sent again must still be within the time of their cue or challenge;
  later they are refused as any late one is. (Not seen: an undoing after someone else's code committed inside the call.)
- **Still running:** as above, `in_progress` (409). A row whose answer never came (its call ended without
  committing it) is treated as abandoned after 10 minutes: it is removed and the resend carries the request out.
- **Refused:** a refused call keeps nothing, so its ID can be sent again after the correction.
- **Not yet:** team moves (`move`, `enroll`) and `face_withdraw` are being rebuilt (P159) and get the ID then.

**A decision is made on the revision the person saw.** `approvals`, `verifications`, `team` and `entry` give each
entry's `revision`. `verify` and `review` take it back as `revision`; `review_many` takes each entry as
`{"name": …, "revision": …}`. When the entry has changed since, nothing is decided and the call is refused (417,
`TimestampMismatchError`, code `changed` since P158, "This record changed after you opened it. Refresh before
deciding."). Without a
revision the decision is made on the entry as it is now, as before.

### Parts shared by several calls

**A photograph** is a data URL string: `data:image/jpeg;base64,…` (also `png`, `webp`). The whole string is at most
4,000,000 characters; the picture at least 100 pixels on its shorter side and at most 20 megapixels. The server
stores a JPEG of at most 1280 pixels.

**A place** is `latitude`, `longitude` and `accuracy_m` (numbers). `accuracy_m` must not exceed the site's
`maximum_accuracy_m` (200 when not set). When the site has a radius, the place must lie inside it.

**A time.** Every capture sends `gps_captured_at`, the time the location was fetched. It must lie within
`location_max_age_minutes` (a setting, 5 by default; refused with `location_old`) of the capture time.

- Online, the capture time is the server's clock at arrival; the phone's clock is not used. **An online own check-in
  that carries `device_captured_at`** (OUT-2, 10 December 2026: any of them, a resend after its first send never
  arrived or a first send) keeps that time: an online `self_check_in` may carry `device_captured_at` and
  `clock_offset_s` (not signed), and the server takes it, but only inside the window the server's cue proves: never
  before the cue was given (`issue_cue`), never earlier than the arrival minus `check_in_cue_seconds`, never later
  than the arrival. Within that window the phone chooses the time. An unreadable
  time, or none, is the arrival time, as before. The cue itself is still judged at arrival: a resend after the cue's
  window is still refused `cue_expired`.
- Offline, the capture also sends `offline: true`, `device_captured_at` (the phone's clock when it was taken) and
  `clock_offset_s` (server minus phone, in seconds, measured at the last connection, for example from `bootstrap`'s
  `server_now`). The server adds the difference to both times. The corrected time must lie within the last day and
  not more than 2 minutes in the future.

**A late save** (owner, 6 December 2026: "go with recommendation 1 to 5", item 3, on the developer's OUT-1 on #225;
`late_save.py`). The phone may keep a write it could not send (no signal) and send it later, with:

| Field | Needed | What |
|---|---|---|
| `made_at` | for a late save | when the person made it, on the phone's clock: ISO 8601 (`2026-12-06T10:15:00`, or with a zone, `...+05:30` or `Z`; a time with a zone is put on the site's time zone) |
| `clock_offset_s` | no (0) | server minus phone, in seconds, measured at the last connection, as for an offline capture; at most `late_save_max_days` days either way, else `clock_invalid` |

The server corrects the time (`made_at` + `clock_offset_s`) and refuses it when it is older than
`late_save_max_days` (a setting, 5 by default, 1 to 30; `too_old_to_save`; a save made exactly that long ago is still
taken), more than 2 minutes in the future (`time_future`), or unreadable (`time_invalid`). The corrected time is kept
on the request ID's row (`App Request.made_on_phone_at`), beside the row's own time of arrival. A write without
`made_at` is made now, as before. A resend of a late save the server already answered gets its first answer, whatever
its age now. **Decisions are never late saves** (approve, reject, verify, pay, review, decide stay online only): a
decision call sent with `made_at` is refused `online_only` where the call takes the field, and the calls that take no
`made_at` are made now.

Calls that take a late save: `self_correct` (its place is judged against the time it was made, see there), and the
team tasks' `add` and `act` (all actions except the checker's `confirm` and `reopen`; team tasks README), and leave
from the phone, `leave_apply` and `leave_cancel` (P145, P237; see "The person's own leave").

**Identifiers the client makes:** `request_id` and `capture_id` are 16 to 80 characters from `A-Z a-z 0-9 _ -`.

**States of an attendance entry:** `Draft`, `Pending Verification`, `Submitted`, `Verified`, `Approved`, `Rejected`,
`Cancelled` (P24: HR cancelled an approved day; it is not counted, and the worker cannot be marked again from the site for
that shift), `Returned`. `Returned` comes only from before 1 December 2026: since then nobody returns an entry (neither the
approver nor the engineer); such entries stay readable and are still corrected. In `team`, a worker with no entry has the state `Not recorded`.

**Versions:** a team capture carries the entry's `revision`, and the server refuses an edit made from an older one.
`verify`, `review` and `review_many` take no version today.

## Start

### `bootstrap` (any)

Takes nothing. Answers who the person is and what they may do. An account that may not use the app at all (no site
of its own, not the admin (System Manager), no HR role, and no active employee record) is refused with
**403** and the code `no_access` (P134), so the app can say "You are signed in, but this account may not use the
app". **HR and the admin need no Employee record** (P158): an HR Manager, an HR User or a
System Manager without one is let in, with `employee` null and no `check_in_sites`.

| Field | Meaning |
|---|---|
| `user`, `full_name` | The signed-in person |
| `signin_user` | P284: the person's sign-in username at the sign-in service (the user name of their phone key), kept by the business system at every sign-in through the sign-in service; null until their next such sign-in. The app shows it on "Sign in on a computer" as the exact name to type there (P383); it does not compare it with its key's user name |
| `drawn_zones` | P298: this server takes a zone drawn on the map (`site_zones.propose_drawn`): `{min_area_m2, max_area_m2, max_points, margin_m}`, the shape limits the phone checks before signing (the walk's own, but `max_area_m2` is a drawing's: the smaller of `drawn_max_area_m2` and `max_area_m2`) and the check-in margin around the line. An app shows drawing on the map only when it is there; null while a limit cannot be used |
| `employee` | Their Employee ID, or null when no active employee record is linked |
| `fence_times` | P288: true when this person's key phone notes site entries and exits: the owner's `fence_times` is yes, the person checks themselves in and accepted agreement version 6 or later; false otherwise |
| `own_face` | P349: `{consent_text, consent_version}` while the owner's `own_face_hint` is yes and the person has an Employee record whose user link counts (#391): the one-time question on the phone about the "Looks like you" hint (see `own_face`); null otherwise |
| `manager` | true for the admin: a System Manager, or the user Administrator (the role "Field Attendance Manager" is retired, owner 1 December 2026) |
| `hr` | true for an HR Manager or HR User (P158). A hint for the app's menus; every call checks the roles itself |
| `hr_head` | true for the HR Head: the role HR Manager, who works across every project (P159) |
| `chooses_heads` | true for the owner, and before the handover for the first administrator: show the page "Heads and administrators" (P398) |
| `server_now` | The server's clock (the site's local time, `YYYY-MM-DD HH:MM:SS`) |
| `server_now_utc` | The same moment in UTC, ISO 8601 with its offset: `2026-12-01T03:30:00+00:00` (P158) |
| `time_zone` | The site's time zone (System Settings), for example `Asia/Kolkata`; null if it cannot be read (P158) |
| `data_epoch` | The restore marker (P158): a whole number, 0 until the site's data is first put back from a backup, and a new, higher number after every restore or test refresh. When it differs from the one the app kept, the app asks `request_status` again for every save it still holds, since the server may have lost what arrived after the backup |
| `version` | The deployed release (P158): the version of these calls with the commit the server was built from, `0.2.0+<12 characters>` (for example `0.2.0+421473d0c1a2`); plain `0.2.0` when the deployment names no commit |
| `contract` | A 12-character fingerprint of what the apps depend on: every module of ours the app calls, what shapes a phone alert, the admin's answers and the settings, the lists of checks that run before the app's requests, and the fields of the records the app reads (`contract.py`); it changes when they change |
| `minimum_app_version` | The oldest app version this site accepts (`number.number.number`; `0.0.0` without the site setting). The app applies it; the server refuses no call by version |
| `sites[]` | Sites where the person has a team role (all enabled sites for a manager; see `managed`), and since P159 the sites where they do HR's work: every enabled site for the HR Head, their project's for an HR Exec |
| `check_in_sites[]` | Sites where the person may check in themselves; empty when they have no employee record or a supervisor records them |
| `settings` | P141: one flat object of the app's operational settings, then the face numbers of Field Face Settings under their own names (`match_line`, `days_without_sync_stop`, ...). A key the server has no value for is left out, so the app uses its own default. Keys, defaults and ranges: README, "Phone app settings". `modules` is already resolved for the person (their roles' rows, else the company-wide list); `chat_announcement_posters` holds only roles that exist on the site |
| `decision_windows` | P311 (owner and MD, 20 December 2026): how late each kind of signed decision may arrive, so the app keeps a decision no longer than its kind allows and says "Needs signal" before the fingerprint: `hours` (each kind of `attendance`, `team_marks`, `leave`, `tasks`, `machinery_hours`, `petty_cash`, `purchases`, `expenses`, `store_issues`, `payments`, and `other` for a call of no kind: whole numbers, the settings `decision_resend_hours_<kind>` and `decision_resend_hours`; 0: only with signal; and `signal_only`, always 0, no setting: a call that always needs signal, `hr_employee_relink`), `signal_seconds` (`decision_signature_seconds`), `methods` (every signed call, by its full path, to its kind, or to `by_document`: the kind of the document it decides), `documents` (document type to kind), `pay_kind` (`payments`: every pay), the words `other`, `by_document` and `unknown`, and `may_pay` (document types whose approval may pay at once, a Purchase Invoice paid at once: the app takes the fewest hours for them and says "Needs signal", since it cannot tell before). A call of a fixed kind that names a document type of a known kind takes the fewer hours of the two. A call or document type in neither table is `unknown`: the fewest hours of any kind (fail closed); the app does the same, and with no `decision_windows` at all keeps nothing. The server decides again at arrival |
| `settings_version` | P141: the number of the settings in force (0 until the first one is recorded). `phone_state` answers it too; a different number tells the app to read `bootstrap` again. A capture is judged by the settings in force when it was taken, never by an older number the phone sends |
| `employee_name` | P142: the Employee's name; without an Employee record the user's full name, and without that the user ID |
| `roles` | P142: the person's roles, as `frappe.get_roles`, sorted. A hint for the app's screens; every call checks the roles itself |
| `role_word`, `role_words` | P142: the organisation's word for what the person is, for showing "Name (Supervisor)": the first that applies, and all that apply, from `Admin` (System Manager), `HR Head` (HR Manager), `HR Exec` (HR User), `Project Manager` (a site's approver), `Engineer` (a site's engineer), `Supervisor` (a site's supervisor). `role_word` is null and `role_words` empty when none applies |
| `latest_app_version` | P142: the release the download page really offers (marked current in Phone App Settings, its file there and matching its SHA-256); **left out** when it offers none |
| `latest_app_sha256` | REL-7 (6 December 2026): that release file's SHA-256, for the self-update to check the file it downloaded; **left out** with `latest_app_version` |
| `granted` | Owner, 5 December 2026: what the admin gave this person's app beyond their roles' modules (a list; see "What the admin gave this app") |
| `app_download_url` | P143: the download page (`/app-download` on this site), open without signing in, with the QR code |
| `has_mailbox`, `mailboxes`, `office_mailbox` | M3: mailboxes are shared in the present setup (owner, 26 November 2026; no personal mailbox). `mailboxes` lists the addresses of every mailbox the person reaches on the mail server: the account they sign in as (the private `cloud_mail_logins`, else their own address; it may be a shared account) and every group account it belongs to, read through the mail alerts' account-listing login and kept for ten minutes. `has_mailbox` is true when there is at least one; `office_mailbox` is the first, or null (kept for the shape asked for in M3). The app lists every mailbox its own JMAP session gives |
| `chat_name` | CH-T2 (10 December 2026): the person's chat name (the User field `custom_chat_name` that the chat module adds), or null when they have none. Left out on a site without that field (no chat). The app opens Chat only with one; null takes chat off the phone, a missing field changes nothing (P392) |
| `answers_personal_records` | Owner, 27 December 2026: true for the owner and for an HR Head who is no administrator under any account: the app shows them the questions about one personal record (`personal_api.owner_data_list`); false for everybody else. A hint; every call checks again |
| `access_number` | P396 (25 December 2026): one whole number for what the person may do now (their roles, their places in the teams of the switched-on sites, where they check a supervisor, the teams they lead, their Employee record, their chat name on a site with chat). It names nothing and gives nothing; null when it could not be read. See "The access number" |
| `decides_mailboxes` | P398 (27 December 2026): true when `mailbox_list` answers this person (an HR Head who is no administrator, and the owner), so the app shows the screen. From what the server keeps, without asking the sign-in service; false when in doubt |

Each of `sites[]`: `name`, `label`, `project`, `project_name`, `company`, `supervisor`, `approver`, `verifier`
(true or false, what the person **really** is there: a team member in that role; since P158 also for a manager, who
used to get `true` everywhere; `verifier` only where at least one enabled supervisor of the site is assigned to the
person, the same rule that gives an engineer the face part), `managed` (P158: true where a manager sees the site
only as manager, with no team role of their own there; a manager may still act there, as before), `shifts[]`, `shift_now` (the shift the server takes now, as in
`check_in_sites[]`; null for a site without shifts), `team_photo_required` (true unless the site's setting
"A worker marked present needs a photograph" is off; P134), `face_on` (always true: team marking is by face at every site, see `save_capture`. Owner, 1 December 2026:
there is no per-site switch ("Face attendance at this site" is gone) and, after the legal opinion, no server-wide
switch either; kept in the answer for the apps that read it), `supervisors[]` (`user`, `label`), `assets[]` (`name`, `label`),
and since P159 (owner, 1 December 2026): `hr_exec` (the person is the site's HR Exec), `may_register` (they register
faces here: the site's HR Exec, the HR Head or the admin, never a project manager), `may_request_team` (they ask for
team setups and changes here: the same people), `may_approve_team` (the approval screen names them for team setups
or changes here), `departments[]` (the departments they mark for here; a worker of another team of these departments
is marked too, flagged for the project manager; empty for a project manager).

Each of `check_in_sites[]`: `name`, `label`, `project`, `latitude`, `longitude`, `radius_m`, `maximum_accuracy_m`,
`shifts[]`, `shift_now` (the shift the server would take for a check-in now; null for a site without shifts),
`self_photo_required` and `own_face_required` (since P172, 2 December 2026, **always true**: every own check-in is a
selfie from the key phone, checked against the person's own registered face; the site switches are gone; kept in the
shape for the apps that read them), and since 2 December 2026 `no_location_allowed` (the admin marked the site "Poor
GPS site": a check-in or check-out without a location is taken here; everywhere else it is refused with
`location_needed`) and `no_location_face_required` (true wherever `no_location_allowed` is: a check-in without a
location always needs the selfie, checked against the person's own registered face with the live check, whatever
`self_photo_required` and `own_face_required` say), and `work_from_home_today` (P174: today is a day of work from home
approved with the person's leave application; the fence does not apply, the selfie and a location are needed, see
`self_check_in`). The fence is there so the client can warn before sending; the server decides.

Each of `shifts[]` (only the shifts the site has: a site with only a day shift has one; P134): `name`, `label`
(`Day` or `Night`), `start`, `end` (`HH:MM`), `attendance_date` (the date an
entry made now would belong to; a night shift belongs to the date it starts).

#### Each value of `settings` and its type

Exactly what the server sends (`app_settings.phone_values`; Field Face Settings for the face numbers), so the app reads
each key by its type and never falls back to its own default for a value it merely failed to read:

- **A whole number** is a JSON integer (`12`, never `"12"` or `12.0`); **a decimal number** is a JSON number with a
  fraction (`0.45`).
- **A yes or no** is the text `"yes"` or `"no"`, never `true`/`false` or `1`/`0` (whatever an admin or a script
  stored, the server answers one of these two words).
- **A choice** is one of the texts listed, exactly as written (case included).
- **A list** is a JSON array of texts, in the order the admin set them. `modules` is already the person's own list:
  when one of their roles has a row in "Modules by role", the modules of all their rows in the app's order
  (`cockpit`, `tasks`, `inbox`, `chat`, `mail`, `hr`, `drive`), else the company-wide list as set.
- Every key below is always sent, with a value of its type (never `null`), except `mail_company_domains`, which is
  left out while it is empty. A key not in this table is not sent; `latest_app_version` is `bootstrap`'s own field.

| Key | Type | Values | Default |
|---|---|---|---|
| `modules` | list of texts | each one of `"cockpit"`, `"tasks"`, `"inbox"`, `"chat"`, `"mail"`, `"hr"`, `"drive"`; never empty | `["cockpit", "tasks", "inbox", "chat", "mail", "hr"]` |
| `lock_away_minutes` | whole number | 1 to 30 | `3` |
| `lock_misses` | whole number | 3 to 10 | `5` |
| `offline_lock_hours` | whole number | 1 to 24 | `12` |
| `remind_hours` | whole number | 1 to 24 | `2` |
| `language` | text | `"en"` | `"en"` |
| `attendance_unapproved_shown_as` | text | `"waiting"`, `"present"` | `"waiting"` |
| `own_request_fingerprint` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"no"` |
| `leave_apply` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"yes"` |
| `payslips` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"yes"` |
| `tasks_small_step_fingerprint` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"no"` |
| `tasks_count` | list of texts | each one of `"overdue"`, `"today"`, `"to_confirm"`; never empty | `["overdue", "today", "to_confirm"]` |
| `tasks_soon_days` | whole number | 1 to 30 (P310: "due soon" and "this week" are today and the next days up to this many, on the server and in the app; also the due date the app suggests for a new task) | `7` |
| `late_signature_kinds` | list of texts | each one of `"correction"`, `"check_out"`, `"tasks"`; never empty (P217, S10: the saves the app may send on their late signature alone; one left out waits for the open app) | `["correction", "check_out", "tasks"]` |
| `decision_signature_seconds` | whole number | 30 to 600 | `120` |
| `decision_resend_hours` | whole number | 1 to 72 (P217, S10: how long after the fingerprint the app may still send a signed decision again by itself, after a lost answer or no signal; the app reads it from here and never assumes 24) | `24` |
| `decision_resend_hours_attendance` | whole number | 0 to 24 (P311: how long after the fingerprint a signed decision on attendance may arrive; 0: only with signal) | `24` |
| `decision_resend_hours_team_marks` | whole number | 0 to 24 (P311: how long after the fingerprint a signed decision on team marks may arrive; 0: only with signal) | `24` |
| `decision_resend_hours_leave` | whole number | 0 to 24 (P311: how long after the fingerprint a signed decision on leave may arrive; 0: only with signal) | `24` |
| `decision_resend_hours_tasks` | whole number | 0 to 24 (P311: how long after the fingerprint a signed decision on tasks may arrive; 0: only with signal) | `24` |
| `decision_resend_hours_machinery_hours` | whole number | 0 to 24 (P311: how long after the fingerprint a signed decision on machinery hours may arrive; 0: only with signal) | `24` |
| `decision_resend_hours_petty_cash` | whole number | 0 to 24 (P311: how long after the fingerprint a signed decision on petty cash may arrive; 0: only with signal) | `4` |
| `decision_resend_hours_purchases` | whole number | 0 to 24 (P311: how long after the fingerprint a signed decision on purchases may arrive; 0: only with signal) | `4` |
| `decision_resend_hours_expenses` | whole number | 0 to 24 (P311: how long after the fingerprint a signed decision on expenses may arrive; 0: only with signal) | `4` |
| `decision_resend_hours_store_issues` | whole number | 0 to 24 (P311: how long after the fingerprint a signed decision on store issues may arrive; 0: only with signal) | `4` |
| `decision_resend_hours_payments` | whole number | 0 to 4 (P311: how long after the fingerprint a signed decision on payments (bank transfers and payouts) may arrive; 0: only with signal) | `0` |
| `send_key_idle_days` | whole number | 1 to 30 (P311: the send-only token rests after this many days without opening the app) | `3` |
| `chat_one_to_one` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"no"` |
| `chat_announcement_posters` | list of texts | role names that exist on the site; may be empty | `["HR User"]` |
| `chat_pin_announcements` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"yes"` |
| `chat_pinned_rooms` | list of texts | room addresses (`#room:server`); may be empty | `[]` |
| `chat_own_site_first` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"yes"` |
| `chat_archive_hours` | whole number | 1 to 720 | `72` |
| `chat_keep_days` | whole number | 1 to 30 | `7` |
| `chat_make_task` | text | `"nobody"`, `"managers"` | `"managers"` |
| `mail_save_attachments` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"no"` |
| `mail_company_domains` | list of texts | domain names in lower case; **left out** when empty | `[]` |
| `auto_check_out_hours` | whole number | 1 to 24 | `12` |
| `location_max_age_minutes` | whole number | 1 to 30 | `5` |
| `late_save_max_days` | whole number | 1 to 30 | `5` |
| `face_approve_on_phone` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"no"` |
| `exception_record_day_on_phone` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"no"` |
| `hr_attendance_on_phone` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"no"` |
| `fence_times` | text, `"yes"` or `"no"` | `"yes"`, `"no"` (P288, owner only: yes: the key phones of people who check themselves in record their own site's fence entry and exit times in their shift, see "Site entry and exit times"; no: nothing is recorded) | `"no"` |
| `fence_shift_margin_minutes` | whole number | 0 to 180 (P288: minutes before and after a shift in which entry and exit times are recorded) | `30` |
| `fence_keep_days` | whole number | 1 to 90 (P288: days the times are kept; a missed check-in can be claimed only within them) | `45` |
| `photo_max_side_px` | whole number | 640 to 1920 | `1280` |
| `key_unused_days` | whole number | 1 to 90 | `7` |
| `trace_visible_to` | text | `"admin"`, `"all"` | `"admin"` |
| `date_format` | text | `"dd-MMM-yy"`, `"d MMM yyyy"`, `"dd-MM-yyyy"`, `"dd/MM/yyyy"`, `"yyyy-MM-dd"` (P363: month names are the fixed English three letters; an app that does not know a value uses its own default) | `"dd-MMM-yy"` |
| `time_format` | text | `"24h"`, `"12h"` | `"24h"` |
| `check_in_grace_minutes` | whole number | 15 to 240 | `60` |
| `check_in_cue_seconds` | whole number | 10 to 120 | `30` |
| `check_in_offline_allowed` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"yes"` |
| `same_network_rule` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"no"` |
| `same_network_check_minutes` | whole number | 15 to 30 | `15` |
| `signout_on_unauthorized_client` | text, `"yes"` or `"no"` | `"yes"`, `"no"` | `"no"` |
| `boundary_corner_points` | text, `"yes"` or `"no"` | `"yes"`, `"no"` (P302: no: the walk page offers only the walk; `site_boundary_service.start` with `way=corners` is refused `corner_points_off`) | `"yes"` |
| `boundary_corner_offset_max_m` | whole number | 5 to 100 (P302: the longest typed distance to a corner nobody can reach; longer: `offset_too_far`) | `50` |
| `boundary_corner_offset_manual_max_m` | whole number | 5 to 30 (P302: the longest typed distance with a direction picked by hand; longer needs the compass: `offset_too_far`) | `15` |
| `boundary_corner_min_stood` | whole number | 3 to 20 (P302, #430: the fewest corners stood on, not typed, in a corner walk; fewer: `close` is refused `too_few_stood`) | `3` |
| `private_network` | text, `"yes"` or `"no"` | `"yes"`, `"no"` (P241, B71, owner only: yes only where phones can join, then the app on the key phone asks `pn_join` and sends its own requests through the private network; no: exactly as before) | `"no"` |
| `match_line` | decimal number | 0.38 to 0.7 | `0.45` |
| `match_margin` | decimal number | 0.02 to 0.2 | `0.05` |
| `resembles_floor` | decimal number | 0.2 to 0.4 | `0.3` |
| `reregistration_attempts` | whole number | 2 to 10 | `3` |
| `reregistration_days` | whole number | 1 to 30 | `7` |
| `reregistration_min_hours` | whole number | 0 to 48 | `1` |
| `attempt_window_minutes` | whole number | 1 to 120 | `10` |
| `picks_before_block` | whole number | 1 to 20 | `5` |
| `failed_checks_mark_by_hand` | whole number | 1 to 5 | `5` |
| `hand_marks_before_reregistration` | whole number | 3 to 5 | `3` |
| `face_count_window_days` | whole number | 7 to 30 (P310: the rolling days hand marks are counted over, for re-registration and the supervisor review) | `7` |
| `hand_mark_review_percent` | whole number | 5 to 15 | `10` |
| `days_without_sync_stop` | whole number | 1 to 3 | `2` |
| `days_without_contact_wipe` | whole number | 1 to 30 | `7` |
| `attestation_list_max_days` | whole number | 1 to 14 | `3` |
| `adaptive_templates` | whole number | 0 to 10 | `3` |
| `identify_per_hour` | whole number | 10 to 600 | `120` |
| `capture_per_hour` | whole number | 10 to 600 | `120` |
| `queue_photo_per_hour` | whole number | 10 to 600 | `120` |
| `enrol_per_hour` | whole number | 5 to 200 | `40` |
| `request_keep_days` | whole number | 90 to 365 | `90` |
| `recheck_tries` | whole number | 1 to 5 | `3` |
| `recheck_stale_minutes` | whole number | 2 to 30 | `5` |
| `speed_record` | text, `"yes"` or `"no"` | `"yes"`, `"no"` (P336: whether this person's phone records how fast the app works; absent from an older server: no) | `"yes"` |
| `computer_sign_in` | text, `"yes"` or `"no"` | `"yes"`, `"no"` (P422: whether this person may sign in on a computer with two characters from the app now; the server says no while its setting or the sign-in service is not ready; see `docs/guides/phone-code-signin.md`) | `"no"` |

### The download page (P143; no call, two public addresses)

Open without signing in, because a new person has no key yet (owner, 1 December 2026); the proxy lets exactly these
two addresses past the sign-in gateway, GET only, limited per address and hour (`app_download_per_hour`).

- `/app-download`: a plain page (no scripts) with the current release's version, size and SHA-256, the download
  button, short install steps and a QR code for the page's own address (so a printed QR always leads to the newest
  release). Without a current release, or when the file is missing or does not match its SHA-256: "No release is
  offered at the moment".
- `/app-download/app.apk`: the file (`application/vnd.android.package-archive`), served by the web server with range
  requests, so a broken download resumes; **404** when no matching release is offered.

Publishing a release: `docs/sop/app-release.md`.

## The person's own attendance

### `self_check_in` (POST)

Takes `payload`:

| Field | Needed | Meaning |
|---|---|---|
| `site` | yes | One of `check_in_sites[]` |
| `shift` | no | Leave it out: the server chooses the shift from the time (P122). An older app's shift is still taken |
| `request_id` | yes | Made by the client; the same one on a retry |
| `photo` | yes | The selfie (P172: always; refused with `photo_needed` without it) |
| `signed`, `signature` | yes (P172) | The check-in signed by the phone's key: `signed` is base64url of a UTF-8 JSON object with `user`, `site`, `request_id`, `latitude`, `longitude`, `accuracy_m`, `no_location`, `offline`, `device_captured_at`, `photo_sha256` (SHA-256, hex, of the photo's bytes exactly as sent in `photo`: base64-decoded, before any re-encoding; the server keeps a re-encoded copy, which is never what is signed), `cue_id`, `cue`, `cue_result`, each the same as sent in `payload` (an absent field is signed as absent or null); **the app also signs `mock_location`, `gps_captured_at` and `clock_offset_s`** (owner, 6 December 2026, CI-7): the server ignores them in `signed` today and compares them from a later contract version, announced on the project thread first; `signature` is ECDSA P-256 with SHA-256 by the key, base64url (DER or r‖s), over `unformat-check-in-v1` + a newline + the **decoded** bytes of `signed` (the UTF-8 JSON itself, not the ASCII of its base64url text; CI-2 on #225, 6 December 2026) |
| `cue_id`, `cue`, `cue_result` | yes (P172) | Online: the step `check_in_cue` gave (`cue_id`, `cue`) and `cue_result` `passed`. Offline: no `cue_id`; the app's own random step (`blink`, `turn_left`, `turn_right`) and its result, recorded for the approver |
| `latitude`, `longitude`, `accuracy_m`, `gps_captured_at` | yes, unless `no_location` | The place and its time |
| `no_location` | no | `true` when the phone has no location at all; send no coordinates with it. Only where `check_in_sites[].no_location_allowed` (a "Poor GPS site"; owner, 2 December 2026), and then with `photo`; elsewhere refused with `location_needed` |
| `mock_location` | no | `true` when the phone marks the location as made up; the check-in is then refused |
| `remarks` | no | At most 2,000 characters |
| `offline`, `device_captured_at`, `clock_offset_s` | offline only | See "A time" |

Answers `name`, `state`, `check_in_time`, `captured_offline`, `shift` and `attendance_date` (the ones the server
took), `location_missing`, since 1 December 2026 `outside_fence` and `hr_confirmation_required`, and since 2 December
2026 `work_from_home` (P174). The state is
`Submitted`, or `Approved` at once at a site that needs no approval or for the site's own approver (online only, and
never without a location).

**Without a location** (owner, 2 December 2026, the developer's 1.10 to 1.12 on #225): `no_location` is accepted
only at a site the admin marked **Poor GPS site** (`check_in_sites[].no_location_allowed`); at any other site it is
refused with `location_needed` ("Turn on location to check in"), for everyone, a project manager at their own site
included, before anything is kept. Where it is accepted, the selfie is always needed (`photo_needed`) and checked
against the person's own registered face with the live check (the refusals of "Face check at own check-in" below),
whatever the site's selfie and face settings say; the entry is marked `location_missing`, keeps the score as
`face_score` and always goes to an approver. A person's days with an own check-in or check-out without a location (a day once) are counted over a rolling
7 days: when they reach `no_location_review_count` (Field Attendance Exception Settings, default 3, 1 to 7) a
**No-location review** opens for whom the approval screen names (`no_location_review_approver`, default either the
project manager or the HR Head), at most one per person in 7 days (see "Attendance exceptions"). The answer does not
change.

**A site approver's (project manager's) own check-in at their own site** (owner, 1 December 2026: they go out on
official work) has **no fence**: outside it, or without a location (`no_location`, at a Poor GPS site only, as above), it is accepted, not refused,
and marked `outside_fence` or `location_missing` with `hr_confirmation_required: true`. It is then never approved
automatically and never goes to the site's approvers: HR and the admin are told (bell and Inbox, no names in the
text) and confirm or reject it with `hr_confirm`. Inside the fence it works as before (approved at once, online).
The location must still be accurate enough (`location_inaccurate`) and real (`mock_location`). Everyone else's own
check-in keeps the fence (`outside_fence`). Their own check-out works the same way since 1 December 2026 (see
`self_check_out`); everyone else's check-out keeps the fence.

**The selfie, the key phone and the cue (P172; owner, 2 December 2026).** At every site (the site switches "Own
check-in without a selfie" and "Face check at own check-in" are gone), the selfie is checked against the person's own
registered face on the server: refused with `face_not_registered` (no registered face), `own_face_not_matched`
(below the match line), `not_live`, `no_clear_face`, `engine_off` or `engine_failed`. The entry keeps the score as
`face_score`. The check-in comes only from the key phone (`phone_only` otherwise), signed by its key (`signature_needed`,
`signature_invalid`, `signature_mismatch` when a field sent differs from the one signed, `key_check_unavailable`
when the sign-in service cannot give the key); online with the server's cue from `check_in_cue`, used once and within
`check_in_cue_seconds` (`cue_invalid`: unknown, used, someone else's or another step; `cue_expired`; `cue_failed`:
not done). **Offline** (no signal at the photo; `offline: true`): taken with the app's own cue (`cue_needed` without
one), kept as `cue_offline`, matched by the server when it arrives and counted by its capture time; one the server
cannot match is kept with the reason in `own_face_problem` and goes to an approver; an offline check-in is never
approved without one. The owner's switch `check_in_offline_allowed` (default yes) can refuse offline check-ins
(`offline_check_in_off`). The entry keeps `key_signed`, `check_in_device`, `cue`, `cue_result`, `cue_offline` and
`own_face_problem`.

### `check_in_cue` (POST, P172)

One random step for the person's next own check-in: answers `cue_id`, `cue` (`blink`, `turn_left` or `turn_right`) and
`expires_in_s` (`check_in_cue_seconds`, default 30). Only from the key phone (`phone_only`). The step is used once.

Where `check_in_sites[].own_face_required` (P155: the site's "Face check at own check-in" is Required and face
attendance is on), the selfie is always needed and checked against the person's own registered face on the server:
refused with `face_not_registered` (no registered face), `own_face_not_matched` (below the match line), `not_live`
(below the live line, or, since 2 December 2026, no live reading at all, for every own-face check: a site that
requires it, a check-in or correction without a location, a work-from-home check-in; never passed silently),
`no_clear_face`,
`engine_off` or `engine_failed`. The entry keeps the score as `face_score`.

**On a day of approved work from home** (P174, part of P172; owner, 2 December 2026): when the shift's day lies within
the work-from-home days of the person's approved leave application (Frappe HR's Leave Application, "Work from home",
decided by their leave approver on record; see "Work from home" below), the check-in is taken **away from the site**:
- a real location is needed (`no_location` is refused with `location_needed`, at a Poor GPS site too) and accurate
  enough (`location_inaccurate`); it is recorded, never refused by the fence, and `outside_fence` says whether it was
  outside;
- the selfie is always needed (`photo_needed`) and checked against the person's own registered face with the live
  check (`face_not_registered`, `own_face_not_matched`, `not_live`, `no_clear_face`, `engine_off`, `engine_failed`),
  whatever the site's selfie and face settings say;
- the entry is marked `work_from_home` with its `leave_application`, and goes to the site's approvers as any own
  check-in ("Work-from-home check-in ready for review"; approved at once only where the site needs no approval), never
  to HR's away confirmation (`hr_confirmation_required` false): the leave approver already approved the day away;
- **a supervisor is refused** (`wfh_not_for_supervisors`), also when they became a supervisor after it was approved;
- **everything else is as an own check-in at the site (P172):** from the key phone (`phone_only`), signed by its key
  (`signed`, `signature`), with the cue (online the server's from `check_in_cue`, offline the app's own, matched on
  arrival and sent to an approver when unmatched). Work from home skips only the fence. Its correction is signed the
  same way, and its check-out comes only from the key phone.

A retry with the same `request_id` answers `name` and `state` only, and changes nothing. A second check-in for the
same shift and day is refused.

### `self_correct` (POST)

Puts a **returned** own check-in right and sends it again (P122). A **rejected** one cannot be corrected: a
rejection is final (code `rejected_final`; owner, 30 November 2026). Takes `payload`: `name` (the entry), `remarks`
(what was corrected; needed), `revision` (the one the screen showed; optional, as for decisions), `request_id`
(optional, as for `self_check_out`), the place as for `self_check_in` (or `no_location`, only at a Poor GPS site, and
then with a new `photo` checked against the person's own registered face, as a check-in without a location;
`location_needed` elsewhere), `mock_location`, and `photo` when the entry has none and the site wants one.

**Kept on the phone without signal** (owner, 6 December 2026; "A late save"): the payload also carries `made_at` and
`clock_offset_s`, and (as an offline check-in) `offline: true` with the app's own `cue` and `cue_result`. The
correction is refused `too_old_to_save` when made longer ago than `late_save_max_days`; its `gps_captured_at` gets the
same clock correction and must lie within `location_max_age_minutes` of the time it was made (not of its arrival;
`location_old`). `device_captured_at` is not used for a late correction. **Sent with the send-only token** (BG-S6), it
also carries `late_signed` and `late_signature` (see "Sending while the phone is locked").

**Proven by its late signature alone** (P217, S10, BG-S11 and BG-S12; owner, 11 December 2026): a late correction
(`offline: true` with `made_at`) that has no check-in signature (`signed`) is taken when its `late_signed` and
`late_signature` are valid, with the send-only token or without it: the late document is then the proof the
check-in's signature would give (the same key, the same fields). Refused as a late save with the token
(`signature_needed`, `signature_invalid`, `signature_mismatch`); and `late_signature_off` when the owner left the kind out of
`late_signature_kinds`: `correction`, `check_out` or `tasks`, all three by default). With the open app's session and
the correction's own signature, the late fields are ignored, never refused (BG-S12).

Answers `name`, `state` (`Submitted`), `revision`, `location_missing`. The check-in time stays the first one; the
entry goes to the site's approvers again and is never approved without one.

**A work-from-home entry** (P174; defensive, since nobody returns an entry from 1 December 2026, `return_off`) is
corrected by the work-from-home check-in's rule while the day's work from home is
still approved: a real location, recorded and never fenced (`location_needed`, `location_inaccurate`), a new selfie
(`photo_needed`) checked against the person's own registered face with the live check, never for a supervisor
(`wfh_not_for_supervisors`); the answer carries `work_from_home: true`. When the day's work from home is no longer
approved (the leave was cancelled), the entry loses its marks (`work_from_home`, `leave_application`,
`outside_fence`) and is corrected as any own check-in, with the fence.

### `self_check_out` (POST)

Takes `payload`: `name` (the check-in's entry), `latitude`, `longitude`, `accuracy_m`, `gps_captured_at` (or
`no_location`, only at a Poor GPS site: refused with `location_needed` elsewhere, for everyone; owner, 2 December
2026), `mock_location`, and the offline fields when offline. No photograph. A check-out without a location says so
in `checkout_method` (`Self check-out, no location`). It needs no selfie, and it counts towards the person's 7-day
no-location review like a check-in without a location (owner, 2 December 2026). **With the send-only token** (BG-S1,
owner, 6 December 2026) only a check-out taken without signal (`offline: true`), signed (`late_signed`,
`late_signature`; see "Sending while the phone is locked"); an online one is refused `send_only`.

Answers `name`, `check_out_time`, `checkout_method` (`Self check-out` or `Self check-out (offline)`), and
`request_id` when `payload` had one. Since 1 December 2026 also `outside_fence` (the check-out was outside the site's
fence) and `hr_confirmation_required`: since 2 December 2026 (4.6 on #225) true only when **this check-out** waits
for HR (a project manager's own check-out away from the site or without a location), never because HR confirmed the
check-in earlier; a check-out inside the fence after a confirmed away check-in answers false.

**A site approver's (project manager's) own check-out at their own site** (owner, 1 December 2026, Q5: the same as
their check-in) has no fence: outside it, or without a location, it is accepted, `checkout_method` says
`, outside the fence` or `, no location`, the entry is marked `checkout_outside_fence` and `hr_confirmation_required`,
and HR and the admin are told (no names in the text). One HR decision covers the day: a check-in still waiting is
decided with its check-out; a day already approved stays approved and waits for HR's confirmation of the check-out
(`hr_confirm`; an earlier confirmation of the check-in is cleared, and kept in the entry's versions). Everyone else's
check-out keeps the fence (`outside_fence`). A repeat answers the check-out already recorded. It is refused before the check-in time and after the automatic check-out
12 hours later.

**A work-from-home day's check-out** (P174): the entry's check-in was marked `work_from_home`, so the check-out is
taken where the person is, located and recorded, never refused by the fence, and never waits for HR.

### Work from home (P174; owner, 2 December 2026)

Asked and decided on **Frappe HR's own Leave Application**, which gets a "Work from home" part (custom fields, made at
migrate; `custom_hr/work_from_home.py`):

| Field | Who | What |
|:--|:--|:--|
| `custom_work_from_home` | the person | tick to work from home on days of this leave |
| `custom_wfh_from_date`, `custom_wfh_to_date` | the person | the first and last work-from-home day, within the leave; empty: the whole leave |
| `custom_wfh_leave_only` | the approver | "Approve the leave only, not work from home" |
| `custom_wfh_status` | the server | `Requested` on a draft (whatever is sent), then `Approved` or `Refused` at the submit, `Cancelled` with the leave |
| `custom_wfh_decided_by`, `custom_wfh_decided_at` | the server | who submitted the decision, and when |

The rules, checked by Frappe HR's own document events (`validate`, `before_submit`, `on_cancel`), so they hold in the
Desk, the HR app, a workflow and the API alike:
- **Supervisors cannot have it** (`wfh_not_for_supervisors`): a person who holds Field Supervisor or is a Supervisor
  member of a site. Frappe HR's own **Attendance Request** with the reason "Work From Home" is refused for them too.
- The application must name the person's **leave approver on record** (`wfh_approver_not_on_record`): the
  Employee's Leave Approver, or when it has none, one of their department's leave approvers. Never the person
  themselves under any account (`wfh_own_request`: the same user, employee record, mail address or mobile number).
- **Decided with the leave, by that approver:** submitting the leave as Approved approves work from home only when the
  one submitting is an approver on record and did not tick "leave only"; anyone else approving the leave with work from
  home still asked is refused (`wfh_approver_only`): they tick "leave only", or the approver decides. A rejected leave
  refuses it; a cancelled one cancels it.
- Wrong days: `wfh_dates_invalid`.

**The HR attendance of a work-from-home day:** Frappe HR makes an "On Leave" attendance for every day of an approved
leave, and refuses a second attendance on a date. So an approved work-from-home check-in is linked to that day's
attendance (`attendance` on the entry: only that leave's own submitted "On Leave" record), never a second one beside
it; any other attendance on that day (Absent, Half Day, another shift) is refused with `attendance_exists`, for HR to
put right. The day stays as Frappe HR's leave record says (counted as leave). Whether a work-from-home day should count as leave is for the owner and HR to decide.

**Who is a supervisor here:** a person who holds Field Supervisor, is a Supervisor member of a site, or is an
engineer who leads a team of their own (P159). **An approver the person set themselves** is not on record: the
newest change of their Employee record's leave approver, or (when the department's approvers count) of their
department, made by the same human (ERPNext keeps the Employee's versions). Department keeps no versions, so when its
approvers count and the person may edit Departments (an HR Manager), they do not count either. Fail closed: such a
person gets work from home only once someone else sets their leave approver on their Employee record.

**A supervisor's work on a day of approved leave** (they have no work from home): every Field Attendance Entry they
record that day (`captured_by`, their own check-in included) is marked `leave_day_flagged` with the
`leave_application`, and the site's project managers are told once a day (bell and Inbox: "A supervisor is working on
a day of approved leave: their work today is flagged"). A half day of leave on that day is not flagged. A leave
approved **after** the supervisor recorded entries on its days flags those entries too, when it is submitted (and
tells the project managers once for each day not told before, per approval: an amended leave tells again); a
cancelled leave takes its flags back. Each such change leaves a note on the entry. **A work-from-home entry whose day
is no longer approved** (the leave was cancelled while it waited) cannot be approved (`wfh_not_approved`): it was
never fenced; the approver rejects it, and the day is put right in the attendance exception the rejection opens.
When the leave was amended, the amendment's approval counts (the entry is linked to it). Nothing else is refused: the
project
manager and HR decide.

No settings: the decision names none, and each rule is the owner's.

### `my_attendance` (GET)

Takes nothing, or `month` (`YYYY-MM`; P237, S-A on #225, 13 December 2026). Without it: the person's own check-ins,
newest first, at most 100, as before. With it: every own check-in of that month, newest first (at most 500), so older
months can be read one by one; a month that cannot be read is refused `month_invalid`. An empty list when no employee
record is linked. Each: `name`, `site`, `shift`, `attendance_date`, `state`, `check_in_time`, `auto_checkout_at` (when the
automatic check-out is due, fixed at check-in; AT-1, 10 December 2026), `check_out_time`,
`checkout_method`, `captured_offline`, `location_missing`, `revision` (send it to `self_correct`), `review_remarks`,
`attendance` (the HR Attendance, once approved), and `half_day`.

`half_day` (P24; owner, 23 December 2026) is on each row here, on each worker of `team` and in `entry`. It is `null` unless the entry
is `Cancelled`; then it says what the submitted HR Attendance of that worker and date makes of the day now:

| Value | When |
|---|---|
| `true` | a `Half Day` of the same shift: the day became a Half Day |
| `false` | none, only `Absent`, or only the approved day of the worker's other shift (it names its own check-in): the day is not counted |
| `null` | any other one of the same shift or without a shift, or one of any shift that names no check-in: HR marked the day by hand, corrected the Half Day, or a leave was approved |

The approved day of the worker's other shift of that date changes nothing. On `null`, or without the field (an older server), an app says only
that HR changed the day, never "not counted".

## The person's own leave

P145 and P237 (S-A on #225, 13 December 2026). Frappe HR's own **Leave Application**, as the signed-in person: their
permissions and Frappe HR's own rules (balance, overlap, blocked days, the leave approver, the "Work from home" part
of P174) decide again on every save, as on the web. These calls add only that the employee is always the caller's own
active Employee record (never a value sent), that a resend never makes two (`request_id`, P157), and the late save.
They are for the person's own requests only, whatever roles the caller holds; another person's is refused
`not_yours` (403). HR decides other people's leave through the approvals. Refusals of Frappe HR itself (no balance,
overlap, a blocked day, no permission) come back as Frappe's own errors with their sentence.

### `leave_apply` (POST)

Takes `payload`:

| Field | Needed | What |
|---|---|---|
| `leave_type` | yes | a Leave Type of the site (`leave_type_needed` when empty) |
| `from_date`, `to_date` | yes | `YYYY-MM-DD` (`leave_dates_needed`; the last before the first: `leave_dates_invalid`) |
| `half_day` | no | `1` or `0`; `half_day_date` for a leave longer than one day (one day of leave: that day) |
| `description` | no | the reason, at most 2,000 characters |
| `leave_approver` | no | only one of the person's leave approvers on record (the Employee's own, else their department's; never the person; none when the person set them themselves), else `leave_approver_invalid`; left out: the Employee's own leave approver when it is one on record, else none (Frappe HR decides) |
| `work_from_home`, `wfh_from_date`, `wfh_to_date` | no | P174's "Work from home" part (never for supervisors; rules in "Work from home") |
| `request_id` | yes from the phone app | P157: a resend answers the first answer with `repeated: true`; the same ID with other content is refused `request_id_mismatch` (`made_at` and `clock_offset_s` are not part of the content: the same request kept and sent later is a repeat) |
| `made_at`, `clock_offset_s` | for a late save | see "A late save" (`too_old_to_save`, `time_future`, `time_invalid`, `clock_invalid`) |

Every other field sent (`employee`, `company`, `status`, `docstatus`, ...) is ignored. `leave_cancel` takes `name` only as plain text. Makes a draft with status
`Open`, which is how Frappe HR sends it to the leave approver. Answers `name`, `status` (`Open`), `docstatus` (0),
`modified`, `leave_approver`, `total_leave_days`, `request_id`; the request ID's row names the leave it made.
Refused: `leave_apply_off` (403; the admin's `leave_apply` is `"no"`), `no_employee` (403), `leave_invalid` (a field
that cannot be read, a reason too long), `leave_approver_invalid`; Frappe HR's own refusals of the save (overlap,
balance, blocked days, its other rules) `leave_refused` (417) with Frappe HR's sentence, a permission refusal
`not_allowed` (403). With none sent, the leave approver is Frappe HR's own default as its web form fills it (the
Employee's leave approver, else the department's first) when it is one on record.

### `leave_cancel` (POST)

Takes `name`, `modified` (the version the person read; recommended), `request_id`, and for a late save `made_at`,
`clock_offset_s`. Withdraws the person's own request while it is still a draft with status `Open`: its status becomes
`Cancelled`: discarded as the person, Frappe HR's own way to withdraw a draft (docstatus 2; Frappe HR's `on_discard`
sets the status), so an ordinary employee can do it (`status` itself is at permission level 1); nothing is deleted.
`modified` is compared as a moment (any form of the same time), on the record read locked, so a submit meanwhile is
never withdrawn. A refusal that already names its code (work from home's `wfh_*`) and a passing one (read-only mode,
a locked document `DocumentLockedError`, a rate limit; for `leave_apply` too) come unchanged, to be tried again. Answers as `leave_apply`, with `already: true` when it was
withdrawn or cancelled already (a resend after a lost answer is no error). Refused: `not_yours` (403; also for a
name that does not exist, so the call never tells whether one does),
`leave_changed` (it changed since `modified`; read it again), `leave_refused` (Frappe HR did not withdraw it),
`not_allowed`, `leave_decided` (approved, rejected or submitted: the
leave approver or HR cancels it; Frappe HR's own Cancel needs the key phone, see "Device and presence security").

### `my_leave` (GET)

Takes `start` (default 0) and `limit` (default 50, at most 100). Answers `requests[]` (the person's own Leave
Applications, newest first, then by name so pages stay stable, read as the person), `start`, `limit` and `more` (true when the page is full: ask again
with `start` + `limit`). Each: `name`, `employee`, `leave_type`, `from_date`, `to_date`, `total_leave_days`,
`half_day`, `half_day_date`, `description`, `status`, `docstatus`, `leave_approver`, `posting_date`, `modified` (send it
to `leave_cancel`), and where the site has them `custom_work_from_home`, `custom_wfh_from_date`, `custom_wfh_to_date`,
`custom_wfh_status`.

## Team attendance

### `team` (any)

Takes `site`, `shift`, and optionally `search` (part of a name or an Employee ID) and `offset` (P237, S-A on #225:
the first worker of the page, default 0; the next page is `next_offset`).

Who: anyone with a team role at the site, and the project's HR Exec, the HR Head and the admin (P159: they ask for
team changes). A supervisor or engineer sees their own workers and, since P159, every worker of the departments they
mark for (`other_team`); an approver, the HR Exec, the HR Head and the admin see all.

Answers `workers[]` (at most 500 from `offset`, by name, then Employee ID), `total`, `truncated` (true when workers
after this page remain), `offset`, `next_offset` (the `offset` of the next page, or null), `attendance_date`,
`missing` (workers with no entry, a draft or a returned one; of the whole team, not the page).

Each worker: `employee`, `employee_name`, `designation`, `machine_required`, `supervisor`, `locked` (HR or the
admin reserved this assignment; before 1 December 2026 an approver did), `assignment_source` (`Approver` for a
reserved one, the value older apps know), `entry` (the entry's name, or null when there is none or the person may not
open it), `state`, `half_day` (as in `my_attendance`; also `null` where `entry` is), `revision`, and what the person may do: `can_capture`, `can_edit`, `can_transfer` (P159: the
project's HR Exec, the HR Head and the admin may **ask** for a team change; nobody moves a worker directly). Since
P159 also `department`, `other_team` (true for another team's worker of a department the person marks for: they may
mark them, and the entry is flagged for the project manager) and `team_request_pending` (a team request for the worker
waits for approval). Since 2 December 2026 (S3 on #225) also `may_ask_reregistration`: true where
`face_reregistration_request` takes this worker from this person by who they are (the same rule on the server:
never a project manager anywhere; the worker's own team, or another team of the worker's department at the site,
flagged; never another department). Show the button only where it is true. The request can still be refused for the
worker's standing (`reregistration_not_open`), a face that is not registered (`not_registered`) or the reason.

### `save_capture` (POST)

Records or corrects one worker's attendance as a draft. Takes `payload`:

| Field | Needed | Meaning |
|---|---|---|
| `site`, `shift`, `employee` | yes | The worker must be on the person's team for that shift |
| `request_id` | yes | Names the entry; unique per entry |
| `capture_id` | yes | Names this attempt; the same one, with the same payload, on a retry |
| `attendance_status` | no | `Present` (default) or `Absent` |
| `photo` | when Present, unless the site's `team_photo_required` is off | Not needed again when the entry already has one; refused without one with the code `photo_needed` (P134) |
| `latitude`, `longitude`, `accuracy_m`, `gps_captured_at` | for a new entry, and whenever a photo is sent | The place and its time |
| `work_mode`, `asset` | when the worker needs a machine | `Operating` with an `asset` of the site, or `Standby`; otherwise `Not applicable` (default) and no asset |
| `remarks` | when Absent | At most 2,000 characters |
| `name`, `revision` | when correcting | The entry and the revision the client last saw |
| `attempt_id` | for `matched` | P155: the `attempt_id` of the `face_identify` whose server answer recognised this worker (see "A capture session") |
| `session_attempts` | for `by_hand` or `picked` | P155: the attempt IDs of the capture session's failed face checks (see "A capture session") |
| `chosen_by` | no; **yes for a present worker** | How the worker was chosen: `matched` (the server's face match), `picked` (from the workers `face_identify` offered) or `by_hand`. Kept read-only on the entry as `face_chosen_by`; older apps send nothing (refused with `face_needed` where `face_on`) |
| `score` | no | The face score (a number from -1 to 1) of the chosen worker, or null; only with `chosen_by`. Kept as `face_score` |
| `offline`, `device_captured_at`, `clock_offset_s` | offline only | See "A time" |
| `mock_location` | no | `true` when the phone marks the location as made up: the mark is refused with the code `mock_location`, nothing is kept, and the site's approvers and the admin (System Manager) get a note naming the person whose phone it was and the worker (P136) |

Answers `name`, `state` (`Draft`), `revision`.

- A retry with the same `capture_id` and the same payload answers the same; with a changed payload it is refused.
- When the entry is already submitted, the same `request_id` answers `name` and `state`; another one is refused.
- A correction from an older `revision` is refused ("This record changed. Refresh before editing.").
- One entry per worker, date and shift; an entry made by another supervisor is refused.
- A rejected entry is final: a new capture over it is refused (code `rejected_final`).
- While a second face registration of the worker waits for confirmation, the entry is marked
  `face_registration_unconfirmed` and always goes to the project manager.
- **At every site (P155; `face_on` is always true)**, a present worker is
  marked by face. Refused: a worker with no
  registered face (`face_not_registered`; hand marking is only for registered workers), no `chosen_by`
  (`face_needed`), `by_hand` or `picked` without the failed face checks of its **capture session** (send
  `session_attempts`, see "A capture session" below; `mark_by_hand_not_open` otherwise, the answer carrying
  `session_failed_checks` and `failed_checks_needed`), and `by_hand` without a photograph (`photo_needed`).
  Correcting the same worker's mark of the same shift is not refused again (no session needed). Each mark by hand or
  by a picked name is counted (towards re-registration and the supervisor review; the session's checks then name the
  worker and cannot open another mark), its photo is compared afterwards with the worker's registered face
  (`hand_photo_check`, `hand_photo_mismatch` on the entry; the project manager is told when it does not match), and
  the entry always waits for the project manager's approval. An absent worker is marked as before. The hourly limit
  of face checks (`limit_reached`) never opens marking by hand: it only means wait.

**A capture session (P155).** "Failed face checks in a row" are counted per capture session, not per worker:
before the pick or the hand mark the app does not know who is in front of it. A session is one supervisor (or
engineer) capturing one person at one site; it ends when they move to the next person or a face is recognised. A
mark by hand or by a picked name sends `session_attempts`: the attempt IDs of that session's failed face checks, as
a list (at most 50; each ID 16 to 80 of `A-Z a-z 0-9 _ -`, made by the app, one per check). The server counts the IDs
that are recorded failed face checks, each once, by the same person at the same site, of no worker yet or of this
worker, not used by another mark, at or before the mark and within `attempt_window_minutes` before it; at least
`failed_checks_mark_by_hand` must count. How each check is recorded:

- **Online:** every `face_identify` of the session carries its own `attempt_id`; one that recognises nobody the
  person records is kept as a failed face check of the session (no worker yet). The pick (`face_identify` with
  `employee`) and the mark (`save_capture`) send the IDs of those checks as `session_attempts`.
- **Offline:** the phone sends each failed check as an attempt of `face_sync` (`attempt_id`, `employee`: the worker
  then picked or marked, `device_at`, `clock_offset_s`, and `site`: where it was made), in the same sync as the
  capture or an earlier one, and the capture sends their IDs as `session_attempts`.

**A mark by face is the server's word, not the app's (P155).** An online `save_capture` with
`chosen_by: "matched"` sends `attempt_id`: the `attempt_id` of the `face_identify` call (without `employee`) whose
answer was `decision: "match"` for this worker. The server kept that match when it answered (a match is above the
match line and the margin, with the live-face rules of every face check). It counts when it is the server's match of
exactly this worker, by the same person, at the same site, at or before the mark and within
`attempt_window_minutes` before it, and not used by another mark; the mark then uses it. The same mark sent again
(or corrected later, with or without the ID) passes. Otherwise the mark is refused with `match_not_confirmed` ("The
server has not recognised this worker in this capture. Take the face check again."). A recognition also ends the
person's capture session. Synced captures are re-checked by the server in `face_sync`, and the face queue's matches
are the server's own; a worker the project manager chooses in the face queue is recorded as picked or by hand.

### `submit` (POST)

Takes `name`, and optionally `request_id`. Only the person who captured the entry; not for self check-ins.

Answers `name`, `state`: `Pending Verification` (only where the site's `engineer_verification` is on and the
supervisor has an engineer), `Verified` (the engineer captured it), `Submitted`, or `Approved` (a site that needs no
approval, online). With `engineer_verification` off (the default since 30 November 2026), a sent entry goes
straight to the project manager. A repeat answers the current state. A rejected entry is refused with
`rejected_final` ("Attendance for this worker and shift was rejected. A rejection is final."), as `save_capture`
refuses it. An entry marked by hand is never approved
without the project manager, at every site; one marked by a picked name neither (P155).

### `my_records` (any)

Takes nothing. Answers the entries the person captured at their sites, last changed first, at most 100: `name`,
`employee`, `employee_name`, `site`, `shift`, `attendance_date`, `state`, `review_remarks`.

## Looking at one entry

### `entry` (any)

Takes `name`. Who: the person who captured it, the engineer of its supervisor and the site's approvers (both once it
is no longer a draft), the person themselves for a self check-in, and the admin; the reviewers of attendance
exceptions (HR and the admin) for an entry whose rejection opened one (P156); and HR and the admin for a project
manager's check-in that needs their confirmation.

Answers `name`, `employee`, `employee_name`, `site`, `project`, `attendance_date`, `shift`, `attendance_status`,
`state`, `half_day` (as in `my_attendance`), `work_mode`, `asset`, `machine_required`, `remarks`, `review_remarks`, `photo` (a private file address;
use `entry_photo`), `latitude`, `longitude`, `accuracy_m`, `captured_at`, `captured_by`, `responsible_supervisor`,
`check_in_time`, `auto_checkout_at`, `check_out_time`, `checkout_method`, `verified_by`, `verified_at`,
`verification_method`, `revision`, `request_id`, `attendance`, `face_chosen_by`, `face_score`,
`face_registration_unconfirmed`, `hand_photo_check` (P155: for a mark by hand or by a picked name, the server's
comparison of the photo with the registered face: `Matches`, `Does not match`, `No clear face`, `Not checked`, or
empty), `hand_photo_mismatch`, `verification_flagged` and `verification_remarks` (the engineer's flag), and what the
person may do now: `can_review`, `can_verify`, `can_reject` (the same as `can_review`) and `can_return`, always
`false` since 1 December 2026 (there is no Return; the field stays so an older app that reads it offers none).
Since 1 December 2026 also `outside_fence`, `hr_confirmation_required`, `hr_confirmed_by` and `hr_confirmed_at`
(see `self_check_in` and `hr_confirm`), `checkout_outside_fence` (see `self_check_out`) and `captured_by_removed`
(G4: marked offline by someone who no longer marks at this site, decided by the project manager in the face queue;
`captured_by` says who), and since P159 `other_team_mark` (a supervisor or engineer marked a worker of another team
of their department: a normal face mark, flagged for the project manager; `responsible_supervisor` is the worker's
own supervisor, `captured_by` who marked). Since 2 December 2026 (3.5 on #225) also `captured_by_name`: the full
name of `captured_by` (the User's full name, else their Employee name), or null; never a user ID or a mail address,
so the app can name a supervisor who has since left the site. Since 10 December 2026 (NM-1) also
`captured_by_role_word`: what that person is, for "Name (Role)": `Admin` (System Manager), `HR Head` (HR Manager),
or at the entry's site `HR Exec`, `Project Manager`, `Engineer` or `Supervisor` from the site's member list (the
first that applies, in the order of bootstrap's `role_word`), or null; always null for a disabled account. Every row that carries a `<field>_name` beside a person's user ID carries `<field>_role_word` too.

### `entry_photo` (GET)

Takes `name`. Same people as `entry` (so also HR and the admin for a rejected entry with an exception). Answers the photograph itself (`image/jpeg`), not JSON; 404 when the entry has
none.

## Verification (the engineer)

### `verifications` (any)

Takes `site`. Who: a verifier at the site. Answers the entries waiting for this engineer, oldest first, at most 200:
`name`, `employee_name`, `attendance_date`, `shift`, `attendance_status`, `captured_by`, `captured_by_name` (3.5), `revision`. An empty list
when no supervisor is assigned to them.

### `verify` (POST)

Takes `name`, `decision` (`Verify` or `Flag`), `remarks` (optional for `Verify`, needed for `Flag`; at most 2,000
characters), and optionally `revision` and `request_id`.

Who: the engineer assigned to the entry's supervisor; never the person who captured it, never the person whose
attendance it is, never a self check-in.

There is no send-back in the engineer's check (owner, 1 December 2026): either way the entry becomes `Verified` and
goes on to the project manager; a flagged one is marked (`verification_flagged`, with the remark as
`verification_remarks`) and the approvers are told "Attendance flagged by the engineer: please review".

Answers `name`, `state` (`Verified`), `revision` (the new one) and `flagged`. A repeat by the same person answers
the same (`name`, `state`, `flagged`). Refusals (`code` at the top of the answer): 403 `not_allowed` (not the
assigned engineer); 417 `changed` (the entry changed since the `revision` sent), `not_pending` (it no longer waits
for the engineer), `return_off` (`Return`, which older apps may still send), `decision_unknown`, `reason_needed` (a
flag without a remark), `remarks_too_long`.

## Approval (the site's approvers)

### `approvals` (any)

Takes `site`, and optionally `shift` (then only that shift's current attendance date). Who: an approver at the site;
deciding (`can_review`) is the project manager's alone, as a member of the site's list (P159: not the admin, not HR).

Answers the entries ready for approval, oldest first, at most 200: `name`, `site`, `employee`, `employee_name`,
`attendance_date`, `shift`, `attendance_status`, `state`, `work_mode`, `asset`, `captured_by`, `submitted_at`,
`entry_type` (`Self` for a self check-in), `captured_offline`, `check_in_time`, `accuracy_m`,
`verification_required`, `verified_by`, `verification_method`, `revision`, `face_chosen_by`, `face_score`,
`face_registration_unconfirmed`, `verification_flagged`, since P159 `other_team_mark`, `responsible_supervisor` and
`captured_by_removed` (since 10 December 2026, NM-1, also `verified_by_name`, `verified_by_role_word`,
`responsible_supervisor_name`, `responsible_supervisor_role_word`) (to flag them as a hand mark is), and `can_review` (false for the
person's own submission, own attendance, or an entry they verified). A project manager's check-in that needs HR's
confirmation is not listed here (see `hr_confirm`). Each row also carries `captured_by_name` (3.5; as `entry`).
Since P313 (owner, 20 December 2026) each row also carries `checkout_outside_fence` (see `self_check_out`), with
`location_missing`, `outside_fence` and `outside_zones` the last of the warning fields the entry page reads, so the
app knows every warning of a row and can offer "Approve all" for the rows without one.
Since P315 each row also carries `has_photo`: true when the entry has a photo. The photo and its file path are never
in this answer; `entry_photo` gives the photo.

### `review` and `review_many` (POST)

`review` takes `name`, `decision` (`Approve` or `Reject`), `remarks` (optional, also for `Reject`; at most 2,000
characters), and optionally `revision`, `request_id` and `cause` (P316, below). It answers `name`, `state` (`Approved` or `Rejected`),
`attendance` (the HR Attendance made by the approval; `null` for a rejection), `revision` (the new one), and for
`Reject` also `exception` (the name of the attendance exception the rejection opened) and `exception_state` (its state
now, also on a repeat, which keeps the first answer: #460 review).

- **`Reject` is final** (owner, 30 November 2026): no HR attendance is made, the entry cannot be captured or
  corrected again, and the person who recorded it is told that the day is not counted. **It needs no reason**
  (owner, 1 December 2026; before, an empty remark was refused with `reason_needed`). **It opens one attendance
  exception** for HR and the admin (P156, below), in the same transaction. A repeat of `Reject` answers the same,
  with the same `exception` (`null` for an entry rejected before 1 December 2026), and opens no second one.
- **`cause`** (P316; owner, 20 December 2026), optional and only with `Reject`: one of the exception's `causes`.
  With `Supervisor` the HR Heads and the site's HR Execs get one silent notice (P325, no change to this call's
  answer; see custom_hr/README.md). The rejection's exception is opened already answered by the one who rejected
  (`cause`, `reviewed_by`, `reviewed_at`): `Closed` at once for a cause that needs no follow-up (`Supervisor`; no
  reviewer is told), else `Under review` until
  someone writes the action taken (`Process`, `Technical`, `Other`). An exception the entry already has is left as it
  is. With `Approve` it is refused (`cause_not_for_approve`); an unknown one too (`cause_unknown`); nothing is
  decided. `review_many` takes the same `cause` for every rejection, refused for the whole batch before any entry.
  The cause is part of what was sent for `request_id` only when given.
- **`Return`** is refused at every site (owner, 1 December 2026), with the code `return_off` (417), the code
  older apps already know from a site that did not allow it. The Field Site setting `return_for_correction` is gone;
  `save_site` ignores it when sent.
- **Every refusal carries a code** at the top of the answer (P158): `changed`, `not_approver`, `own_record` (403 for
  an entry the person verified, 417 otherwise), `not_ready`, `attendance_exists`, `remarks_too_long`, `return_off`,
  `decision_unknown`, `not_found`, `employee_inactive`.

`review_many` takes `names` (a list of 1 to 200), and optionally `decision`, `remarks`, `site`, `cause` and
`request_id`. An entry in `names` is its name, or `{"name": …, "revision": …, "decision": …}` (P315): its own
`decision` (`Approve` or `Reject`) wins over the call's `decision`, which goes for every entry without one; an entry
with neither is refused on its own (`refused`, rule `decision_unknown`). `remarks` go with every entry. With `site`
(P315) the list is of that site only: an entry of another site that the caller may approve refuses the whole call
before anything changes (417, `mixed_sites` at the top); any other entry is refused on its own. `cause` (P316) goes
only with the call's `decision` `Reject`. Each entry is reviewed on its own; one refusal does not stop the rest. It
answers a list, one per entry:

- decided: `name`, `state`, `attendance`, `revision`, `ok: true`, `code: "done"`, and for a rejection
  `exception`;
- not decided: `name`, `ok: false`, `error` (the sentence) and `code`:
  - `changed`: the entry is no longer what the person saw. Then also `state` and `revision` as they are now, and
    `decided_by` (a user), `decided_by_name` (P315: the person's name, never a login) and `decided_at` when someone
    has reviewed it;
  - `not_allowed`: this person may not review it. Nothing about the entry is told;
  - `refused`: a rule refused it (not ready for approval, HR attendance already exists, remarks over 2,000
    characters, `Return`);
  - and always `rule` (P158): the rule's own code, as `review` answers it at the top (`changed`, `not_approver`,
    `own_record`, `not_ready`, `attendance_exists`, `return_off`, …; P315: `mixed_sites` for an entry moved to
    another site after the list was checked). `code` keeps the three values above, so an
    older app reads it as before.

  - skipped: `ok: false`, `skipped: true`, `code` and `rule` `review_one_by_one`, for `Approve` only: an entry
    with any warning the app shows (P332; before, only outside every zone, P215, or `checkout_outside_fence`,
    P313), read on the server under the entry's lock. Also `warnings`: the warning fields found, by name
    (`verification_flagged`, `location_missing`, `face_chosen_by` when `by_hand` or `picked`, `hand_photo_check`
    when "Does not match" or "No clear face" (P315), `captured_by_removed`, `other_team_mark`, `outside_fence`, `checkout_outside_fence`,
    `outside_zones`). Nothing of it changes; it is approved with `review` on its own. The server knows which call
    came, not what the person looked at.

  `selection_size` (417, at the top): not 1 to 200 entries.

With `request_id` the answer is `{"results": [the list], "request_id": …}`, since a list has no place for the ID.

Who: an approver of the entry's site; never the person who captured it, the person whose attendance it is, or the
person who verified it. A check-in that needs HR's confirmation is refused here (403, `not_allowed`; use
`hr_confirm`). A repeat of `Approve` on an approved entry answers the same. An approval is refused when HR
attendance for that worker, date and shift already exists; nothing is overwritten.

### `hr_confirmations` (GET) and `hr_confirm` (POST)

Owner, 1 December 2026: a project manager's own check-in away from the site or without a location
(`hr_confirmation_required`, see `self_check_in`) is decided by **whom the approval screen names** (P159; Field
Approval Settings, `away_check_in_approver`: by default **the HR Head**, the role HR Manager; it may be set to the
site's project manager or either), never by the person themselves. The admin decides it no more.

`hr_confirmations` takes nothing and answers those waiting (`Submitted`), and since 1 December 2026 the approved days
whose check-out away from the site HR has not decided yet (`checkout_only: true`), oldest first, at most 200: `name`,
`employee`, `employee_name`, `site`, `shift`, `attendance_date`, `check_in_time`, `captured_offline`, `latitude`,
`longitude`, `accuracy_m`, `location_missing`, `outside_fence`, `remarks`, `revision`, `captured_by`, `state`,
`check_out_time`, `checkout_method`, `checkout_outside_fence`, `checkout_only`, `can_confirm` (false for the
person's own) and `captured_by_name` (3.5). Anyone else: 403, `not_allowed`.

**One item per day in the Inbox (4.5 on #225; 2 December 2026).** Each day listed here also waits in the notification
service's `waiting` for the people the approval screen names, **once**, with `reason` `hr_confirm` and `about`
`attendance` (until 2 December 2026 it waited there as an `approval`, which `approvals` never lists, and an approved
day's check-out did not wait there at all). The app shows these days once: it lists the `waiting` items, and for an
item with `reason` `hr_confirm` it shows the matching row of `hr_confirmations` (the same `name` as the item's
`docname`) and decides it with `hr_confirm`. It does not add the rows of `hr_confirmations` to its Inbox a second
time. The item closes when HR decides (the check-in, or the approved day's check-out).

`hr_confirm` takes `name`, `decision` (`Approve` to confirm, or `Reject`), `remarks` (optional, at most 2,000
characters), and optionally `revision` and `request_id` (a repeat answers the first answer). It answers as `review`:
`name`, `state` (`Approved` or `Rejected`), `attendance`, `revision`, and for `Reject` the `exception` it opened (P156:
every rejection opens one). `hr_confirmed_by` and `hr_confirmed_at` are kept on the entry, and the project manager is
told. Refused: `not_allowed` (not named by the approval screen, or their own check-in), `not_for_hr` (the entry needs no HR
confirmation), `already_decided`, `changed` (an older `revision`), and as `review` when HR attendance already exists.

For a day already approved (`checkout_only`, Q5), `hr_confirm` decides the check-out only: `Approve` confirms it;
`Reject` keeps the day approved and its HR attendance unchanged, and opens an attendance exception (`exception`)
where HR puts the day right. The answer also carries `checkout_confirmed` (true or false); `state` stays
`Approved`.

## Team requests and the approval screen (P159)

Owner, 1 December 2026: nobody moves workers from one team to another. A worker's first team (`Setup`) and every
change of team (`Change`) is a **request** by the project's **HR Exec**, the **HR Head** or the admin, decided by
whom the approval screen names; never by the person who asked. Until then nothing changes. Teams never cross
departments: the new supervisor must mark for the worker's department at the site.

### `age_list.people` (GET, `erpnext_drive_integrations.custom_hr.age_list.people`; P421)

The people on record (every status but Left) who are under 18 or have no date of birth, made once a day. Answers `day`, `count` and, for the HR Head, `people[]`
(`employee`, `employee_name`, `reason`: `under_18` or `birth_date_missing`); never a date of birth. An administrator gets `day` and `count` while there is no HR Head, and is refused
(403) otherwise, as is everybody else. The phone app does not call it.

### `team_request` (POST)

Takes `payload`: `site`, `supervisor` (the new team's lead: a supervisor or, since the owner's decision of
1 December 2026, an engineer of the site), `employees` (1 to 100) or `employee`, optional `remarks` (at most 2,000
characters), `department` (a team change only: the worker's new department, one the new lead marks for; written on
the employee record when the change is approved) and `request_id` (a repeat gets the first answer). The machine
setting is the admin's: anyone else's request keeps the worker's own. Answers `requests[]`, one per
worker (see `team_requests`). Refused: `not_allowed` (not the site's HR Exec, the HR Head or the admin; a project
manager never), `request_pending` (one waits for this worker already; the same request again answers it),
`other_department` (the supervisor does not mark for the worker's department here), `no_department` (the worker's
employee record names none), `same_team`, `supervisor_needed`, `other_site` (the worker is in a team at another
project), `company_mismatch`, `site_disabled`, `selection_size`, `employee_inactive`.

`move` (scope `Ongoing`) and `enroll` now make the same requests and move or assign nobody: `move` answers `moved: []`,
`requested[]` (the requests' names), `requests[]`, `pending: true`; `enroll` answers the requests. `move` with
`This shift` is refused (`shift_moves_off`), and by a supervisor (`not_allowed`). **Not additive** for an app that
expects the move to happen at once.

### `team_requests` (GET)

Takes `site` and `state` (`Pending` by default, `Approved`, `Rejected` or `Closed`: closed without a decision because
the employee left), both optional. Answers at most 200, oldest
first, those the person may see (the admin and the HR Head all; a project manager or HR Exec their sites'; everyone
their own): `name`, `site`, `employee`, `employee_name`, `department`, `kind` (`Setup` or `Change`),
`new_department`, `current_supervisor`, `new_supervisor`, `machine_required`, `state`, `remarks`, `requested_by`, `requested_at`,
`decided_by`, `decided_at`, `decision_remarks`, `revision`, `version` (the same number: send it back with the
decision) and `can_decide`. Since 10 December 2026 (NM-1) also `<field>_name` and `<field>_role_word` for
`current_supervisor`, `new_supervisor`, `requested_by` and `decided_by` (as `entry`'s `captured_by_role_word`).

### `team_request_decide` (POST)

Takes `name`, `decision` (`Approve` or `Reject`), `version` (required: `version_needed` without it), optional
`remarks` and `request_id` (a repeat answers the first answer only for the same decision of the same request;
otherwise `request_id_used`). Approved, the team
is set or changed at once (the worker's shift allocations from today follow; Field Assignment Event keeps the
history) and the new supervisor is told; the person who asked is told either way. Answers the request as in
`team_requests`. Refused: `not_allowed` (the approval screen does not name the person: `team_setup_approver` or
`team_change_approver`, by default the site's project manager or the HR Head), `own_request`, `already_decided`,
`decision_unknown`, `changed` (an older `version`, or the worker's team changed since the request), `not_found`, and
the department rule again.

### `approval_settings` (GET)

Any signed-in person. Answers `items[]` (`key`, `label`, `approver`: `Project manager`, `HR Head` or `Either`,
`default`) for the five items on the screen (`team_setup`, `team_change`, `away_check_in`, `supervisor_review` and,
since 2 December 2026, `no_location_review`) and
`fixed[]` (`key`, `label`, `approver`) for what the code fixes: `attendance` and `face_registration`, the project
manager's. The admin sets the screen in the Desk (Field Approval Settings).

## Other approvals in the app (P118)

Payments, purchases, leave, petty cash, the store and any other business document under a workflow. These calls
are in the notification service: `/api/method/erpnext_drive_integrations.notifications.api.<name>`. ERPNext's own
workflow decides who may act (by role and the workflow's conditions); the Desk keeps its own workflow buttons. Only
the business apps' document types are decided here (ERPNext, Frappe HR, India Compliance, India Payroll and the
payment apps): Frappe's own, Insights' and our own modules' documents (attendance, its exceptions, face
registrations, team assignments, tasks) are refused with `own_screen` and never listed, even when an admin attaches
a workflow to one of them.

**Nobody decides their own document** (owner, 1 December 2026), whatever the workflow's "allow self approval" says:
not who made it or an earlier version it was amended from, not the employee it is for (a leave application, an
expense claim, an Employee record), not the employee a payment goes to (party type Employee). Such a person gets no
actions, is refused with `own_document`, and the document does not wait for them (it is not in their `waiting` or
`approvals`). **The same rule holds on every save:** moving a document's workflow state by the Desk's buttons,
ERPNext's bulk approval or a direct save of the state field is refused the same way (`own_document`, 403). The
document's own person may only send it (a transition ticked **Sends for approval**), withdraw it (ticked **Withdraws
the request**), cancel it (into a state of document status 2) or take it back into the workflow's first state; see
the [workflow approvals SOP](../../docs/sop/workflow-approvals.md). **A document under an active workflow is
submitted or cancelled through it:** where a person's own request names the document (Frappe's client, form and bulk
calls, `run_doc_method`, and the REST routes `/api/resource`, `/api/v1/resource` and `/api/v2/document`), on a document type with an active workflow, a submission (also a new document inserted already submitted) is refused when the workflow has a submitted state, and a cancellation only when the workflow has a transition into a cancelled state (as Frappe's own `can_cancel_document`; without one, a plain Cancel is how the document is cancelled)
(`not_through_workflow`, 403, for everyone). The documents the system submits inside a request are not affected. Frappe HR's own "prevent self approval" settings for leave and expense
claims are switched on at every migrate, and unticking them is refused.

### `waiting` (GET): the Desk link

P297 (MD, 18 December 2026): with the send-only token (the locked phone's background check) `waiting` answers only
`{count, items: [{mark}]}`: how many wait and each one's mark, no other field. The open app gets the full answer.

Each of `items` now also carries `path`: where the thing opens in the Desk (`/desk/<document-type>/<ID>`, the ID
URL-encoded), for a thing the app has no screen of its own for (point 4.1). An attendance entry waits with `reason`
`approval`, `verify` or `returned` by its state, and since 2 December 2026 `hr_confirm` while it waits for HR's
confirmation (see `hr_confirmations`, 4.5).

Since 12 December 2026 (P230) each item also carries `state`: the state the thing waited in when it was asked for
(empty when none was recorded). A `signup` item with reason `verify` and state `Approved` is a new phone accepted at
once (Undo in the app), not an identity check. Additive; older apps ignore it.

### `approvals` (GET) and `approval` (GET)

`approvals` takes `after` (optional: the `next` of the page before) and answers `items` (oldest first, at most 100),
`more` (true when there are others) and `next` (the `after` of the next page, `null` on the last; a marker that is not
one of ours is refused with `after_invalid`).
They come from the same waiting records as the numbers of `waiting`; a document the person may no longer read is
left out, and an item that cannot be shown (a workflow condition that fails) is logged and left out without breaking
the list. `approval` takes `doctype` and `name` and answers one item. Each item:

| Field | Meaning |
|:--|:--|
| `doctype`, `name`, `path` | the document and its Desk link |
| `about` | `payment`, `purchase`, `leave`, `petty_cash`, `store` or `null` (as the phone alert's code) |
| `title` | the document's title as its form shows it, or its ID (also when the person may not read the title field) |
| `state` | the workflow's state now |
| `version` | the document's `modified`, to send back with the decision |
| `sent_by` | `{user, name}`: who made the document |
| `since` | since when it waits for this person (`null` when it does not wait for them) |
| `amount`, `currency` | the amount as decimal text (`"12500.50"`, the field's own decimals) and its currency, **read from the document as it is now**: since 13 December 2026 (P238) for every money document type (Payment Entry `paid_amount`; Payment Request, Purchase Order, Purchase Invoice, Purchase Receipt, Supplier Quotation, Sales Order, Sales Invoice, Delivery Note and Quotation `grand_total`; Journal Entry `total_debit`; Stock Entry `total_amount`, and `total_incoming_value` for Manufacture and Repack, whose `total_amount` ERPNext leaves empty, also when an admin's line names `total_amount` again; Expense Claim `grand_total`, what is to be paid: granted and taxes, less the advances (until 29 December 2026 `total_claimed_amount`, which a rejected claim still gives, because Frappe HR then grants 0; `total_advance_amount` where an advance covers all of it), whatever a line of the admin's says; Employee Advance `advance_amount`; Material Request its lines' `amount` (Material Request Item) summed exactly and shown to the field's decimals, in the currency the field's options give on every line (no lines: the company's; a line whose currency cannot be read or is empty, or lines in two currencies: `null`), `null` when the person may not read the lines' amount; plus the admin's lines in Notification Service Settings, `approval_amounts`); any other workflow document type (14 December 2026) is judged from its own fields: failing closed (Opus review, 14 December 2026): a type listed as carrying no money is not money (`money: false`; default `rules.NOT_MONEY`: Task, whose only Currency fields are computed costing and billing totals, and Leave Application, Shift Request, Attendance Request and Appraisal, which have none; an admin adds one with the line `Document Type: -` in `approval_amounts`; such a line for a built-in money type or a paying type is refused, and on save also for any type with a Currency field in its header or lines (the `NOT_MONEY` defaults apart); a stored one is judged from the fields at every read, so it never turns a type with amounts into one without money); otherwise it is money when it has any Currency field in its header or its lines, read-only or not, or is a paying type (Payment Entry, Payment Order, Payroll Entry, Salary Slip); with no Currency field anywhere it is not money. The amount of such a money type is shown only when exactly one header Currency field is named `grand_total`, `base_grand_total`, `total`, `paid_amount` or `amount`, in the currency its field's `options` names (a currency field, or a link path such as `Company:company:default_currency` for `base_grand_total` or `Account:paid_from:account_currency`; nothing resolvable gives no currency, never the company's by guess, and the app does not decide); otherwise `amount` is `null`, the app does not decide, and the admin names the field in `approval_amounts`; the company's currency when the type has no currency field or it is empty; `amount` `null` for other types and when the person may not read that field (field-level permissions); `currency` `null` (with the amount) when the person may not read the currency field, never the company's in its place, so the app does not decide |
| `money` | (P238) sent on every row: true for a money document type, false for one without money (so the app may decide it without an amount): an `amount` of `null` with `money` true means it is missing (a field the person may not read, one the type lacks, or no single field to read), and the app does not decide on it |
| `facts` | (P118, 29 December 2026) only for a type where two amounts must be read, today the Expense Claim: `[{field, label, type, value, currency}]`, **Claimed** and **Granted**; when they are not 0 also **Taxes** and **From advance**, and with either of them **To be paid**; shaped as in `approval_document`. Show all of them before the buttons; the decision is for `amount`. Left out for every other type |
| `actions` | the workflow's actions this person may take now, in the workflow's order (`[]` on their own document); an action towards the approval is left out when `approval_decide` would refuse it with `amount_missing` |
| `own` | true when it is the person's own document |
| `others` | `{user, name}` of the others it waits for; only for a person who may decide it themselves |
| `mark` | (`approvals` only) the mark its phone alert carried |

Refused (`approval`): `not_allowed` (403: the person may not read it, or it does not exist; the two answer the
same), `no_workflow`, `own_screen`.

### `approval_decide` (POST)

Takes `doctype`, `name`, `action` (one of the item's `actions`), `version` (as the person saw it; required),
`state` (as the person saw it; optional, lets the answer say `decided` rather than `changed`) and `request_id`
(required). With the same `request_id` it is carried out once, and a repeat answers the first answer with
`repeated: true`; the same `request_id` for another document or another action is refused. Answers `code: done`,
`doctype`, `name`, `action`, `state` (the new state) and `version` (the new one). For a document type that ERPNext
submits in the background (`queue_in_background`), a decision that submits it answers `code: queued`, `state` (still
the old one) and `next_state`: the state moves when the job has run, and the app refreshes later. The same for a decision that cancels
a document in the background. The document is
locked while it is decided, so a second approver waits for the first.

| Code | When |
|:--|:--|
| `decided` (`TimestampMismatchError`) | the state is no longer the `state` sent: someone else decided first. The answer also carries `now`: `state`, `version`, `decided_by` (`{user, name}`: who moved the state last, from the workflow's own comment) and `decided_at` |
| `busy` (409, `DuplicateEntryError`) | another approver is deciding it at this moment (the database refused the wait); refresh, then the answer is `decided` or the decision can be made |
| `changed` (`TimestampMismatchError`) | the document changed since it was opened (`version` differs), in the same state; also carries `now` |
| `own_document` (403) | the person's own document |
| `amount_missing` (403) | (P238, 14 December 2026) a move towards approval of a money document (`money` true) whose `amount` or `currency`, or an entry of `facts` that would be sent, this person cannot read (sentence "You cannot see every amount here, so you cannot approve this. The administrators were told."; since 29 December 2026 the action is not in `actions` either), or whose amount reads exactly 0 while a line value column (`rules.VALUE_COLUMNS`: `amount`, `base_amount`, `net_amount`, `base_net_amount`, `basic_amount`; never rates, price list rates or discounts, so a real 0 stays decidable) is non-zero or cannot be read by the person (fails closed) (16 December 2026; `amount` is then `null` in `approval` and `approval_document`, and the sentence is "The amount reads 0 while its lines carry value or cannot be read by you, so it cannot be approved here."): judged from the person's own transitions for that action (Frappe may have several, by role or condition; any forward one counts): a move into a submitted state, whatever its marks, or into a state from which one can still be reached without going back to the first state; not a send, withdraw, send-back, cancel or reject. Refused by our approval calls for every client, older apps included; Frappe's own `apply_workflow` (the Desk's workflow buttons, left open by the owner) is outside this guard. A reject or send-back still works, unless the workflow's reject state is a submitted one |
| `raised_by_you` (403) | a Leave Application the person made for someone else (HR asking on their behalf): someone else decides it (owner's answer Q11 on #383) |
| `not_through_workflow` (403) | (from Frappe's own calls and the REST routes) a submit or cancel beside the workflow |
| `not_allowed` (403) | an action the workflow does not give this person now, or a document they may not read |
| `refused` | ERPNext refused the action; the sentence is ERPNext's own (a budget check, a missing field) |
| `version_needed`, `request_id_needed` | the call came without them |
| `request_id_mismatch` | this `request_id` was used for another document or another action |
| `action_missing`, `no_workflow`, `own_screen`, `not_found` (no `doctype` or `name` given) | as the words say |

Refusals carry only their own sentence: messages Frappe collected on the way are cleared, and ERPNext's sentence in
`refused` is plain text.

### `approval_document` (GET; P238, 13 December 2026)

The whole document behind one approval, for the app's "Show the whole document" page. Takes `doctype` and `name`;
the same documents as `approval` (refused the same: `not_allowed`, `no_workflow`, `own_screen`, `not_found`), read
as the signed-in person with Frappe's own field-level read permissions applied to the header and the lines (a field
they may not read is left out). Answers:

| Field | Meaning |
|:--|:--|
| `doctype`, `name`, `title`, `state`, `docstatus` (0, 1, 2), `version` | as in `approval`; `version` is the `modified` to send back |
| `amount`, `currency`, `money` | as in `approval` |
| `amended_from` | the cancelled document this one amends, or `null` |
| `fields` | the header: `[{field, label, type, value}]` in the form's order, only fields the printed form shows (not hidden, not "print hide", no layout or password fields) and only those with a value. A Currency field also has `currency` (see below); a text cut short has `truncated: true` |
| `tables` | each table (items, taxes, ...): `{field, label, type, columns: [{field, label, type}], rows: [{<field>: value}], currencies: [{<field>: currency}], truncated: [{row, field}], more}`; a row leaves out its empty fields; `currencies` runs beside `rows` (same index) and names the currency of each Currency value in that row; `truncated` lists the cells cut short (`row` is the index in `rows`); at most 500 rows, and fewer when the answer would pass its size (below); `more` true when lines were left out |
| `attachments` | `[{name, file_name, file_url, size, private}]`, oldest first; the app downloads `file_url` with its own sign-in (Frappe checks the person may read the file) |

An Expense Claim's amounts are named **Claimed** and **Granted**, in the header and on its lines (`expenses`); in the header also **Taxes** and **From advance** (left out
at 0) and **To be paid**.

Values: Currency, Float and Percent as **exact decimal text** with the field's own decimals (`"62.50"`, `"1.500"`,
`"-3.00"`); Check as `true`/`false`; Int as a whole number; everything else (links, dates, text) as text.

**Each Currency value carries its own currency** (since 14 December 2026), read as Frappe's form reads the field's
`options`: a field of the line or of the document (`currency`, `paid_to_account_currency`, a journal line's
`account_currency`), or `Company:company:default_currency` (the `base_*` fields); the company's currency when the
options or the named field are empty. It is `null` when the person may not read the currency field: never another
currency in its place, so the app does not decide on that amount. The answer's own `currency` belongs to `amount`
only.

**Size:** a text value is cut at 2000 characters (`truncated`), a table at 500 lines, and lines stop being added
before the answer passes 3.5 MB (`more`), so the answer stays under 4 MB. The app says when something was cut and
offers the Desk link for the rest.

### `approval_amend` (POST; P238, 13 December 2026)

Puts a mistaken decision right from the phone: the document was cancelled through its workflow (`approval_decide`
with the workflow's cancel action), and this call amends it into a new draft, as Frappe's **Amend** button does
(every field kept, the lines' links to their orders and receipts included; the name, `cancel_reason` and the
workflow state cleared; `amended_from` set; `amendment_date` today; the next `-1` name; the workflow's first state;
the Desk's client scripts do not run here).
Never a
delete. Takes `doctype`, `name` (the cancelled document), `version` (its `modified` as the person saw it; required),
`reason` (at least 5 characters; the first 500 kept) and `request_id` (required). Like a decision it is made only on
the key phone after the day's check-in and carries the phone key's signature (`X-Signed-Decision`, as
`approval_decide`; the device, check-in and signature refusals are those of `approval_decide`; from a computer or
tablet it is refused `phone_only` before the document is looked at, and no phone request is made). Who may amend:
the document type's own permissions (Frappe's **Amend** and **Create**), and the owner's rule (14 December 2026): the person who made the cancelled document; or a colleague in the maker's department (each from their active Employee record) who is also in every project the document names (any Link to Project, in its header or its lines; listed in the project's Users table; no project named: the department alone) and who may create that document type anyway; never anyone who approved it or an earlier version it was amended from (moved its workflow state, or is named in Frappe HR's `leave_approver` or `expense_approver`) or would approve it (holds a role of any of its workflow's transitions other than those marked "Sends for approval" or "Withdraws the request"). The amended draft belongs to the
person who amended it (its owner; `amended_from` kept), and neither they nor the first document's people may approve it (nobody decides their own
document). Only the document types in Notification Service Settings, `approval_amend_doctypes` (default: Purchase
Order, Purchase Invoice, Purchase Receipt, Material Request, Stock Entry, Expense Claim, Employee Advance, Leave
Application; Payment Entry, Payment Order, Payroll Entry, Salary Slip, Journal Entry and Payment Request are refused on save (payments are amended on the Desk only for now: owner, 16 December 2026); names are compared without regard to capitals). The reason is written in the Activity Log and as a comment on the new draft.

Answers `code: done`, `doctype`, `name` (the new draft), `amended_from`, `state` (the workflow's first state) and
`version` (the draft's). A repeat with the same `request_id` answers the first answer with `repeated: true`.

| Code | When |
|:--|:--|
| `not_cancelled` | the document is not cancelled: cancel it through its workflow first |
| `already_amended` | it was amended before (also when two amend it at the same moment; a taken name without an earlier amendment is `refused` with ERPNext's sentence); the answer's `amended` names that draft only when the person may read it |
| `amend_off` (403) | this document type is not amended from the phone (the admin's list) |
| `not_allowed` (403) | the person may not amend or create this document type, or may not read the document |
| `amend_approver` (403) | the person approved this document or would approve it (approvers never transact): its maker or a colleague of theirs amends it |
| `amend_not_maker_colleague` (403) | the person is neither its maker nor a colleague in the maker's department and in the document's project |
| `changed` (`TimestampMismatchError`) | the document changed since it was opened; also carries `now` |
| `busy` (409) | someone else is acting on it at this moment |
| `refused` | ERPNext refused the new draft; the sentence is ERPNext's own, as plain text |
| `reason_needed`, `version_needed`, `request_id_needed` | the call came without them |
| `request_id_mismatch` | this `request_id` was used for another document |
| `no_workflow`, `own_screen`, `not_found` | as in `approval`: only the business apps' documents under a workflow |

### Attendance review (point 4.3), confirmed

`review` and `review_many` already: check each entry's `revision` on the locked entry (`changed`); carry a
`request_id` out once; answer `review_many` per entry (`done`, `changed`, `not_allowed`, `refused`, with `rule`); and
refuse one's own entry or submission (`own_record`) and an entry the person verified.

## Attendance exceptions (the project manager and HR, P156, P159)

Four kinds (`kind`): a **Rejection** opens one **Field Attendance Exception** for the entry (see `review`); a
**Supervisor review** is opened by the server when a supervisor marked many workers by hand in a rolling seven days
(at most one per supervisor in seven days; no entry); since 2 December 2026 a **No-location review** is opened by the
server when a person's days with an own check-in or check-out without a location (a day once) reach `no_location_review_count` in a rolling seven days (at
most one per person in seven days; no entry; reviewed by whom the approval screen names,
`no_location_review_approver`, never by the person; when the screen's choice leaves nobody but the person, for
example the site's only project manager, the HR Head reviews it, and the same holds for a supervisor review). A **rejected face capture** (`face_queue_reject`; owner,
1 December 2026) opens a Rejection too: a capture is no entry, so it names the capture (`face_capture`) and, as
`employee`, the worker the server suggested (or none). Since P159 (owner, 1 December 2026) a **rejection's**
exception is reviewed by the **project manager of the site** (attendance is theirs alone; the one who rejected
included), and a **supervisor review** by whom the approval screen names (`supervisor_review_approver`, by default
the project manager or the HR Head). The admin and the HR Head see every exception, a project manager and an HR Exec
their sites' ones; anyone else is refused with 403 and the code `not_allowed`. Nobody reviews an exception they
marked, one about their own attendance, or their own supervisor review (403, `not_allowed`). HR (the site's HR Exec
or the HR Head), never a project manager, records the corrected day's attendance; the project manager links it. Since P24 (owner, 22 December 2026) an
**Approved day cancelled** is opened by `attendance_day_cancel`, already `Closed`: nobody reviews it, nobody is asked or
reminded, and it never changes. An app that does not know this kind cannot read a list with one in it.

**An exception** is: `name`, `kind` (`Rejection`, `Supervisor review`, `No-location review` or `Approved day cancelled`), `opened_at`, `site`, `project`;
for a rejection `entry` (the Field Attendance Entry) or `face_capture` (the Field Face Capture), `employee`, `employee_name`, `attendance_date`,
`captured_by` (a user: who marked it), `rejected_by` (a user), `rejected_at`, `rejection_remarks` (may be empty);
for a supervisor review `supervisor` (a user), `window_from`, `window_to`, `hand_marks`, `team_marks`,
`hand_mark_percent`; for a no-location review `employee`, `employee_name`, `captured_by` (the person's user),
`window_from`, `window_to` and `no_location_check_ins` (the others `null`); for an approved day cancelled `entry` (`null` when that entry already
had an exception, of a check-out HR refused), `employee`, `employee_name`, `attendance_date` and `captured_by`, with HR's
reason in `correction_reason`, the Half Day HR recorded (or `null`) in `attendance_record`, and who cancelled it and when
in `reviewed_by` and `reviewed_at`; then `state` (`Open`, `Under review` or `Closed`), `cause` (`Supervisor`,
`Process`, `Technical`, `Other` or `null`), `action_taken`, `attendance_record` (the HR Attendance HR recorded
after the rejection, or `null`), `correction_reason`, `reviewed_by` (a user or `null`), `reviewed_at`, `revision`
(1 when opened, one more at every review), `can_review` (this person may review it now, as above, and it is not
closed) and `days_open` (whole days since it was opened).

### `attendance_exceptions` (GET)

Takes optionally `site` (one site), `state` (`Open`, `Under review` or `Closed`; any other value is refused with
417, code `state_unknown`) and `kind` (`Rejection`, `Supervisor review`, `No-location review` or `Approved day cancelled`; otherwise `kind_unknown`). Without
`state`: those not closed (`Open` and `Under review`). Answers a list of exceptions as above, at most 200, oldest first;
with `state` `Closed` newest first by `opened_at`, so a day cancelled today is in it (it opens and closes at that moment); an old
problem closed today may fall outside the 200 (P24). **`cancelled_days`** (P24), optional: `1` from an app
that knows the kind `Approved day cancelled`. Without it, and without asking for that `kind`, the list leaves those out, because an
older app cannot read a list that has them (they are always `Closed`, so only that list has any). Since 10 December 2026 (NP-11, NM-1) each exception here and in `attendance_exception_detail` also carries
`captured_by_name`, `rejected_by_name`, `supervisor_name`, `reviewed_by_name` (as `entry`'s `captured_by_name`) and
`captured_by_role_word`, `rejected_by_role_word`, `supervisor_role_word`, `reviewed_by_role_word` (the role word at
the exception's site, as `entry`'s `captured_by_role_word`).

### `attendance_exception_detail` (GET)

Takes `name`. Answers the exception as above, plus `causes` (the list of causes, in order), `follow_up_causes`
(P316: the causes that need the action taken before closing), `action_choices` (P316: by cause, the tap choices of
what was done; `Other` has none) and `entry_details`, the
rejected entry as it is now: `state`, `attendance_status`, `shift`, `entry_type`, `work_mode`, `asset`,
`captured_at`, `check_in_time`, `remarks`, `review_remarks`, `latitude`, `longitude`, `accuracy_m`,
`location_missing`, `captured_offline`, `face_chosen_by`, `face_score`, `face_registration_unconfirmed`,
`verified_by`, `verification_method`, `verification_flagged`, `verification_remarks`, and `has_photo` (the
photograph itself through `entry_photo`); `null` for a supervisor review or a rejected capture. And
`capture_details` for a rejected face capture: `state`, `shift`, `captured_at`, `captured_offline`, `decision`,
`note`, `suggested_employee`, `remarks`, `source`, `phone_how`, `server_score`, `reason`, `has_photo` (the
photograph itself through `attendance_exception_photo`, for a person whose `can_review` is true); `null`
otherwise. And `can_record_day` (P243): this person may call `attendance_exception_record_day` now. An unknown
name: 404, code `not_found`.

### `attendance_exception_photo` (GET)

(P243, R17.) Takes `name` (the exception). Streams the photograph of the **rejected face capture** the exception
names, as `face_queue_photo` does (JPEG, PNG or WebP by its first bytes; inline, `Cache-Control: no-store, private`,
`Pragma: no-cache`, `X-Content-Type-Options: nosniff`; never a file address or a signed link; the app keeps it in
memory only). Only on the key phone (`phone_only`), for a person who may review this exception (its `can_review`: for
a rejection the site's project manager, never the people it is about), while the exception is not closed and the
capture is `Rejected` (`not_allowed` (403), also for an exception that does not exist or names no capture), and while
the capture keeps its copy (rejected captures keep it for the face queue's retention days; `no_photo`). At most
`queue_photo_per_hour` an hour per person (the face queue's setting, counted apart for this call; `limit_reached`).
Every view is written in the Access Log through Frappe's deferred insert (`make_access_log`, method
`attendance_exception_photo`, as the viewer, as P229/P232): a failure to queue it means no photo; a view can be
missing from the log if the server or Redis's cache stops before the queue is flushed (every 15 minutes). A rejected **entry's** photo stays with `entry_photo`.

### `attendance_exception_record_day` (POST)

(P243, R18.) HR records the worked day of a rejection's exception from the key phone, while the owner-only
setting `exception_record_day_on_phone` is `yes` (`no` by default; then `record_day_off` and HR
records the day in its own Attendance screen as before). A rejected **face capture's** exception is refused
(`not_allowed`): its worker is only the server's suggestion and no field records that HR confirmed it (OWNER-AGENT). Takes `name`, `reason` (why the day is recorded after the rejection, at most 500
characters), `revision` (the exception's revision the person opened; required, `version_needed`), `request_id`, and either `status` (`Present` or
`Half Day`) to make a new HR Attendance for the exception's employee and date, inserted and submitted **as the
signed-in person** (Frappe HR's own permissions and Attendance rules decide, and the field attendance guard allows it
only to the site's HR Exec or the HR Head, never to a person who captured or verified any of that worker's entries of
that day at any site (`own_record`, on the Desk too, where who submits a draft, or changes its employee, date or status, is asked the same), while the rejection's exception is open, or was closed at the Reject itself
with cause `Supervisor` (`closed_at_reject`) and no submitted salary slip covers the day: P316, proposal, owner to
confirm), or `attendance_record` to link
one HR already recorded (only a submitted one). The exception and the employee are locked first, so two HR people at
once make one record: the second is answered `already_linked` or `attendance_exists`. On MariaDB 11.8 with snapshot
isolation the second of two calls at the same moment may first get a deadlock error (Frappe's `QueryDeadlockError`);
the app resends it by itself with the same `request_id` and signature, and then gets `already_linked` or
`attendance_exists`. Either is linked to the exception under the rules of `attendance_exception_review`'s link;
the exception's state stays for the project manager's review. A signed decision (`approve`) on the key phone; the
Activity Log keeps who linked which record and why (subject `attendance-exception-day: <name>`).

Answers `name`, `attendance_record`, `correction_reason`, `state`, `revision` (the new one), and `request_id`.

| Code | Why |
|---|---|
| `record_day_off` (403) | the owner-only setting `exception_record_day_on_phone` is `no` |
| `not_allowed` (403) | not the site's HR Exec or the HR Head; a project manager, or the worker the exception is about; not a rejection, a rejected face capture, no worker named, or closed; or HR cancelled the day of this exception's entry (`attendance_day_cancel`) |
| `own_record` (403) | the person captured or verified an entry of that worker on that day (the exception's own entry, also an earlier version, sent again since), or took a face capture of them that day that was rejected, at this or another site, whichever exception they use; another HR person records it. `can_record_day` is then false |
| `not_found` (404) | no such exception |
| `changed` (`TimestampMismatchError`) | `revision` is not the exception's revision now |
| `version_needed` | no `revision` sent |
| `status_or_record` | both `status` and `attendance_record` sent: one or the other |
| `already_linked` | the exception already has its attendance record |
| `attendance_exists` | that employee and date already have an Attendance that is not cancelled; its name is beside the code as `attendance_record` and its state as `attendance_docstatus` (1 submitted: the app can offer to link it; 0 a draft: it is submitted in HR's Attendance screen first, then linked) |
| `attendance_not_submitted` | the Attendance to link is a draft; only a submitted one is linked |
| `status_unknown` | `status` is not `Present` or `Half Day` |
| `correction_reason_needed`, `correction_reason_too_long` | a reason is needed, at most 500 characters |
| `attendance_not_found`, `attendance_cancelled`, `attendance_mismatch` | the linked Attendance does not exist, is cancelled, or is not for the exception's employee and date |

Frappe HR's own refusals of the new Attendance (for example a day already recorded, or no permission to create or
submit an Attendance) come back as Frappe's errors, and nothing is kept.

### `attendance_days_approved` (GET)

(P24; owner, 23 December 2026.) The approved days of one date that HR may open to reach the cancel below. Takes `day`
(`YYYY-MM-DD`, not after today), optionally `site` (one site), `start` (default 0) and `limit` (1 to 50, default 20). Who:
the HR Head (every site's) and an HR Exec (their sites' only); never a project manager of any site, and not the admin, as
for the cancel itself. Only days `attendance_day_cancel` can take back: approved as Present, not work from home, the HR Attendance
still as the approval left it (not cancelled, or changed by a leave or request approved later). Never the person's own day.

Answers `days[]`, by site and worker: `name` (the Field Attendance Entry), `revision` (both are what the cancel needs),
`employee`, `employee_name`, `site`, `site_label` (the site's name), `shift`, `attendance_date` and `state` (`Approved`); and
`more` (true when rows follow this page). `shift` is the recorded Shift Type's own name (its ID in ERPNext), also when that Shift
Type is gone since; empty or `null` when the entry has none. A worker may have two approved days on one date, one for each shift: the
app must show the shift in the list and in the question the fingerprint answers. The cancel itself takes the entry's `name` and
`revision`, never the shift. **Nothing else**: no photo, no place, no times, not who marked or approved it.
`entry` and `entry_photo` stay refused to HR for such a day; they open after the cancel, through its exception, as after a
rejection.

| Code | Why |
|---|---|
| `not_allowed` (403) | not an HR Exec of any site nor the HR Head; a project manager of any site; `site` is not one of the HR Exec's |
| `day_invalid` | no `day`, or one after today |
| `paging_invalid` | `start` or `limit` out of range |

### `attendance_day_cancelled` (GET)

(P24; owner, 23 December 2026; the shift since 24 December 2026.) The one day the worker's notice names. Takes `name` (the notice's document). Answers one
row as in `attendance_days_approved` (also its `shift`), with `state` `Cancelled`. Only to the worker whose day it is (the Employee's user), also
when a supervisor marked it, and only while the entry is `Cancelled`. No photo, no place, no reason, not who cancelled it. For anybody
else, any other state and an unknown name the answer is the same: `not_allowed` (403).

The app knows the notice by its `reason` `day_cancelled` in `team_tasks.inbox.items` (`inform`), never by its sentence. The worker has no
right to read the entry, so this is the only notice about an entry the Inbox gives them, only for their own cancelled day, with `path`
`null`: nothing opens on the Desk, and the 4-hour mail has no link for it. **It depends on the notification service:** the reason
is in that service's own record. While the service is off (`cloud_features.notifications`), or when writing that record fails, the
notice has no reason, so it is not in the worker's Inbox, while the home still counts it.

### `attendance_day_cancel` (POST)

(P24; owner, 22 December 2026.) HR cancels a wrong approved day. Takes `name` (the Field Attendance Entry), `what`
(`not_there`: the worker was not there; `half_day`: the worker worked half a day), `cause` (`Supervisor`, `Process`,
`Technical` or `Other`), `reason` (at most 500 characters), `revision` (the entry's revision the person opened; required)
and `request_id`. A signed decision (`approve`) on the key phone. On a computer it is refused (`phone_only`): sending a
Desk press to the phone (P183) comes with the Desk button.

All or nothing, in one transaction: the day's HR Attendance is cancelled, never deleted; for `half_day` a new Half Day
Attendance is recorded for the same worker, date and shift, both **as the signed-in person** (Frappe HR's own permissions and
rules apply too); the entry becomes `Cancelled` and keeps its approval, photo and times; an exception of kind `Approved
day cancelled` is opened already `Closed`; the Activity Log keeps who, what and why. The worker (with an account), who
marked the day and who approved it get one notice each, never the person who cancelled. The Employee row is locked first, then
the entry, as in `review` (P332).

Answers `name`, `state` (`Cancelled`), `revision` (the new one), `attendance` (the cancelled one), `attendance_record`
(the new Half Day, or `null`), `exception`, `made_offline_at` when the phone sent it late, and `request_id`.

| Code | Why |
|---|---|
| `not_allowed` (403) | not the site's HR Exec or the HR Head; a project manager of any site |
| `own_record` (403) | it is the person's own day, under any account (its own sentence); or the person captured or verified an entry of that worker on that day (also an earlier version, sent again since), or took a face capture of them that day that was rejected, at any site; another HR person cancels it |
| `not_found` | no such entry |
| `changed` (`TimestampMismatchError`) | no `revision`, or not the entry's now; the entry is not `Approved` (any more); or its Attendance is not as the approval left it (cancelled, or changed by a leave or request approved later, which is put right first) |
| `payroll_done` | a submitted salary slip covers the day; a draft slip does not |
| `reason_needed`, `reason_too_long` | a reason is needed, at most 500 characters |
| `cause_unknown`, `what_unknown` | not one of the values above |
| `not_cancellable` | an approved day marked Absent, or one of work from home (its leave is cancelled instead) |
| `status_changed`, `refused` | Frappe HR saved or accepted no Half Day (for example, a leave covers the day, or the worker has left); its own sentence |

### The daily attendance closing: `attendance_closing` (GET), `attendance_closing_enter` (POST), `attendance_closing_late_seen` (POST)

(P416; owner, 29 December 2026.) Everybody who should have worked and has no attendance, by day and site. The rules are in
[the guide](../../docs/guides/field-attendance.md) ("The daily attendance closing"). The phone and the computer page use these
same three calls. Nobody is ever marked absent by the system.

**`attendance_closing`** takes, all optional: `day` (`YYYY-MM-DD`), `site`, `state` (`missing`, `waiting`, `settled` or `late`;
without it: everything open, and settled days with a late mark nobody has seen), `start` (0) and `limit` (50, at most 100).
`settled` without a day goes back 31 days. The oldest day comes first.

| Field | What it is |
|---|---|
| `days` | one line per day and site of all rows asked for, not only this part: `day`, `site`, `site_label`, `closed_at`, `missing`, `waiting`, `late` |
| `rows` | the people of this part, below |
| `more` | whether another part follows |
| `left_out` | how many days are not in this list because they are older than 31 days and payroll is done; only without `state` and `day`, else 0. They come with `state` `missing` or their `day` |
| `hr` | whether the person is HR of at least one of these sites; `false`: they only look |
| `statuses` | what HR may choose: `Present`, `Half Day`, `Absent`, `On Leave`; empty when `hr` is `false` |
| `leave_types` | the kinds of leave for `On Leave`; empty when `hr` is `false` |

| Field of a row | What it is |
|---|---|
| `name`, `revision` | the row, and its version for the two saves |
| `day`, `employee`, `employee_name` | the day and the person |
| `site`, `site_label` | the one site the day counts for: where the person's team belonged when that site's first shift began; `null` without a site |
| `supervisor_name` | the person's supervisor, or `null` |
| `state` | `missing`, `waiting` or `settled`, read at this moment |
| `waits_for` | for `waiting`: `verification` (the engineer), `approval` (the project manager), `hr_confirmation`, `face_check` or `leave`; else `null`. A staff member's own undecided attendance request counts as `approval` |
| `status` | the status of a settled day; `null` when it became a day off |
| `settled_by` | `hr`, `mark`, `leave` or `other`; else `null` |
| `settled_by_name`, `settled_at` | who in HR entered it and when; only with `settled_by` `hr` |
| `reason` | HR's reason; always `null` for a project manager |
| `head_told_at` | when the HR Head was told that it was still open |
| `late_mark` | `null`, or the mark that arrived after HR entered the day: `status`, `captured_at`, `arrived_at`, `captured_by_name`, `seen` |
| `may_enter`, `why_not` | whether this person may enter the day here and now, and if not why: `look_only`, `waiting`, `settled`, `own_record`, `nobody_else`, `not_active`, `payroll_done` or `computer_only` |

Names only: no user ID, mail address, photo or place. A supervisor's draft that was never sent counts as `missing`.

**`attendance_closing_enter`** takes `name`, `status`, `reason` (5 to 500 characters), `revision`, `leave_type` (only and always
with `On Leave`) and `request_id`, and answers the row as above, as it is now. `Present`, `Half Day` and `Absent` make the day's
Attendance as the signed-in person. `On Leave` asks for a leave of that day; the person's leave approver decides it, and until
then the row is `waiting` for `leave`. HR's own entry can be changed the same way until payroll is done: the earlier Attendance is
cancelled, never deleted. On the key phone it is a signed decision (`attendance`): the signature covers the whole request, so a
changed status or reason is refused (`signature_mismatch`). While the owner's setting `attendance_closing_on_phone` is `no` (the default),
a phone gets the list with `why_not` `computer_only`, and this call refuses with the same code.

**`attendance_closing_late_seen`** takes `name`, `revision` and `request_id`: HR has seen the late mark. The day stays as HR
entered it; the row keeps who saw it and when. Entering the day again also counts as seen.

Refusals of the three calls:

| Code | Why |
|---|---|
| `not_allowed` (403) | the list: neither HR nor a project manager of the site; the two saves: not HR of the site, a project manager anywhere, or no such row |
| `day_invalid`, `state_unknown`, `paging_invalid` | the list was asked for wrongly |
| `version_needed`, `changed` | no `revision`, or not the row's now |
| `computer_only` (403) | on a phone while `attendance_closing_on_phone` is `no` |
| `status_unknown`, `leave_type_needed`, `leave_type_not_used` | the choice is not complete, or a kind of leave without `On Leave` |
| `reason_needed`, `reason_too_long` | 5 to 500 characters |
| `waits_for_decision` | a mark or a leave of that day is decided first |
| `already_settled` | the day has an attendance or an approved leave, or HR's entry has this status already |
| `own_record` (403) | another HR person enters it: the person's own day, a worker of their own team, or one they marked, checked or whose capture they took and it was rejected that day; the day of an HR person when the caller is no HR Head |
| `nobody_else` (403) | the same, and no other HR person may enter it either: an HR person has to be named |
| `not_active` | the person did not work here that day |
| `payroll_done` | a submitted salary slip covers the day |
| `too_old_to_enter` | only while `attendance_closing_hr_until` is `limit`: the day is longer ago than `late_save_max_days` |
| `attendance_exists` | a draft for the day lies in the Attendance list |
| `you_are_their_approver` | `On Leave`: the person entering it is the worker's only leave approver; another HR person asks |
| `nothing_to_do` | there is no late mark to see |
| `refused` | Frappe HR did not accept it; its own sentence |

**A mark that arrives late:** `submit`, `self_check_in` and the offline captures answer as before. For a day HR has entered, the entry's
`state` is `Cancelled` with the remark "HR has already entered this day."; it waits for nobody and changes no attendance.

### `attendance_exception_review` (POST)

Takes `name`, and optionally `cause`, `action_taken`, `state` (`Under review` or `Closed`), `revision` (the revision
the person opened), `request_id` (as on the other saves: a repeat answers the first answer, with
`repeated: true`), and for a rejection `attendance_record` (an HR Attendance) with `correction_reason` (at most 500
characters). A value that is not sent keeps what is there; an empty one clears it.

**`action_choice`** (P316; owner, 20 December 2026), optional: one of `action_choices` for the cause the review ends
with (refused otherwise: `action_choice_unknown`). It is stored apart from the typed note, in `action_choice`, with
`action_choice_by` and `action_choice_at` (who tapped it and when), so a report tells a choice from a typed note.
With no `action_taken` typed, the choice's words are also the action taken (closing still needs one). The Desk form
never changes these three fields. The exception's rows carry them (`action_choice_by` with `_name` and `_role_word`).
A later review that changes the cause clears them (#460 review). A note of only spaces or zero-width characters is no
note (`action_needed` where one is needed).

**A rejected day is not counted** (owner, 1 December 2026). When HR finds that the worker did work, HR records the
attendance in its own Attendance screen with the reason (allowed by hand for a field worker only to a reviewer,
for the employee and date of an open rejection exception), and links it here. This call creates no attendance. The
record must be for the same employee and date as the rejected entry and submitted, not a draft or cancelled; this is asked at every review, also of a link made earlier. (Since P243, HR may also
record it from the key phone, `attendance_exception_record_day`, while the owner allows it.) Without
`state`, an `Open` exception moves to `Under review` and any other keeps its state.

Answers `name`, `kind`, `state`, `cause`, `action_taken`, `attendance_record`, `correction_reason`, `reviewed_by`,
`reviewed_at`, `revision` (the new one), and `request_id` when one was sent. Closing closes the exception's Inbox items and resolves its admin alert.

Refusals (417 unless said otherwise), with `code` at the top of the answer:

| Code | Why |
|---|---|
| `not_allowed` (403) | no review role; or the person rejected or marked it, it is their own attendance, or they are the supervisor under review |
| `not_found` (404) | no such exception |
| `changed` (`TimestampMismatchError`) | `revision` is not the exception's revision now: refresh before saving |
| `exception_closed` | the exception is closed; a closed exception is final |
| `cause_needed`, `action_needed` | closing needs a cause, and the action taken unless the cause needs no follow-up (`Supervisor`; P316) |
| `cause_unknown` | the cause is not one of `causes` |
| `action_choice_unknown` | the tapped choice is not one of `action_choices` for the cause (P316) |
| `state_unknown` | the state is not `Under review` or `Closed` (nobody moves one back to `Open`) |
| `action_too_long` | the action taken is over 2,000 characters |
| `correction_reason_needed`, `correction_reason_too_long` | an attendance record needs a reason, at most 500 characters |
| `attendance_not_found`, `attendance_cancelled`, `attendance_mismatch` | no such Attendance; it is cancelled; it is not for the rejected entry's employee and date |
| `attendance_not_submitted` | the Attendance linked now or earlier is a draft: HR submits it first, or `attendance_record` names another one (empty removes the link) |
| `correction_not_for_kind` | a supervisor review has no attendance to link |

## HR's requests for other people (P283; Q6 on #383)

For HR (HR Manager, HR User: `hr` of `bootstrap`), on the key phone: a **Compensatory Leave Request** (a day off for
holiday work), an **Attendance Request** (on duty, or work from home) or a **Shift Assignment** for another employee.
HR makes it as a draft; **the person's approver on record** approves it (Frappe's Submit) or rejects it (see "Who
decides" below; HR when they have none, and for a Shift Assignment); HR withdraws a draft or
cancels a submitted one (Frappe's Cancel). **Nothing is deleted** (after the research of 15 December 2026: every HR
system keeps a rejected request): a rejected or withdrawn draft is kept with Frappe's own Discard (v16, `docstatus` 2,
its Write permission decides; these doctypes have no Rejected status), and every closing leaves its reason on the
document as a Comment ("Rejected by HR. Reason: ...", "Withdrawn by HR. ...", "Cancelled by HR. ..."), beside the
Activity Log line. A Comment is read as far as its document is: **the employee can read why** on a Compensatory Leave
Request and an Attendance Request (Frappe HR's roles Employee and Employee Self Service read their own); on a Shift
Assignment only with the role Employee (Employee Self Service has no read on it), **else HR can read why**. No
permission is widened. Every call runs as the signed-in HR person, so Frappe HR's own permissions and
rules decide again, as on the Desk (a compensatory leave needs holidays the person worked with submitted attendance;
overlaps; the shift's limits; Submit, Cancel and Write permissions). Code: `custom_hr/hr_requests.py`.

The rules of HR's work for others hold on every call:

- **a signed decision** (P217: the key phone, `X-Signed-Decision`, the refusals of "Refusals of every verify, approve
  and pay"), a `reason` (5 to 1,000 characters, written with the act in the Activity Log) and a `request_id` (kept
  once; the app sends a request whose answer was lost again by itself, for `decision_resend_hours`, 24);
- **never one's own record** under any account (`own_record`, 403: the linked user, or a record matched by mail or
  mobile, both ways), **never an owner's** (`owner_record`, 403, the site config `custom_hr_owners`);
- **who decides** (#391, P283, option (a), decided by the owner, 16 December 2026): at the phone's decide, and on the
  Desk's Submit, Cancel and Discard of every request of these two kinds, made here or on the Desk (the owner, 17
  December 2026; `hr_requests.maker_never_submits`, `hr_requests.decider_only_cancels` and
  `hr_requests.decider_only_discards`; the MD's rule that the app and the web work the same), a
  **Compensatory Leave Request** is decided only by the person's leave approver on record, an **Attendance Request**
  only by their shift request approver on record (Frappe HR's `shift_request_approver`: Attendance Request has no
  approver of its own in HRMS); another HR person is refused `not_their_approver` (403), HR Managers too; a caller
  neither HR nor the approver gets `not_allowed` (403) whether or not an approver exists. "On record" follows HRMS's
  own `get_approvers` (v16.60.1): the Employee's field when that user is enabled, else the Department Approver rows of
  the same name (`leave_approvers`, `shift_request_approver`) of their department and every department above it,
  disabled departments and users left out; never the person, and none when the person set it themselves
  (`work_from_home.approvers_on_record`). One who changed who approves the person does not count and is refused
  `self_appointed_approver` (403): who made the newest change of the Employee's approver field, whatever its value
  (set, moved or cleared; when the Employee was made with it set, its maker), or of its `department`; when the
  field's user is disabled, who disabled them; and, while the department's rows supply the approvers, who added,
  removed or changed those rows (Department's version history, switched on by this app at migrate with a Property
  Setter; a row made before it was on: its creator, not reliably traceable, so the owner reviews existing rows once
  at deploy); while those rows count, who last disabled or moved (`parent_department`) the department or one above
  it, and who last disabled a user listed on those rows (ERPNext v16 disables a user itself when the Employee leaves
  Active, saved as the one who changed the status) (`work_from_home.who_shaped`). Department write alone counts for
  nothing: ERPNext v16 lets HR User and HR Manager write Departments. Only when nobody counts, HR decides. A request
  nobody but its maker could ever decide (no approver on record and no other HR person who did not shape who
  approves; for example a company with one HR person) is refused at the make, `no_one_else_decides` (403), and a
  waiting one says so in `hr_request_outcome`'s `why_not`. A **Shift
  Assignment** is always HR's. The approver on record needs no HR role here, but Frappe's own permissions still
  decide: Frappe HR gives only HR Manager and HR User submit on these two doctypes (the role Employee has none), so
  an approver without an HR role is refused by Frappe until the owner decides how they get it (pending). A maker
  who is the person's only approver on record may not make it (`you_are_their_approver`, 403). Discarding a request
  made here: the one who asked for it (a withdraw), else only the one who decides it (a reject); cancelling it (the
  Desk's Cancel too, `hr_requests.decider_only_cancels`, before cancel): only the one who decides it, never one who
  shaped it or the person; no HR Manager by role (owner's agent's review of c15f519b, 3). While the version history of
  Employee, User or Department is off (this app switches it on at migrate), nobody decides these two kinds
  (`history_off`, 403). An HR user with no Employee record linked to their user neither makes nor decides these two
  kinds (`no_employee`, 403, "Your user has no employee record. Ask HR."; also at a Desk insert,
  `hr_requests.maker_has_employee`, before insert; only the user Administrator exempt, not the System Manager role; an
  Employee whose `user_id` that very user set does not count). A withdraw is the very account that asked only (`asked_it`). "Made on the phone by" (`custom_made_on_phone_by`, read-only Link to User on all three
  kinds): set by the make only, never changed (`hr_requests.mark_kept`, validate, `not_allowed`), backfilled at
  migrate from the Activity Log line; `made_by` reads it first. Two user accounts are one person only through HR's
  Employee records (`same_person`; never by the users' own mail or mobile fields). A
  Desk discard writes the same Comment and Activity Log line as the phone (`hr_requests.logged_discard`), so
  `hr_request_outcome` reads it. No request of these two kinds is deleted, wherever made (`hr_requests.never_deleted`, on trash,
  `not_allowed`; Frappe HR v16.60.1 gives delete to HR Manager, HR User and Employee). An amended request
  (`amended_from`) counts as made where the one it amends was;
- **the maker never decides** (`raised_by_you`, 403): the person who made a request, under any account, neither approves
  nor rejects it. On every path (`hr_requests.maker_never_submits`, before submit: the Desk's form, the list's bulk
  Submit `submit_cancel_or_update_docs` and its background job, `frappe.client.submit`, a workflow, an import that
  submits): a **Compensatory Leave Request** or an **Attendance Request** is never submitted by the one who made it,
  whether made on the phone or the Desk (the MD's rule that the app and the web work the same; Q11). A **Shift
  Assignment** only when made on the phone (its Activity Log line `hr-phone: request made <name>`); the Desk's own and
  the Shift Assignment Tool's follow Frappe (shifts change no pay directly and bulk shift tools have no approval step
  anywhere; the owner may tighten it). Installs, migrations, patches and the Administrator are not people deciding;
- **withdrawing** a waiting request: only the one who asked for it (under any account); anyone else, an HR Manager
  too, is refused `not_allowed` ("... If you decide it, reject it instead.");
- **who shaped it never decides it** (Opus review and recheck of Q6): besides its owner and the maker our own Activity
  Log line names (`hr-phone: request made <name>`, kept if someone rewrites `owner`), anyone who wrote any row of its
  Version log (whatever field) or saved it last (`modified_by`, when not its owner), under any account, is refused
  `raised_by_you` at the phone's decide and at every submit; so is a submit that itself changes any field (a change and
  a submit in one call), in its own words: "You made this request, ..." for the maker, "You changed this request, so
  another person decides it." for one who only changed it. The person a request is for never submits it
  (`own_record`, any account; a Shift Assignment made on the phone too, on the Desk as on the phone). On a waiting draft (`hr_requests.owner_only_edits`, validate: `not_allowed`, "Only the
  person who made this request changes what it asks for."): nobody rewrites `owner`, and only its owner changes what it
  asks for: employee, `company`, dates, half day, kind of leave, on duty or work from home, explanation,
  `include_holidays`, the `shift`; a shift's type, dates, status, `overtime_type`, `shift_location`,
  `shift_schedule_assignment`. The `shift` of an Attendance Request counts as changed when it was already set, and
  when someone other than the owner sends one over an empty saved one (`hr_requests.shift_sent`, before validate,
  before Frappe HR's `validate_shifts` fills an empty one: a save is refused `not_allowed`, a submit `raised_by_you`);
  Frappe HR's own fill of an empty one passes. Shift Assignments only when made on the phone. Installs, migrations,
  patches and the Administrator excepted;
- **the rules of making one hold at every submit** (`hr_requests.submit_rules`, before submit: the Desk, the bulk
  Submit, a workflow, an import, the phone's decide): an Attendance Request is never a field worker's
  (`field_managed`), Work From Home only on approved work-from-home days (`wfh_not_approved`), no future day
  (`day_invalid`), never on days payroll is done (`payroll_done`); a Compensatory Leave Request has no future worked day
  (`day_invalid`);
- **a document another save holds** is the busy answer `in_progress` (409): the app keeps the request and sends it again
  by itself;
- **no duplicate** (`duplicate`): another request of the same kind for the same employee, not cancelled, that shares a
  day is refused at the make and again at the approve (an open-ended shift runs on). Shift Assignments follow Frappe
  HR's own HR Settings `allow_multiple_shift_assignments`: while it is on, overlapping shifts are not refused here and
  Frappe HR's own rules decide (overlapping timings stay refused there);
- **payroll done, fail closed** (`payroll_done`): no Attendance Request or Shift Assignment on days a submitted Salary
  Slip covers (a draft one does not block), at the make, the approve and the cancel of a submitted one (a draft
  withdrawn or rejected changes no paid day). A **day off for holiday work is not refused**: it adds leave valid from
  after the worked days, changes no paid day, and Frappe HR already needs submitted attendance on those days;
- **never over newer data**: deciding and cancelling send the `modified` they showed (`changed`, `TimestampMismatchError`).
  A late resend (past `decision_signature_seconds`) is judged against it; a make overwrites nothing and is answered once
  by its request ID.
- **Field workers** (a team on a site, or `custom_field_attendance_required`) get no Attendance Request (`field_managed`,
  403): their days come from the site's marking. **Work From Home** only when every day is a day of an approved
  work-from-home request (`wfh_not_approved`; Q4 of #383).

Compensatory leave has no second-approver limit: the holidays worked cap it.

The lists are Frappe's own, read as HR (`frappe.client.get_list`): a person's requests of each kind by `employee`; the
ones waiting by `docstatus` 0.

### `hr_request_make` (POST)

Takes `employee`, `doctype` (`Compensatory Leave Request`, `Attendance Request` or `Shift Assignment`; else
`kind_unknown`), `payload` (JSON), `reason`, `request_id`. The payload by kind:

| Kind | Payload | Set on the document |
|:--|:--|:--|
| Compensatory Leave Request | `leave_type`, `work_from_date`, `work_end_date` (not after today), `half_day`, `half_day_date` within | the same, `reason` = HR's reason |
| Attendance Request | `kind` (`On Duty` or `Work From Home`), `from_date`, `to_date` (not after today), `half_day`, `half_day_date` within | `reason` = `kind`, `explanation` = HR's reason, `include_holidays` 0 |
| Shift Assignment | `shift_type`, `start_date`, optional `end_date` | the same, `status` Active |

Frappe's read permission on the Employee is checked first: a person HR may not read, a missing one or no employee at all
is one refusal, `not_allowed` ("You may not act for this person."), before anything could tell whether someone exists,
is active or has payroll done. Every other field sent is left out. Answers `name`, `doctype`, `docstatus` (0),
`modified`. Refusals: `kind_unknown`,
`not_allowed`, `own_record`, `owner_record`, `not_found` (no such active employee), `you_are_their_approver`, `no_one_else_decides`, `leave_type_needed`,
`shift_type_needed`, `dates_needed`, `dates_invalid`, `day_invalid`, `field_managed`, `wfh_not_approved`, `duplicate`,
`payroll_done`, `reason_needed`, `reason_too_long`, `refused` (Frappe HR's own sentence), `hr_invalid` (a value that
cannot be read).

### `hr_request_decide` (POST)

Takes `doctype`, `name`, `decision` (`approve` or `reject`), `modified` (as the list gave it), `reason`, `request_id`.
Only the person's approver on record (HR when they have none, and for a Shift Assignment: "Who decides" above).
Approve submits the draft as the caller; reject keeps it (Frappe's Discard) with the reason as a Comment. Answers
`name`, `doctype`, `decision`, `docstatus` (1 after an approve, 2 after a reject), `modified`. Refusals: `kind_unknown`, `not_allowed`, `not_their_approver`, `raised_by_you`, `own_record`,
`owner_record`, `not_pending` (not a draft any more), `decision_unknown`, `changed`, `duplicate`,
`payroll_done`, `field_managed`, `wfh_not_approved`, `day_invalid`, `reason_needed`, `reason_too_long`, `refused`,
`in_progress`.

### `hr_request_cancel` (POST)

Takes `doctype`, `name`, `modified`, `reason`, `request_id`. A draft is withdrawn (kept, Frappe's Discard; only the one
who asked for it), a submitted request cancelled by the one who decides it (the approver on record, HR when none; never
one who shaped it) (Frappe's Cancel: Frappe HR takes back the days or
the attendance it gave); either way the reason is a Comment on the document. Answers `name`, `doctype`, `docstatus`
(2), `outcome` (`withdrawn` or `cancelled`), `already` (true when it was closed already). Refusals: `kind_unknown`,
`not_allowed` (withdrawing someone else's request), `own_record`, `owner_record`, `not_their_approver`,
`self_appointed_approver`, `raised_by_you`, `history_off`, `no_employee`, `changed`, `payroll_done`, `reason_needed`, `reason_too_long`, `refused`, `in_progress`.

### `hr_request_outcome` (GET)

Takes `doctype`, `name`; read by HR, or by a holder of the role Request Approver (an approver on record without an HR
role, P291: their own people's requests only); Frappe's read permission on the request decides. Answers `name`, `doctype`,
`docstatus`, `modified`, `state` (`waiting`, `approved`, or for a closed one `rejected`, `withdrawn`, `cancelled` from
the server's own newest closing Activity Log line `hr-phone: request <outcome> <name>`, else `closed`) and `reason`
(that line's reason, or none). Comments are for people to read on the Desk; a Comment anyone adds or edits changes
nothing here.
Refusals: `kind_unknown`, `not_allowed`.

**The approver's role (P291).** An approver on record without an HR role holds the role Request Approver, given and
taken away by the server itself (`custom_hr/approver_role.py`): read, write, submit and cancel on these two kinds, for
their own people only (User Permission rows on Employee for these two doctypes). `hr_request_decide` and
`hr_request_cancel` answer them exactly as `may_decide` says; anyone else is refused as before.

## HR's work for other people (HR on the key phone, P282; R29, 14 December 2026)

For HR (HR Manager, HR User: `hr` of `bootstrap`). Every call runs as the signed-in HR person: Frappe HR's own
permissions and rules decide again, as on the Desk. Never on one's own record under any account (`own_record`, matched by the linked user, mail or mobile; one's own leave is the
person's own path). Every write is a **signed decision** (P217: the key phone, `X-Signed-Decision`, the refusals of
"Refusals of every verify, approve and pay"), takes a `reason` (5 to 1,000 characters, written with the act in the
Activity Log) and a `request_id` (kept once, `request_status` answers it). A change of an existing document sends the
`modified` it showed; another one is refused `changed` (`TimestampMismatchError`). A late resend of a change (past
`decision_signature_seconds`) is judged against that `modified` (`stale_decision`); a create (`hr_leave_apply`,
`hr_leave_allocate`, `hr_attendance_mark`) overwrites nothing and is answered once by its request ID. Code:
`custom_hr/hr_writes.py`.

The owner's answers on #383 (15 December 2026):

- **Never the owner's records** (Q10): an employee who is one of the owners in the site config `custom_hr_owners`
  (under any account, matched as `own_record`) is refused `owner_record` (403) on every write.
- **Made offline** (Q8): a write the app sent late (kept without signal or after a lost answer; its fingerprint older
  than `decision_signature_seconds`, within `decision_resend_hours`) answers `made_offline_at` (`YYYY-MM-DD HH:MM`,
  the site's time, when the phone made it) beside its own fields, and its Activity Log line says
  "(phone says made offline at <time>)". A write sent at once has no `made_offline_at`.
- **The maker does not decide** (Q11): the HR person who asked for a leave for someone (who made it) is refused when
  deciding it through `approval_decide` (`raised_by_you`, 403), and on the Desk too: a save or submit that moves the
  leave to Approved by its maker is refused `raised_by_you` (`hr_writes.maker_never_approves`; an import is checked
  too; only installs, migrations, patches and the Administrator are not).

**Field workers stay with the site's marking** (owner, 1 December 2026): an employee with a team on a site or
`custom_field_attendance_required` gets no attendance from these calls (`field_managed`, 403); a rejected field day is
recorded only through `attendance_exception_record_day`, behind its owner-only switch. `guards.validate_attendance`
still decides at every save.

### `hr_leave_apply` (POST)

Takes `employee`, `payload` (JSON: `leave_type`, `from_date`, `to_date` as YYYY-MM-DD, `half_day` 0 or 1,
`half_day_date` within the leave (one day: that day), `description` up to 2,000 characters, optional `leave_approver`),
`reason`, `request_id`. Makes an Open Leave Application for that active employee and their company. The leave approver:
a sent one only when it is one of the employee's approvers on record (`leave_approver_invalid`), else the Employee's
own when it is on record, else none. Its approval is the approver's, as any leave. A leave whose approver would be
the caller is refused `you_are_their_approver` (they would decide their own request; on the Desk too, for anyone, a
project manager included). Answers `name`, `status`, `docstatus`, `modified`, `total_leave_days`.

### `hr_leave_allocate` (POST)

Q5 (owner's answer on #383). Takes `employee`, `payload` (JSON: `leave_type`, `from_date`, `to_date` as YYYY-MM-DD, the
period; `new_leaves_allocated`, the days given, more than 0 and at most 366, in halves), `reason`, `request_id`. Makes
and submits a Leave Allocation for that active employee and their company, as HR: Frappe HR's permissions and rules
decide (an overlapping allocation of the kind, the kind's own limits: `refused` with its sentence). Not checked against
payroll (an allocation changes no paid day). Answers `name`, `docstatus`, `leave_type`, `new_leaves_allocated`,
`pending_second`, `modified`, `from_date`, `to_date`.

**A second approver for large allocations** (the owner's agent on #383, 15 December 2026): with the owner-only setting
`leave_allocation_second_approver_days` above 0 (0, off, by default), every allocation made on the phone while the
setting is above 0 is marked `custom_waits_second_approver` (read-only, copied into an amendment). The setting is
compared with the employee's **counted total**: every positive Leave Ledger Entry of that employee, whatever its
`transaction_type` (a Leave Allocation, a Leave Adjustment, anything else that gives days), of every kind of leave,
whose period overlaps every 12 months that touch the allocation (from the earlier of its first day and its last
day less a year plus a day, to the later of its last day and its first day plus a year less a day; nobody can edit
it), carried-forward days too, plus earned leave still to come
(Earned Leave Schedule rows not attempted, and failed ones not allocated; without a schedule, the policy's annual
amount minus what was given), plus the new days. A ledger entry whose employee or kind of leave differs from its
allocation's stored ones, or whose dates fall outside them, is refused (`not_allowed`) before anything else ("Give
these days with a start date inside the allocation." when it starts before the allocation, as "Allocate leaves"
without a date does for a future one). The counted rows are read with locking reads after the employee's lock. An
allocation that sets `leave_policy_assignment`, `leave_policy` or `earned_leave_schedule` rows is refused
(`not_allowed`) unless made inside that assignment's own approved submit; a draft assignment's policy, employee,
basis, period, dates and carry-forward are changed only by its owner (`not_allowed`); an approved assignment's
earned-leave retry ("Retry failed allocations" only) passes while what was given, the entry and the rows still to
come stay within all its schedule rows (an earned-leave kind only); a
top-up or amendment of an assignment's allocation is refused with "This allocation came from a leave policy
assignment. Cancel the assignment and make a new one." An assignment's projection adds the days it would carry
forward. A Leave Policy Assignment is judged when it is submitted: every policy detail's
`annual_allocation` plus the counted days; above the setting it needs a second approver ("Save the assignment;
another HR manager submits it.", `raised_by_you`), and the allocations made inside that submit pass. While the
setting is on, nobody but a draft allocation's owner changes its days, kind, period, employee or carry-forward
(`not_allowed`). The rule
is applied everywhere, on the phone and on the Desk; the setting 0 turns it off. One whose total is above the setting
is only inserted (`docstatus` 0, `pending_second` true, `custom_second_approver_pending` 1, counted again at every
save of a draft, whenever days are given to the employee, and when it is decided), one within it is submitted at once.
The submit of any allocation whose total is above the setting (by the call or on the Desk, the Desk's own and a Leave
Policy Assignment's included; installs, migrations, patches, the scheduler and Administrator exempt) needs the second
approver: an HR Manager
(`not_allowed`) who is not its maker under any account (`raised_by_you`: the owner; an employee of either whom
`same_human` matches with the other; never by the users' own mail or mobile fields, since #391) and not the employee (`own_record`,
`owner_record`); "its maker" is everyone who had a hand in the draft (its owner, the stored owner and `modified_by`,
every Version row's user, our "leave given" Activity Log line's user; one who only changed it is told "You changed
this draft, so another HR manager approves it.", also `raised_by_you`), and a draft's `owner` is never changed, even
while the setting is 0 (`not_allowed`). Every other positive Leave Ledger Entry (Frappe HR's "Allocate leaves" by the Desk or the REST
method route, an update after submit, a Leave Adjustment, whose period is its `leave_allocation`'s) that takes the
counted total above the setting is refused for everyone (`not_allowed`): larger amounts go through cancel and amend,
so a second HR manager approves them. An entry whose allocation does not exist is refused (`not_found`). So 10 + 10 +
10, in one allocation or in several, of one kind or several, needs the second approver from the point the total is
above the setting. A Compensatory Leave Request's days are not refused. On a waiting draft nobody but its owner
changes `new_leaves_allocated`, `leave_type`, `from_date`, `to_date`, `employee` or `carry_forward` (`not_allowed`).
Two people at the same moment wait on the employee's row before counting. The mark is never taken off. With the
setting on and the
fields not made yet (deployed before migrate), the phone refuses to give days and the ledger refuses entries above the
setting (`second_approver_not_ready`); within the setting everything passes. Off: submitted at once, as before. The
held one is decided with `hr_leave_allocation_decide`, or submitted on the Desk by its second approver; the app lists
only drafts with `custom_second_approver_pending`.

### `hr_leave_allocation_decide` (POST)

Takes `name` (a marked Leave Allocation waiting, `docstatus` 0), `decision` (`approve` or `reject`), `modified` (as read),
`reason`, `request_id`. A signed decision of an HR Manager who did not make it: `approve` submits it, `reject` keeps
the draft and discards it (Frappe's Discard: `docstatus` 2, never deleted), with the reason as a Comment on it the
HR can read on the allocation (Leave Allocation is read by HR User and HR Manager only) and in the
Activity Log (Frappe's permissions decide both). Answers `name`, `decision`, `docstatus`
(1 when approved, 2 when rejected), `reason`. Refusals:
`not_allowed` (not an HR Manager), `raised_by_you`, `own_record`, `owner_record`, `not_found`, `not_pending` (decided
already, or not held by the phone), `decision_unknown`, `changed`, `reason_needed`, `reason_too_long`, `refused`.

### `hr_leave_cancel` (POST)

Takes `name`, `modified`, `reason`, `request_id`. An Open draft is withdrawn (Frappe HR's discard: status Cancelled);
a submitted one (approved or rejected) is cancelled with Frappe's Cancel (its cancel permission decides). One cancelled
already answers `already: true` with nothing changed. Answers `name`, `status`, `docstatus`, `modified`, `already`.

### `hr_attendance_mark` (POST)

Only while the owner's setting `hr_attendance_on_phone` is `yes` (`no` by default; Q4): else refused
`hr_attendance_off` (403) before anything else, and the app offers no "Mark a day" or "Correct this day". Takes
`employee`, `attendance_date` (today or earlier), `status` (`Present`, `Absent`, `Half Day`, `Work From Home`;
`On Leave` comes only from an approved leave; `Work From Home` only on a day of an approved work-from-home request,
P174, else `wfh_not_approved`), `reason`, `request_id`. Inserts and submits an Attendance for that office employee. A day with an Attendance already (draft or submitted) is refused `attendance_exists`, with its name
in `attendance_record`. Answers `name`, `status`, `attendance_date`, `docstatus`.

### `hr_attendance_correct` (POST)

Only while `hr_attendance_on_phone` is `yes` (`hr_attendance_off`); `Work From Home` as for marking
(`wfh_not_approved`). Takes `name` (a submitted Attendance), `status`, `modified`, `reason`, `request_id`. Frappe's own
correction in one
transaction: the day is cancelled and its amended copy with the new status submitted. Answers `name` (the amended
copy), `amended_from`, `status`, `docstatus`. P325: the cancel asks the rules of a cancel by hand
(`guards.before_cancel_attendance`): `own_record` (403) also when the caller captured or verified the person at a site
that day ("You marked or checked this worker on that day, so you cannot cancel the day yourself. Ask another HR person
to cancel it."); nothing is changed.

### `hr_employee_relink` (POST)

#391 (owner, 17 December 2026, option (b)). Takes `employee`, `modified`, `user_id` (the account the page showed;
`changed` when the record now holds another), `reason`, `request_id`; a signed decision on
the key phone, any status. Only a trusted linker (the owner, who also needs an HR role here, or an enabled account the owner named in
`hr_link_trusted_users`) stamps the staff record's link to its user again: the two read-only stamp fields
(`custom_user_link_stamp`, `custom_user_link_by`, which the server writes at every save that changes the User ID,
`hr_writes.stamp_link`) take the same `user_id` and their name, with a Comment and the Activity Log line; then the link
counts for HR's requests (`link_untrusted` before). Answers `employee`, `user_id`. Refusals: `not_allowed` (not a
trusted linker), `own_record`, `owner_record`, `not_found`, `no_user_linked`, `changed`, `reason_needed`,
`reason_too_long`, `refused`, the signature's.

### `hr_employee_contact` (GET) and `hr_employee_contact_save` (POST)

`hr_employee_contact` takes `employee`; answers `employee`, `employee_name`, `modified`, `own`, `owner_record` (Q10:
true for an owner's record, no write offered), and since #391 the link: `user_id`, `link_counts`, `linked_by` (its
newest setter), `link_source` (`stamp`; `history` or `maker` for a record made before the stamp; `changed`: a stale stamp or a newer
change; `unstamped`: made after the stamp without one), `user_enabled`, `user_other_records` and
`may_relink` (the caller may link it again: a trusted linker, a linked user, not their own or an owner's record); and the seven
fields HR may change from the phone:
`person_to_be_contacted`, `emergency_phone_number`, `relation` (140 characters each), `current_address`,
`permanent_address` (1,000 each), `cell_number` (the mobile, 20) and `personal_email` (140). Nothing else: never bank,
pay, salary, role, user or status (the link is shown, never changed here).

`hr_employee_contact_save` takes `employee`, `modified`, `values` (JSON of only those fields; empty clears one),
`reason`, `request_id`. Writes only what changed. Answers `employee`, `modified`, `changed` (the field names) and
`number_check_needed` (true when a new mobile was saved). The mobile and the personal mail (Q3, Q13):

- a mobile has 10 to 15 digits (`+`, spaces, `-` and brackets allowed; `mobile_invalid`); a mail one `@` and a dot
  (`email_invalid`);
- **one mobile number belongs to one person**: a mobile another active Employee already has, compared by its last ten
  digits (the rule `own_record` matches people by), is refused `mobile_taken`, never saying whose it is;
- the same rule holds on every path (the Desk, an import): an Employee save whose mobile changed (or that makes the
  record Active again) to one another active Employee has is refused `mobile_taken`, and a personal mail another active
  employee (personal or company mail) or another user already has, `mail_taken` (`hr_writes.one_number_one_person`);
- a changed mobile or personal mail is told to the person at their old addresses (old personal mail, company mail,
  their user's mail): "Your contact details in the company system were changed by HR. If you did not ask for this,
  tell HR at once." (no new value, no name, no reason; not for their own change, nor at install, migrate or patch;
  queued with `delayed`; a mail that cannot be queued is logged and never stops the save; `hr_writes.tell_contact_changed`);
- a mobile or mail that would make the record the HR person's own or the owner's is refused after the save (`own_record`,
  `owner_record`; nothing is kept);
- a changed mobile is no longer verified at once: the number check compares the number on record
  (`number_check_status` answers `number_verified: false`), so the person verifies the new number with "Verify my
  number" (`number_check_start`), as a new person does.

Refusals (417 unless said otherwise), with `code`:

| Code | Why |
|---|---|
| `not_allowed` (403) | not HR; or Frappe HR's permission refused the save (its sentence) |
| `own_record` (403) | the employee is the HR person's own, or the record shares their mobile or mail; another HR person can do it |
| `owner_record` (403) | the employee is one of the owners (`custom_hr_owners`): HR does not change it (Q10) |
| `hr_attendance_off` (403) | marking or correcting a day: the owner's `hr_attendance_on_phone` is `no` (Q4) |
| `wfh_not_approved` | Work From Home on a day without an approved work-from-home request (Q4) |
| `days_invalid` | an allocation's days: not more than 0 and at most 366, in halves (Q5) |
| `mobile_invalid`, `email_invalid` | a mobile without 10 to 15 digits; a mail address that cannot be used (Q3) |
| `mobile_taken` | another active employee has this mobile: one number, one person (Q13) |
| `mail_taken` | another active employee already has this mail address; or an existing sign-in not linked to this employee has it ("link that sign-in to the employee first") |
| `second_approver_not_ready` | giving leave days: the second-approver rule is on but the site is not migrated yet; nothing was made |
| `not_pending`, `decision_unknown` | a leave allocation decided already; a decision other than approve or reject |
| `you_are_their_approver` (403) | the caller is the employee's leave approver: another approver is set first, or the person asks |
| `not_found` (404) | no such employee (or not active), leave request or attendance day |
| `field_managed` (403) | a field worker: attendance comes from the site's marking (Attendance exceptions) |
| `attendance_exists` | the day has an attendance record already (`attendance_record`) |
| `not_submitted` | only a submitted day is corrected |
| `nothing_to_do` | the day already has this status; or no contact field changed |
| `changed` | `modified` is not the document's now: read it again |
| `leave_decided` | a draft that is no longer Open (decided, not submitted) |
| `leave_type_needed`, `leave_dates_needed`, `leave_dates_invalid`, `leave_approver_invalid` | as the person's own leave |
| `day_invalid`, `status_unknown` | no day, a future day; a status outside the four |
| `field_not_allowed`, `too_long` | a field outside the seven; a value over its length |
| `reason_needed`, `reason_too_long` | the reason under 5 or over 1,000 characters |
| `refused` | Frappe HR's own rule refused the save (overlap, balance, blocked days, ...), its sentence kept |
| `payroll_done` | a submitted Salary Slip of the employee covers the day (or a day of the leave): not changed here; the pay is put right in the next payroll (Q9; a draft slip does not block, Q14) |
| `status_changed` | Frappe HR saved the day with another status than asked (for example On Leave): nothing is changed |
| `hr_invalid` | the request cannot be read |

## Face attendance

Face attendance is always on (owner, 1 December 2026, after the legal opinion): there is no server-wide switch, and
the refusal `face_off` ("Face attendance is switched off on this site.") is no longer sent; an app may keep handling
it. Without a face engine, face checks answer `engine_off`.

**Every face refusal carries a `code` (P135)**, at the top of the answer beside the sentence, as the own check-in
does. The codes are listed at the end of this page ("Face refusal codes"). A refusal by the hourly limit is Frappe's
429 with the code `limit_reached`; the limits are admin settings (Field Face Settings).

### `face_enrol` (POST)

Takes `employee`, `photos` (a list of photographs, several angles: **at least 3 and at most 10**, the 3 being the
site's `minimum_angles`, `custom_hr_face` -> `thresholds`, default 3, 1 to 10; an empty list or more than 10 is
refused with `photos_invalid`, fewer than `minimum_angles` faces read with `angles_missing`; with `straight_on`
the 3 to 10 frames become one template, so the app's 3 to 5 frames are within it) and `consent`: `accepted: true`,
`identity_checked: true`, `agreement_version`, `language` (each at most 40 characters). The consent is the worker's
acceptance of the agreement; face attendance is part of the employment contract and there is no withdrawal by the
worker (owner, 30 November 2026).

Since P135, from the phone: `points` (a list as long as `photos`; each the five points the phone aligned that photo on,
as in "The phone's alignment points" below, or null) and `straight_on` (true for the phone's five straight-on frames:
the registration is then one template, the unit-length mean of the frames, as the phone makes it). Send the images
and the live step's result (`live_step`); the server computes every template itself from the images and runs its own
live-face check. Numbers the phone computed are never sent or stored.

Who (P159; owner, 1 December 2026): the **HR Exec of the worker's project**, the **HR Head** or the admin; a worker
whose first team waits for approval is registered at that team's site; one with no team and none asked for by the
HR Head or the admin only. Never a supervisor or engineer as such (they mark attendance), never a project manager at
any site, whatever other roles they hold (403, `not_allowed`: "Only the HR Exec of the worker’s project, the HR Head
or the admin registers a face."). **Nobody registers their own face**, HR and the admin included (the MD, 1 December
2026: "You cannot register your own face. HR registers it.", 403, `not_allowed`; HR registers staff faces at the
office). The project manager of the worker's site confirms every registration (`face_registration_decide`).

Answers `employee`, `angles`, `consent` (the consent record), `live_step_passed`, `look_alike_override`,
`awaiting_confirmation` and `kind`: `first`, `second`, `look_alike`, `reregistration` or `after_deletion`.

Optional (P157, owner 1 December 2026): `request_id` (see "Request IDs and revisions"). A resend with the same ID
after a lost answer registers nothing again and does not replace the consent just recorded: it answers the first
answer, with `request_id` and `repeated: true`. Without it the call works as before.

- **A worker whose face is registered** (with the current model) can be registered again only through a
  re-registration: an open request (`face_reregistration_request`) is needed, else `reregistration_not_open`. At
  least one photo of a failed pick the server checked is needed (`reregistration_needs_photo`), and the new face must
  reach the match line against those photos (`not_same_person` otherwise). It waits for the **project manager** of
  the worker's site (`face_registration_decide`); the old face stays in use until then. Registering again while it
  waits replaces it as the same re-registration, with the same checks.
- **A worker whose face was deleted** (they left, or before P159 a wrong face was removed): only the HR Exec of the
  worker's project, the HR Head or the admin register again, after HR's identity check in person
  (`hr_identity_check_needed` otherwise), and the registration waits for the project
  manager.
- **The look-alike override** (a twin) of a worker with a face in use waits for the project manager (since
  1 December 2026 not an HR manager).
- **A first registration waits for the project manager** (owner, 1 December 2026; until then it was used at once):
  `awaiting_confirmation: true`, `kind: first`. Nothing of it is matched or sent to the phones until it is
  confirmed, so the worker counts as not registered. Registering again while it waits replaces it, still as a first
  registration. A first registration of a look-alike is a `first` too.
- Again after the face model changed, for a worker with a face in use: the templates are used at once and the
  phones get them at their next download, as before.

The photographs are not kept. Refused when a photograph looks like a photo of a photo or a screen (`not_live`),
when the face is already registered as another employee (`duplicate_face`; only HR and the admin
are told which one), and when it is a face found wrong before (`face_blocked`, under every name; nobody is told
whose).

### `face_identify` (POST)

Takes `site`, `photo` (`shift` is still accepted and no longer needed), and since P135 optionally `employee`,
`attempt_id` and `points` (the five points the phone aligned on; the answer's `alignment` says whether the server
used them: `phone` or `server`), and since P155 `session_attempts` (with `employee`; see below). Who: a supervisor or engineer at the site; on a test site with `hr_may_capture`, HR too
(identification only; `face_capture` stays with supervisors and engineers). The photograph is compared with every
active employee deployed on any site of the site's project; the answer names only workers the caller may record (HR
on a trial site: all). Matching uses the registration's templates and the self-update templates.

Answers `decision` (`match`, `uncertain` or `none`), `employee` (on a match), `candidates[]` (`employee`,
`employee_name`, `score`), `note` (when the live-face check or another team changed the decision), `deployed`,
`not_enrolled` and `needs_re_enrolment` (counts among those workers). On a trial site (`test_crowd` or
`hr_may_capture`) also `live` (0 to 1, the chance of a live face), and with `test_crowd` a `crowd` object (`size`,
`closest`, `index`, `wins`: a synthetic stranger came out on top). A match here records nothing and so clears no
failed attempts; only a recognition that is recorded does (a synced capture, or a `face_capture` the server matched).

**With `employee`** (the supervisor picked that worker after the face was not recognised, online): the photo is
also checked against that worker by the SOP's table, and the answer adds:

- `pick`: `employee`, `outcome` (`match`, `resembles`, `no_match` or `other_worker`), `accepted` (true for `match`
  and `resembles`), `to_project_manager`, `hr_told`, `score`. `resembles` and `no_match` count as a failed attempt;
  every pick counts towards the pick block. When accepted, the app records the worker with `save_capture`
  (`chosen_by: "picked"`, `score`); otherwise it sends the capture to the project manager (`face_capture`).
- `standing`: where the worker stands (see "Standing" at the end of this page): the failed attempts, when the next
  one counts, whether re-registration is open.

Refused before the photo is read with `pick_blocked` (picking that worker is blocked until re-registration); the
answer carries `standing` too. (`mark_by_hand`, "too many failed checks of that worker in a row", is no longer sent
here since 1 December 2026: a pick is always opened by its capture session, below.)

**Picking a name is part of the hand-marking allowance (P155; owner, 1 December 2026), wherever face attendance is
on:** a pick needs `session_attempts`, the failed checks of its capture session (see `save_capture`, "A
capture session"); without enough of them it is refused, before the photo is read, with `mark_by_hand_not_open`
(`session_failed_checks`, `failed_checks_needed`). Then the pick goes on as above (`pick_blocked` still applies) and
is recorded with `save_capture` (`chosen_by: "picked"` and the same `session_attempts`), which counts it as a hand
mark. A check **without** `employee` that recognises nobody the person records is kept, by its `attempt_id`, as a
failed face check of the session. The hourly limit (`limit_reached`) never opens marking by hand. `not_your_worker`
when the caller may not record that worker. `attempt_id` (16 to 80 of `A-Z a-z 0-9 _ -`) makes a resent check count
once.

### `face_sites` (GET)

The sites the person may use for faces: all enabled sites for HR and the admin, otherwise the
person's own. Answers `sites[]` (`name`, `site_name`, `project`), `match` (the threshold), `hr_may_capture`, and
`test_crowd` (its credit line, or null when off).

### `face_people` (GET)

Takes `site`. Who: the HR Head, the admin and (P159) the project's HR Exec see every worker deployed on the site's
project; a member of the site (supervisor, engineer, approver) sees only the workers of their team, or of their site
for an approver; `may_enrol` is true only where they may register the face (P159: the site's HR Exec, the HR Head or
the admin; never a supervisor, engineer or project manager). Answers `workers[]` (`employee`, `employee_name`,
`designation`, `site`, `face`: `enrolled`, `enrol again`, `awaiting confirmation` or `not enrolled`,
`awaiting_confirmation`, `may_enrol`, since P135 `face_state`, the phone's three states: `registered`, `waiting` (a
registration waits for its confirmation) or `none`, and since P159 `face_event` (`replaced` when a confirmed
re-registration replaced the face, else null) with `face_event_at`). Since P159 also `removed[]`: the workers of the
project whose face was removed in the last 30 days because they left (`employee`, `employee_name`, `site`,
`face_state` `none`, `face_event` `removed`, `code` `employment_ended`, `face_event_at`), for the same people who see
them. No reason text beyond the code. This is the phone's employee list, per site.

Since P285 (16 December 2026) the registrars (the admin, the HR Head, the project's HR Exec) also get the project's
**staff members** in `workers[]` (enabled Supervisor, Verifier, HR Exec and Approver members of its enabled sites with
an active Employee), with the same fields plus `staff: true`, and `site` the site where they serve. The person asking
is never listed. `may_enrol` for a staff member follows `face_enrol`'s own rule (never their own face, never by a
project manager, an HR person's face by the HR Head or the admin only). A staff member who is also a deployed worker
is listed once, as a worker. Older apps ignore `staff` and show them as workers.

### `face_registrations_pending` (GET)

Takes `site` (optional). Who: the project manager (approver) of the workers' sites: each sees the registrations of
the workers of their sites, of every kind (owner, 1 December 2026: an HR manager no longer sees or decides them; a
worker without a site is listed for nobody). Answers
`registrations[]`: `employee`, `employee_name`, `site` and, since P290, `site_label` (the site's name, null when it
is gone), `registered_by`, `registered_at`, `look_alike` (true for
the look-alike override), `replaces_a_face` (true when templates are in use today), `may_decide` (false for the
person's own registration), and since P135 `kind` (`first` since 1 December 2026, `second`, `look_alike`,
`reregistration`, `after_deletion`, and since P159 `model_change`: registered again after the face model changed,
when the server could not confirm it is the same person as the confirmed old face),
`requested_by` and `request_reason` (a re-registration's request), `failed_photos_score` (the new face against the
failed photos), and `version` (the waiting registration's time, to send back with the decision). Since 10 December
2026 (NP-8, NM-1) also `registered_by_name`, `requested_by_name` (full names, as `entry`'s `captured_by_name`) and
`registered_by_role_word`, `requested_by_role_word` (the role word at the registration's site, as `entry`'s
`captured_by_role_word`). No templates, no photographs.

### `face_registration_decide` (POST)

Takes `employee`, `decision` (`Confirm` or `Reject`) and `reason` (needed for `Reject`; at most 500 characters),
and, optional (owner, 1 December 2026): `version` from `face_registrations_pending`, so a registration that changed
since it was opened is not decided (`changed`, 417), and `request_id`, so a repeat gets the first answer.
Who: only the project manager (approver) of the worker's site, as a member of its list (P159: never the admin), for every kind (`first`, `second`, `look_alike`,
`reregistration`, `after_deletion`; owner, 1 December 2026: confirming is an approval, the project manager's job),
never the person who registered the face nor the one who asked for the re-registration nor the worker
(`not_allowed`). One exception (P290, owner 17 December 2026): the **first** registration of a site's **only** project
manager is decided by the HR Head (HR Manager), with the whole presence gate and no check-in exemption; it is listed
for them in `face_registrations_pending`. Any other worker or kind, or a second project manager on the site: no. A worker without a site is refused with `worker_has_no_site` ("This worker has no site, so no project
manager can confirm the face. Assign the worker to a site first."): nobody else decides in their place. `Confirm` puts the new templates in use, removes the old face's self-update templates and
starts the worker's failed attempts and picks afresh; `Reject` deletes them (a look-alike with no earlier face keeps
no record, and its consent is ended). The request of a re-registration is closed as approved or rejected. Answers
`employee`, `decision`, `record_removed`. The person who registered it is told.
**Check in first (P172) and P290 (owner, 17 December 2026):** like every approval it needs the day's check-in
(`no_check_in`), except for a **first** registration while the person deciding has an active employee record and no
confirmed face of their own (a new site's project manager could otherwise confirm nobody). No exemption for a first
registration registered as a look-alike of another employee (P125), nor for a decider whose own face was deleted as
a wrong face or a registration of whose own face (of any kind, on any of their Employee records) was rejected; only
the person who may decide the registration is ever exempt. The key phone, the signed
decision and the other presence rules (`phone_only`, `away_today`, `key_suspended`, `signature_*`) always apply.
Since P290 a decided first registration records its state, the decider and the time for `face_registrations_list`.

### `face_registrations_list` (GET)

P290 (owner, 17 December 2026). Takes `start` (default 0) and `limit` (1 to 50, default 20); out of range:
`paging_invalid`. Who: HR only (HR Manager, HR User; anyone else `not_allowed`, 403): the HR Head (HR Manager) every
site's, an HR Exec the sites of their projects. Answers `registrations[]`, every **first** face registration made
since P290, newest first: `employee`, `employee_name`, `site` (the worker's site when registered, its ID) and
`site_label` (that site's name, null when the site is gone), `registered_at`,
`registered_by` with `registered_by_name` and `registered_by_role_word`, `closest_other_score` (the new face's highest
score against any other person's confirmed face, four places; null when there was none; never whose face),
`state` (`waiting`, `confirmed`, `rejected`, or `stopped`: it waited and its consent ended, registered again or the
person left), and `decided_by` with `decided_by_name`, `decided_by_role_word`, and `decided_at` (null while it
waits); and `more` (true when rows follow this page). No templates, no photographs.

### `face_agreement` (GET)

Takes nothing; any signed-in person. Answers the agreement the registration
screen shows: `version` (the site configuration's `custom_hr_face.agreement.version`, else the draft version of
`docs/sop/face-attendance-agreement.md`), `default_language` (`English`, which governs), `languages[]` and `texts`
(language to text, from `custom_hr_face.agreement.texts`; empty until the deployment sets them). The app sends
the `version` and the language shown back in `face_enrol`'s `consent`.

### `face_withdraw` (POST)

**Always refused since P159** (owner, 1 December 2026: "there's no removing a face. It happens only upon
resignation or termination"): 403 with the code `no_manual_removal` for everyone, HR and the admin included. Takes
`employee`, `reason` and `remarks` as before, so an older app gets a clear refusal. **Not additive** for an app that
removed faces. A face is removed by itself when the employee's status becomes **Left** (the consent is ended with the
code `employment_ended`, and the phones delete it at their next face download; `face_people` lists it in `removed[]`);
Inactive or Suspended keep it. A wrong face is put right by re-registration: when the project manager confirms it,
the new face replaces the earlier one (`face_registration_decide`). Faces blocked before stay blocked.

### `face_capture` (POST)

A team photograph sent without choosing the worker. Takes `payload`: `site`, `shift`, `capture_id`, `photo`,
`latitude`, `longitude`, `accuracy_m`, `gps_captured_at`, the offline fields when offline, and `mock_location`
(as for `save_capture`: a made-up location is refused with the code `mock_location` and the note, P136).

Answers the capture: `name`, `state`, `decision`, `employee`, `entry`, `note`.

- `Matched`: recognised, recorded and submitted in the supervisor's name; `entry` names the attendance entry.
- `Needs review`: waits for the site's approvers; `note` says why when there is a reason.

A retry with the same `capture_id` answers the same capture.

### `face_queue_pending` and `face_queue_mine` (any)

Both take `site`. `face_queue_pending` (approvers) answers the captures that need review; `face_queue_mine` answers
the person's own captures of the last three days. Oldest first, at most 200.

Each: `name`, `state` (`Needs review`, `Matched`, `Resolved` or `Rejected`), `site`, `shift`, `attendance_date`,
`captured_by`, `captured_at`, `captured_offline`, `accuracy_m`, `has_photo` (since 11 December 2026, P217: true
while the capture keeps its photo; the file address `photo` is no longer sent, see `face_queue_photo`), `decision`,
`candidates[]`, `note`, `employee`, `entry`, `remarks`, and since 1 December 2026 `suggested_employee` and
`suggested_employee_name` (the worker the server's own face match found; null when it found none) and `can_approve`
(true when there is a suggestion and the capture waits), and since 2 December 2026 `captured_by_name` (3.5: the full
name of `captured_by`, or null; never a user ID or mail address). `face_queue_mine` never names the suggestion (null,
false): the supervisor may not record that worker.

### `face_queue_photo` (GET; P217, S10; owner, 11 December 2026)

The capture's photo is not a Frappe File (review B2): it lies in the site's private folder `face-queue/` under a random
name (`fq-<32 hex>.jpg|png|webp`), which no route serves, so there is no address to open and no File record, timeline
attachment or `file_url` to list; the capture's hidden `photo` field keeps only that name, at a level no role reads.
Photos of captures made before are moved there by the patch `face_queue_photos_private` (their File records and
Attachment comments are deleted). The photos are not in `bench backup --with-files`; they live only while the capture
waits. A photo no capture names (a save stopped before its commit) is deleted by the daily purge once a day old.

Takes `name`. Answers the waiting capture's photo itself (its own type by its first bytes, `image/jpeg`, `image/png` or
`image/webp`; anything else `no_photo`; inline, `Cache-Control: no-store, private`,
`X-Content-Type-Options: nosniff`): a direct stream over the app's own session, never a file address or a signed
link (O11). The app keeps it in memory only. Only on the key phone (`phone_only`), while approving on the phone is on
(`face_approve_on_phone`; `approve_off`), for the site's project manager who did not take it, while it is `Needs
review` (`not_allowed`, also for a capture that does not exist), and while its copy is kept (`no_photo`); at most
`queue_photo_per_hour` an hour per person (120, 10 to 600; `limit_reached`). Each view is written as a comment on the
capture and in the Access Log, and lets that person approve it: while approving on the phone is on, `face_queue_resolve`
refuses `photo_not_seen` (403) to
a project manager who has not opened the photo (O10).

### `face_queue_resolve` and `face_queue_reject` (POST)

**The project manager approves the server's suggestion, or rejects the capture** (owner, 1 December 2026): never
another worker by name. `face_queue_resolve` takes `name`, and optionally `employee` (when sent, it must be the
suggested worker: otherwise 403, `not_suggested`; and since 11 December 2026 only after the approver opened the
photograph with `face_queue_photo` while approving on the phone is on: otherwise 403, `photo_not_seen`), `work_mode`, `asset`, `remarks`; it records and submits the
attendance for the suggested worker, as the server's match (`face_chosen_by: matched`), under the same rules as
`save_capture` and `submit`. A capture without a suggestion is refused with `no_suggestion` (417): reject it.
While the admin setting `face_approve_on_phone` is `no` (the default; MDD-3b, 10 December 2026), a face capture can only be
rejected (approvals happen only on the key phone): every approval, from any device, a computer and a QR sign-in included,
is refused with `approve_off` (403) before the verify guard (so no phone request is opened) and before the capture is read: nothing is kept,
so the same `request_id` can be sent again after the setting is switched on. A rejection always works.
`face_queue_reject` takes `name` and `reason` (needed); it opens an attendance exception for HR and the admin (P156,
`exception` in the answer) and tells the supervisor to mark the worker again, under the hand-marking rules.

Who: an approver of the site; never the person who took the capture, and nobody for their own attendance. A capture
already decided is refused.

Both answer the capture as `face_capture` does (with `suggested_employee`), with the state `Resolved` or
`Rejected`; `face_queue_reject` adds `exception`.

## What happened to my request

### `request_status` (GET)

Takes `request_id` (for `save_capture`, `face_capture` and `upload_photo`, the `capture_id` or `client_id` they are
kept under; an own check-in's or a capture's entry is also found by its `request_id`). For the signed-in person's own
IDs only. Every write in "Every write, once" is covered. Answers `request_id`, `received` (true when the server has
the ID), `state` (`done`, `in_progress` when the call is written down but its answer is not there yet, or
`not_received`; a call written down without its answer for longer than 10 minutes was abandoned: it answers
`not_received`, and the resend with the same ID removes the row and carries the call out, RS-1, 10 December 2026), `keep_days` (how long the server keeps IDs) and `found[]`:

- `what: "call"`: a call carried out with this ID: `method`, `at`, `entry`, `answer` (what the call answered), and
  `state_now` (the entry's state now);
- `what: "record"`: the entry this ID made (`self_check_in`, `save_capture`): `entry`, `at`, `state_now`,
  `revision`, and `notices` (how many notices were written about it; a number, not their text or receivers).

An ID that belongs to someone else, an ID that never arrived and an ID whose call was refused (a refusal keeps
nothing) all answer `received: false`, `state: "not_received"` and an empty `found`: **send the same call again with
the same ID.** It is then carried out once, refused again, or (if the first call was still running when you asked)
answered the first answer or `in_progress`. An ID older than `keep_days` is forgotten and answers the same.
Without an ID, or with one that is not an ID, the call is refused (`request_id_needed`, `request_id_invalid`).

## On-phone (offline) face attendance (P135)

The phone recognises the worker itself, offline, with the same model, the same photo preparation and the same match
line as the server; the server checks every capture again when it is synced. Address:
`/api/method/erpnext_drive_integrations.custom_hr.face_api.<name>`. Only attested phones of people whose role
needs the face part get face data. The rules are in the [module README](README.md); the numbers are admin
settings, given to the phone in every answer as `limits`.

**The photo preparation** is the server's (`face_auraface.py`): the photo as sent, decoded and re-encoded the way
`decode_photo` does (EXIF turned upright, RGB, at most 1280 pixels on the long side, JPEG quality 82), YuNet's one
face (confidence 0.8, at least 80 pixels), lined up to the ArcFace layout from its five points (112 x 112), AuraFace's
512 numbers, compared by cosine similarity, a worker's score being the best of their templates. Send the server the
exact photo the phone matched on.

**The phone's alignment points.** The phone lines faces up on MediaPipe's points, the server on YuNet's; for the
same face the two templates differ (cosine median 0.950 on 3,336 synthetic people), enough to make a re-check near
the line disagree. So send, with each synced capture (`points`), each online check (`face_identify`'s `points`) and
each registration photo, the five points the phone aligned on: `[[x, y] x 5]`, in the pixels of the photo as sent
(after its EXIF orientation), in this order: the eye centre on the picture's left (MediaPipe 33/133), the other eye
centre (362/263), the nose tip (1), the mouth corner on the left (61), the one on the right (291). The server scales
them to the photo it reads, still finds the face with YuNet, and lines it up on the phone's points only when all five
lie inside that face's box (of a sane size, inside the photo) and form an upright face; otherwise on its own. The
answer and the capture record say which (`alignment`). The decision is always the server's own reading, never the
phone's score.

**One match line.** `limits` in every answer to a phone (status, register, download, sync) carries the server's
`match_line` (0.45 by default, the owner's decision of 1 December 2026), `match_margin`, `resembles_floor`,
`live_ok` and `live_floor`. The phone uses these, never its own built-in values. The margin is measured over the next
worker **and** over the 3,336 synthetic strangers (`strangers.bin` on the phone; the same people on the server).

### What every answer to a phone carries

- `phone_state`: `face_part` (true: keep the face part), `wipe` (true: delete the face numbers, waiting photos and
  entries now; the role ended or the phone was removed), `wipe_reason` (TM-S6, 6 December 2026: `phone_removed`,
  `role_ended`, or null when nothing is wiped), `stop_marking_after_days`, `wipe_after_days` (count from the
  last answer the phone received; despite its name the phone then **hides and locks**, it does not wipe: no wipe for days alone (owner, 6 December 2026, after the MD's N31(b)): the phone hides and locks the face numbers and waiting photos until it is in contact again; a wipe happens only when the server says `wipe` (the role ended, the phone removed), at sign-out, deactivation or a key erase), `server_now`, `last_contact`, and since P158 `server_now_utc`, `time_zone` and
  `data_epoch`, as `bootstrap` answers them, and since P141 `settings_version` (a different number than the one the
  app holds: read `bootstrap`'s `settings` again).
- `limits`: `match_line`, `match_margin`, `resembles_floor`, `live_ok`, `live_floor`, `reregistration_attempts`,
  `reregistration_days`, `reregistration_min_hours`, `attempt_window_minutes`, `picks_before_block`,
  `failed_checks_mark_by_hand` (failed checks **in a row of a capture session** since P155),
  `hand_marks_before_reregistration` (P155; within `face_count_window_days`),
  `days_without_sync_stop`, `days_without_contact_wipe`, `capture_per_hour`, `identify_per_hour`, and since P310
  `face_count_window_days` (the rolling days hand marks are counted over; 7 by default).
  `failed_checks_minutes` is gone (P155: no minutes window).

`device_id` in every call is the app's own install identifier (16 to 80 of `A-Z a-z 0-9 _ -`), the same for the
life of the installation.

### `face_phone_challenge` (POST)

Takes `device_id`. Who: a person whose role needs the face part (HR, the admin, a supervisor
or engineer of an enabled site; not a project manager, since 1 December 2026). Answers `challenge` (Base64 of 32 random bytes) and
`expires_in_s` (600). Use it once, as the attestation challenge of a new key pair in the phone's hardware keystore:
an **EC P-256 key with `PURPOSE_AGREE_KEY`** (recommended) or an **RSA key of 2048 bits or more with
`PURPOSE_DECRYPT`, OAEP padding and the SHA-256 digest**.

### `face_phone_register` (POST)

Takes `device_id` and `chain` (the key's certificate chain from the keystore, leaf first, each certificate Base64
DER; at most 10). The server checks it with `attestation.verify` (Google's roots, a locked bootloader, verified boot,
our package and signing certificate, the revocation list, the challenge) and that the key can open what the server
seals to it. Answers `phone` (the record), `phone_state`, `limits`. Refused with `phone_not_attested` (the answer
also has `attestation_code`, the reason from the attestation check, for example `device_unlocked`),
`phone_key_unsupported` (the key cannot receive face data), `challenge_expired`, or `attestation_not_configured`
(the site lacks the app's package and signing digest), `attestation_list_stale` (Google's revocation list is missing
or older than `attestation_list_max_days`; the admin is alerted), or `phone_revoked` (HR removed this person's phone,
or a phone with this key, and has not lifted it). A refused phone is recorded and gets no face data.
**`marks_final: true`** beside the code (TM-W1, 10 December 2026; also on `face_sync`, `face_phone_challenge` and
`face_download`'s refusals of the phone): the team marks this phone keeps will never be accepted from it, so the app
tells the supervisor at once to mark another way. Only `phone_not_attested` with an `attestation_code` no phone can
turn around carries it: `device_unlocked`, `boot_state`, `root_of_trust_missing`, `security_level`, `revoked`. Without it they may still go later: `phone_revoked` (HR can lift
it), `face_part_not_granted` (the role can come back), `phone_not_registered`, `phone_key_unsupported`,
`attestation_list_stale`, a busy server, and `phone_not_attested` for `not_yet_valid`, `expired`, `patch_level`,
`untrusted_root`, `package_mismatch`, `signature_mismatch`, `challenge_mismatch` (a clock, an update or the site's
settings mend them). Register again
with a new challenge at any time (a new key replaces the old one).

**Test site only (P144 load test):** while the site's stand-in is on (until a set time, at most 8 hours ahead), a
made-up account of the seed's domain may send one self-signed certificate instead of Google's chain. The answer then
has `attestation_code: test_stand_in`, the phone's record says so, and its face download holds made-up workers only.
When the stand-in ends, such a phone is answered `phone_revoked` and wipes. A real person, or any site but a marked
test copy, always gets the real check. The app never needs this.

### `my_pay_details` (GET, `erpnext_drive_integrations.custom_hr.pay_privacy.my_pay_details`)

The signed-in person's own salary package and bank details, read-only, for My HR (owner, decision 26: a person still
sees their own; the Employee form shows these fields to the HR Head and the admin only). Answers `employees`: one
item per Employee record of the person, with `employee`, `employee_name`, `salary_currency`, `ctc`, `salary_mode`,
`bank_name`, `bank_ac_no` and `iban`. Never anyone else's; refused for a visitor who is not signed in.

### `face_phone_status` (GET)

Takes `device_id`. Answers `phone_state` and `limits`, so a phone always
learns that it must wipe. Call it at every contact (start of the shift, whenever there is signal, end of the shift).

### `face_download` (POST)

A POST because the last page records the version delivered on the phone's record.

Takes `device_id`, `since` (the version the phone holds; none or 0 for everything), and for the next pages `after`
(the previous answer's `next`) and `version` (the first page's `version`). Answers `phone_state`, `limits`,
`version`, `full` (true: the pages together are everything; drop any worker not in them), `next` (null on the last
page), `model_id`, `workers` and `deletions` (counts on this page) and `envelope` (null when the phone must wipe).
A phone that is not attested or whose role ended gets no envelope.

**Only the faces of the person's own sites** (owner, 1 December 2026; P159): a supervisor's, an engineer's (a team
lead's too) or an HR Exec's phone gets the workers in a team at the sites (and their projects) where that person
works; the HR Head's and the admin's get every registered face. When that set changes (a site added or removed, a
worker moved to another site), the next download is `full`, so the phone drops every face no longer in it; until
then an incremental download sends only the changes inside the set, and lists a changed worker outside it in
`deletions`. The phone's record keeps a mark of the set delivered (`face_scope`).

**The envelope** (`format` `custom_hr.face-download.v1`; every binary value standard Base64 with padding):

| Field | Meaning |
|---|---|
| `alg` | `ECDH-ES-P256+HKDF-SHA256+A256GCM` for an EC key, `RSA-OAEP-256+A256GCM` for an RSA key |
| `ephemeral_public_key` | EC only: the server's one-time P-256 public key, X.509 SubjectPublicKeyInfo DER |
| `wrapped_key` | RSA only: the 32-byte content key, RSA-OAEP with SHA-256 as the OAEP digest and **MGF1 with SHA-1** |
| `nonce` | 12 random bytes |
| `aad` | the additional data; pass these exact bytes to the decryption |
| `ciphertext` | AES-256-GCM of the content, followed by the 16-byte tag |

To open it on the phone:

- **EC:** `KeyAgreement.getInstance("ECDH", "AndroidKeyStore")` with the attested private key and
  `ephemeral_public_key` (`KeyFactory.getInstance("EC")` with `X509EncodedKeySpec`) gives the 32-byte shared secret;
  the content key is HKDF-SHA256 of it with no salt (32 zero bytes, RFC 5869), the info
  `custom_hr face download v1` (ASCII) and a length of 32.
- **RSA:** `Cipher.getInstance("RSA/ECB/OAEPPadding")` with
  `OAEPParameterSpec("SHA-256", "MGF1", MGF1ParameterSpec.SHA1, PSource.PSpecified.DEFAULT)` unwraps the content key.
  MGF1-SHA-1 is what Android's keystore supports on every version.
- Then `Cipher.getInstance("AES/GCM/NoPadding")`, `GCMParameterSpec(128, nonce)`, `updateAAD(aad)`, and
  `doFinal(ciphertext)` gives the content, UTF-8 JSON.

**The content:** `version`, `since`, `full`, `model_id`, `deletions[]` (employees to delete first; first page
only), `workers[]` (`employee`, `employee_name`, `registration[]` and `adaptive[]`: each template Base64 of 512
little-endian float32 numbers, 2,048 bytes), `standing[]` (first page only; see "Standing"), `after`, `next`. Match
against `registration` and `adaptive` together. Keep the content only inside the phone's encrypted store. After the
last page, keep `version` and send it as `since` next time. A `since` older than the server keeps (180 days) gives
`full` again.

### `own_face` (GET)

P349 (the owner and the MD, 19 and 21 December 2026): the caller's own confirmed registered face, for the phone's
"Looks like you" hint at their own check-in. The phone keeps it sealed with its data key in its no-backup folder; the
hint never refuses, delays or changes a check-in, and the server's own match stays the only decision.

Takes `version` (the version the phone holds, optional) and `consent_version` (bootstrap's `own_face.consent_version`,
the sentence the person answered yes to). **No employee or user argument:** the person is always the caller (the Employee
whose `user_id` is the session's user, and only when that link counts: #391's stamp, `hr_writes.link_counts`), so
another person's face can never be asked for.

Answered only to the phone app's own sign-in: our native app's checked token whose sign-in device is `phone`, and no
send-only token. A Desk or browser session, a tablet, a QR or Apple sign-in, an API key or another OAuth client is
refused with 403 and `phone_app_only`, so face templates never reach a computer. Other refusals: `own_face_off` (403,
the owner's switch is no), `consent_changed` (417, `consent_version` is not the current sentence's), `limit_reached`
(30 an hour per person). Headers `Cache-Control: no-store, private` and `X-Content-Type-Options: nosniff`.

| Case | Answer |
|:--|:--|
| no Employee, no confirmed registration (one waiting for the project manager counts as none), a blocked face, or none for the current model | `{user, registered: false, wipe_after_days, server_now_utc}`: the phone deletes its copy |
| `version` is the current one | `{user, registered: true, unchanged: true, version, wipe_after_days, server_now_utc}` |
| otherwise | `{user, employee, registered: true, version, model_id, templates, match_line, wipe_after_days, server_now_utc}` |

`templates`: at most 20, registration first, then the self-update ones, each Base64 of 512 little-endian float32 (as in
the face download). `version`: 16 hex characters of the SHA-256 of the model, the match line and the templates, so a re-registration, a
self-update or a changed match line gives a new one. `match_line` is Field Face Settings' (phone and server); `wipe_after_days` is
`days_without_contact_wipe`. One log line per answer that carries a face (who and the version, never the numbers).
`model_id`: the model the templates were made with, always the server's current one: after a model change a person is
`registered: false` until registered again. The phone compares it with its own model: when they differ it keeps nothing,
silently, and asks no more for a face until the app has another model, the consent sentence changed or the person signed
in anew. A copy it still holds is deleted with the yes, and the card asks once more.

### `face_sync` (POST)

Takes `device_id`, `captures` (at most 20), `attempts` (at most 500), `request_id` (the whole sync is carried out
once per ID) and `complete` (default true; send false on every batch but the last of a sync, so the server knows
when everything the phone held has arrived). Who: the phone's person, on an attested phone that still has the face
part. Every capture and attempt must be of a worker the person may record (their own team or the team they verify),
else it is refused with `not_your_worker` and nothing of it is counted or answered. Rate-limited per hour
(`capture_per_hour`, calls), and the captures synced in the last hour may not pass `capture_per_hour`: the rest are
answered `limit_reached` and sent again later.

Each capture: `capture_id` (kept across retries: a capture sent again answers the first result with `repeated`),
`site`, `shift`, `photo` (the frame the phone matched on, as in `save_capture`), `latitude`, `longitude`,
`accuracy_m`, `gps_captured_at`, `device_captured_at`, `clock_offset_s` (server minus phone, as in offline team
captures), `offline` (default true), `live_step` (optional), and `phone`:

| `phone` field | Meaning |
|---|---|
| `recognised` | the worker the phone recognised (alone: the attendance is for this worker) |
| `score` | the phone's score of that worker |
| `picked` | the worker the supervisor picked (the attendance is for this worker) |
| `picked_score` | the phone's score of the photo against the picked worker |
| `by_hand` | the worker marked by hand (after `failed_checks_mark_by_hand` failed checks in a row of the capture session; the server checks them through the capture's `session_attempts` and refuses it otherwise with `mark_by_hand_not_open`, and a picked name too) |
| `live` | the phone's live-face reading, if any |
| `model_id` | the model the phone used |

Beside `phone`, a capture carries `points`: the five points the phone aligned on (see "The phone's alignment points").

Each attempt (a failed face check the phone made offline, for the worker the supervisor then picked or marked by
hand): `attempt_id`, `employee`, `device_at`, `clock_offset_s`. It counts towards "mark by hand" only, never
towards re-registration (it has no photo the server checked), and must lie after the phone's last complete sync
(`attempt_too_old`). A time in a capture that is no time refuses that capture with `capture_invalid`.

Answers `captures[]` (`capture_id`, `name`, `result`, `state`, `entry`, `employee`, `reason`, and for `refused` a
`code` and `message`), `attempts[]` (`attempt_id`, `result`: `counted`, `already counted` or `refused` with a
`code`), `standing[]` for every worker the sync touched, `version` (the face data version now: download when it is
above the phone's), `phone_state`, `limits`.

**The server's re-check runs in the background (P158 point 6(b), 1 December 2026).** A capture the sync accepted
answers `state` **`Checking`** (and `result` empty) at once; the server reads its photo afterwards, with the same
model and rules, and the capture becomes `Matched` (recorded and submitted in the supervisor's name; `result`
`agrees`) or `Needs review` (in the project manager's face queue; `result` `agrees`, `disagrees` or `by_hand`, with
its `reason`). Ask `face_capture_states` for the outcome, or send the capture again (it answers its current state
with `repeated`). The check is judged by the face settings in force when the capture arrived; it is tried
`recheck_tries` times (Field Face Settings), a lost or failed try again after `recheck_stale_minutes`. `standing[]` in the sync's answer counts what the sync itself counted (failed checks, hand marks);
a pick's count follows the re-check, and `face_capture_states` answers the worker's standing then. A capture refused
by a rule that needs no photo is still refused in the sync's answer.

`reason` of a capture in the project manager's queue: `server_disagrees`, `other_worker_recognised` (HR is told
too), `does_not_resemble`, `pick_blocked`, `marked_by_hand`, `older_than_a_day` (captures from 1 to
`days_without_sync_stop` + 1 days ago are accepted, never recorded alone), `no_clear_face`, `not_recorded` (the
attendance rules refused it, for example another supervisor's worker), and since 1 December 2026 `supervisor_removed`
(G4, below) and `server_check_failed` (the server's background re-check failed three times: nothing to approve, only
to reject, and the supervisor marks the worker again).

### `face_capture_states` (POST)

Takes `capture_ids` (a list, or a JSON list, of at most 100 capture IDs). Who: anyone signed in, for the captures
they took themselves. Answers `captures[]`: for each ID, the same fields as the sync's answer (`capture_id`, `name`,
`result`, `state`, `entry`, `employee`, `reason`), and once the re-check has decided, the worker's `standing` (only while the worker is still one the person may
record). POST only: asking may queue a lost re-check again. An ID
that is unknown or another person's answers `state` `unknown`. More than 100 IDs, or anything but a list of texts:
`capture_invalid`. Asking also queues again the person's own captures whose re-check was lost (still `Checking`
five minutes after their last change). Added 1 December 2026 (P158 point 6(b)).

**Marks of someone who no longer marks at the site (G4; owner, 1 December 2026)** are accepted, not refused: a
supervisor or engineer removed from the site (their row there switched off, or their phone's face part withdrawn
because their role no longer uses it, for example a project manager now). Their phone's last sync still sends its
captures (its offline attempts are refused with `face_part_not_granted` and count for nothing). A capture taken
before the removal (the phone's face part withdrawn, or the row switched off) and within the sync limit waits in the
project manager's queue with `reason` `supervisor_removed`, `captured_by` saying who made it, and the server's own
match as the only worker the project manager may approve. Nothing of it counts (no attempt, pick or hand mark). When
the project manager approves it, the entry is recorded in that person's name and marked `captured_by_removed`. A
capture taken after the removal is refused with `not_allowed`. A refused capture can carry any attendance
refusal code too (for example `outside_fence`, `not_a_site_shift`).

**Since P155 (at every site)**, a capture is also refused, alone, with
`phone_sync_too_old` when it was taken more than `days_without_sync_stop` days after the phone's previous complete
sync (or its registration): a phone that has not synced for that long marks nobody, by face or by hand; with
`face_not_registered` for a worker with no registered face; and with `mark_by_hand_not_open` for `by_hand` or
`picked` without the failed checks of its capture session: the capture carries `session_attempts`, the IDs of that
session's offline attempts (sent in this sync, before the captures are taken in, or an earlier one), measured to
the capture's time (see `save_capture`, "A capture session"). Each attempt may carry `site` (where it was made);
without it the worker's own site is taken. A mark by hand or by a picked name counts as a hand mark as online.

A capture with `mock_location` set (the phone marked the location as made up, P136) is refused with the code
`mock_location`: it is not stored, not recorded and counts towards nothing (attempts, picks, self-update); the site's
approvers and the admin (System Manager) get the team path's note, once per `capture_id`. The rest of the sync goes on.

### `face_reregistration_request` (POST)

Takes `employee`, `reason` (10 to 300 characters) and `request_id`. Who (5.9 on #225; owner, 2 December 2026):
- the worker's own team: their supervisor, the engineer assigned to that supervisor, or an engineer who leads the
  worker's team (P159, `led_sites`);
- a supervisor or engineer of **another team of the worker's department at the worker's site** (one whose member
  rows there name that department): accepted and **flagged** for the project manager (`other_team: true` in the
  answer and on the request; the project manager's notice says so), as their marks of such a worker are;
- never another department (`other_department`), never anyone without a supervisor or engineer row at the site
  (`not_your_worker`), never a project manager at any site (`not_allowed`, G1), and never HR or the admin as such
  (they register; they do not ask).
Refused with `reregistration_not_open` (the answer carries `standing`) until the rule of `reregistration_attempts`
failed attempts is met, or (P155) `hand_marks_before_reregistration` marks by hand (or by a picked name) of the
worker in a rolling 7 days. A re-registration still needs a photo of a failed attempt the server checked:
a hand mark's photo counts, once the server has compared it. Answers `request`, `state` (`Open`), `standing`, or `already_asked: true` with the open
request, and `other_team`. The project manager is told. Then register the worker again with `face_enrol` (with a connection); the
project manager approves it with `face_registration_decide`.

### `face_standing` (GET)

Takes `employee`. Who: the worker's supervisor or engineer, the site's project manager, the HR Exec of the worker's
site, the HR Head and the admin (P159: not every HR User). Answers the worker's standing.

### Standing

`employee`, `attempts` (counted attempts in the window), `attempts_needed`, `reregistration_open`, `next_counts_at`
and `next_counts_in_minutes` (when the next failed try counts as a new attempt: the app's "try again in about N
minutes"), `reregistration_earliest_at` (the earliest moment an attempt could open re-registration),
`first_attempt_at`, `picks`, `picks_limit`, `pick_blocked`, `failed_checks_recent`, `failed_checks_limit`,
`mark_by_hand`, `hand_marks`, `hand_marks_limit`, `reregistration_by_hand_marks`, `reregistration_requested`.

Since P155: `failed_checks_recent` is the worker's failed face checks **in a row** (those known to be of this
worker), since the latest of their last recorded recognition, last mark by hand (or by a picked name) and last
confirmed registration, with no time window; `mark_by_hand` is true when they reach `failed_checks_limit`. A mark by
hand or by a picked name is opened by its own capture session's failed checks (`session_attempts`) at every site
(owner, 1 December 2026: no per-site or server-wide switch), so these keys only inform. `hand_marks` are the marks by
hand (or by a picked name) in a rolling 7 days since the last confirmed registration; at `hand_marks_limit` they
open re-registration (`reregistration_by_hand_marks`, and `reregistration_open`).

### `face_phone_revoke` (POST)

Takes `name` (the phone record) and `reason` (3 to 300 characters). Who: the HR Head (HR Manager) or the admin
(System Manager, or Administrator); anyone else is refused (403, `not_allowed`). The phone wipes at its next contact. A phone that never makes contact again hides and locks its face data after `days_without_contact_wipe` (no wipe for days alone; owner, 6 December 2026).
The removal applies to the person and to the phone's attested key: neither registers again until it is lifted.

### `face_phone_lift` (POST)

Takes `name` (a removed phone) and `reason` (10 to 300 characters). Who: the HR Head (HR Manager) or the admin
(System Manager, or Administrator); anyone else is refused (403, `not_allowed`). Lifts the removal (kept in the record's version history), so the person and the key may
register again with a new challenge. Answers `phone`, `state`, `lifted`.

### `face_unblock` (POST)

Takes `name` (a Blocked Face) and `reason` (10 to 300 characters). Who: an HR manager. The face is no longer refused
(its templates are removed); who, when and why stay on the record; HR managers and the project manager of the
worker's site are told. Answers `name`, `state` (`Unblocked`).

### `face_addon_manifest` (GET) and `face_addon_file` (GET)

`face_addon_manifest` answers `files[]` (`name`, `kind`: `face`, `voice` or `notice` (a licence file), `version`,
`size`, `sha256`, `required`) and `face_part`: the face part's files for people whose role needs them (HR, the admin, supervisors
and engineers of an enabled site; not project managers) and, since P349, for anyone offered the own-face hint
(`own_face_hint` yes and an Employee record whose link counts: the public model files only, so that phone can read its own selfie), the voice
files and the notices for anyone signed in. The list comes from the publisher pins (`deployment/face-models.json`,
written into the folder by `tools/fetch_face_addon.py`): the face part is `auraface_glintr100.onnx`,
`face_landmarker.task`, `strangers.bin`, (optional) `ict468.bin`, and the
two MiniFASNet files the phone runs, built by us (#229): `MiniFASNetV2_float32.tflite` and
`MiniFASNetV1SE_float32.tflite` (kind `face`, required; their SHA-256 in the manifest), with `LICENSE.minifasnet`
as their notice. Since 2 December 2026 (owner, decision 18: ship our own build) the two `.onnx` MiniFASNet files are
no longer phone files: they stay on the server, whose own live check runs them; the
voice is `kokoro_q8.onnx`, `af_heart.bin`, (optional) `af_bella.bin`, `kokoro_tokenizer.json`, `us_gold.json` and
`us_silver.json`. `face_addon_file` takes `name` and answers the file itself (read-only; range requests continue a broken
download). Check the SHA-256 before using a file. `file_not_found` for a file that is not listed or not allowed.

### Face refusal codes

| Code | Why |
|---|---|
| `face_off` | retired 1 December 2026 (no longer sent): face attendance was switched off on this site |
| `engine_off`, `engine_failed` | the face model is not switched on, or could not read the photo |
| `no_clear_face` | no single clear face in a photograph |
| `not_live` | a photo of a photo or a screen |
| `live_step_missing`, `live_step_failed`, `live_step_invalid` | the live-person step |
| `angles_missing`, `photos_invalid` | not enough angles, or too many or invalid photos |
| `not_same_person` | the angles are not one person; a re-registration does not match the failed photos |
| `duplicate_face` | the face is registered as another employee |
| `face_blocked` | a face found wrong before; blocked under every name |
| `agreement_not_accepted`, `identity_not_checked` | the agreement was not accepted, or the identity not checked |
| `agreement_outdated` | the worker accepted an older version of the face attendance agreement (P172: version 5, 2026-12-5, is in force from its release; version 4, 2026-12-4, applied from 2 December 2026): show the current one and record the acceptance again |
| `not_allowed`, `not_your_worker` | the person may not do this, or not for this worker |
| `not_active_employee`, `not_registered` | the worker is not active, or has no registered face |
| `limit_reached` | the hourly limit (429), or the sync's captures in the last hour |
| `phone_not_registered`, `phone_not_attested`, `phone_revoked`, `phone_key_unsupported` | the phone; with `marks_final: true` (only `phone_not_attested` for `device_unlocked`, `boot_state`, `root_of_trust_missing`, `security_level`, `revoked`) the phone's kept team marks will never be accepted (TM-W1) |
| `face_part_not_granted` | the person's role does not use face attendance (now) |
| `attestation_not_configured`, `challenge_expired` | the attestation check cannot run, or the challenge expired |
| `reregistration_not_open`, `reregistration_reason` | the re-registration rule, or its reason |
| `hr_identity_check_needed` | a registration after a deletion needs HR |
| `pick_blocked`, `mark_by_hand` | picking this worker is blocked; mark by hand (`mark_by_hand` is no longer sent since 1 December 2026: see `mark_by_hand_not_open`) |
| `deletion_reason` | a face is deleted only for `employment_ended` or `wrong_face` |
| `sync_too_large`, `capture_invalid` | the sync's size, or one capture or attempt is not valid |
| `file_not_found` | an add-on file |
| `override_reason`, `decision_invalid`, `settings_invalid` | the look-alike reason, a decision, the thresholds |
| `clock_invalid`, `time_needed`, `time_future`, `offline_too_old`, `location_needed`, `location_old` | an offline time or place |
| `mock_location` | a synced capture whose phone marked the location as made up |
| `reregistration_needs_photo` | a re-registration needs a photo of a failed attempt that the server checked |
| `attestation_list_stale` | Google's list of revoked phone keys is missing or older than the setting |
| `attempt_too_old` | an offline attempt dated before the phone's last complete sync |
| `employment_not_ended` | "Employment ended" for an employee who is still active without a relieving date that has come |
| `unblock_reason`, `lift_reason` | the reason for lifting a blocked face or a phone's removal |
| `changed` | the registration changed after it was opened; refresh before deciding |
| `face_not_registered` | P155: the worker (or, at an own check-in that checks the face, the person) has no registered face |
| `face_needed` | P155: a team mark must say how the worker was chosen |
| `mark_by_hand_not_open` | P155: marking by hand, or by a picked name, opens only after the setting's failed face checks in a row of the capture session (`session_attempts`) |
| `phone_sync_too_old` | P155: the phone had not synced for `days_without_sync_stop` days when the capture was taken |
| `own_face_not_matched` | P155: the own check-in selfie does not match the person's registered face |
| `no_suggestion`, `not_suggested` | the face queue: the server suggested no worker (reject it), or the worker sent is not the one it suggested (owner, 1 December 2026) |
| `approve_off` | the face queue: an approval from any device while the admin setting `face_approve_on_phone` is `no` (a face capture can then only be rejected); reject the capture instead (MDD-3b, 10 December 2026) |
| `worker_has_no_site` | a waiting face registration of a worker without a site: only the project manager of the worker's site confirms; assign the worker to a site first (owner, 1 December 2026) |
| `photo_needed` | a mark by hand needs a photograph (also an attendance code, above) |
| `match_not_confirmed` | P155: an online mark `matched` does not name a `face_identify` the server matched to this worker, by this person at this site, within `attempt_window_minutes`, unused |
| `request_id_used` | the request ID was used by someone else or for another call (`face_enrol`, `face_registration_decide`, `face_sync`, `face_reregistration_request`, and every write since P157) |
| `request_id_mismatch` | the same request ID with other content, or a header and an argument that differ (P157) |
| `attempt_id_needed` | `face_identify` with `employee` (a pick) but no `attempt_id` (P157 review) |
| `payload_invalid` | `face_capture`'s `payload` is no object (P157 review) |
| `in_progress` | 409: the first call with this request ID has not finished; send it again in a moment |
| `refused` | any other rule |

## Crash reports and Cockpit cards (P150; owner, 1 December 2026)

Two calls of the module `phone_app` (its README has the details), both for signed-in people only and part of the
contract fingerprint:

- `erpnext_drive_integrations.phone_app.api.report_crash` (POST, `report`): one crash report with no personal data.
  Fields `report_id` (UUID), `kind` (`crash`, `anr`, `native`), `app_version`, `app_build` (below 2^31),
  `android_sdk`, `device` (`Build.MANUFACTURER` + " " + `Build.MODEL` only, never the name the person gave the phone
  or its Bluetooth name), `occurred_at` (ISO 8601 with a zone; stored rounded down to the hour), `screen` (a code name without a number of three or
  more digits), `stack`; any other field is refused. Only the lines of the stack that name code are kept. Answers
  `{ok, report_id, repeated, group}`. Codes: `crash_invalid`, `crash_field_not_allowed`, `crash_too_large`,
  `crash_rate_limited`, `request_id_mismatch`, `not_signed_in`, `not_allowed` (a website or portal account, or one
  that is no employee and has none of the app's roles), `not_available` (the feature is off).
- `erpnext_drive_integrations.phone_app.api.cockpit_cards` (GET): the person's Cockpit cards, which are ERPNext's own
  Number Cards chosen per role by the admin. Answers `{cards: [{name, label, type, function, currency, money, color,
  show_percentage_stats, call, args, opens, submittable, title_field, code_names}], skipped: [{name, reason}]}`; the last
  four say what the card's list is (`cockpit.list_facts`). The phone reads each figure by calling `call`
  with `args`, as the person, so ERPNext's permissions decide what is counted. `call` is
  `frappe.desk.doctype.number_card.number_card.get_result`, or a Custom card's method only when the admin allowed it
  (otherwise the card is skipped with `custom_card`); an allowed method is a whitelisted GET method, never
  `frappe.client`, and the phone calls it with GET. Other skip reasons: `report_card`, `dynamic_filters`,
  `filters_invalid`, `no_method`, `no_card`, `no_doctype`. `money` marks a figure with a currency; alerts, the locked screen and the stored
  copy carry no amounts.
- `erpnext_drive_integrations.phone_app.api.app_home` (GET or POST; P297; never with the send-only token): the
  phone's home in one answer, `{cockpit, inbox, alerts, ttl_s}`. `cockpit` is `cockpit_cards`' answer, each
  `get_result` card whose function is Count with its count as `value` (null: unreadable); `inbox` is `waiting`'s answer;
  `alerts` is `{unread}` (the bell's unread notices). Each part has a `version`; with `versions` (a JSON object of
  part to version, at most 2,048 characters) an unchanged part answers `{unchanged: true, version}`. The Inbox and
  the bell are kept up to `ttl_s` seconds and dropped when they change (the phone then gets the data message
  `home_changed`, no other field); the counts are kept 10 seconds. Codes:
  `not_available`, `not_signed_in`.
- Reports from phones (P331): `erpnext_drive_integrations.phone_app.api.upload_test_report` (POST, a JSON object, every
  value text or null) answers `{ok, name, repeated, screen_kept}`; refused for good (417) `report_invalid`,
  `report_field_not_allowed`, `report_too_large`, `screen_invalid`, `request_id_mismatch`; refused for now (429)
  `report_rate_limited`, `report_store_full`; also `not_signed_in`, `not_allowed`, `not_available`. The reader's
  calls (`phone_app.test_reports`) are not the app's. The data message `test_report` carries nothing but its kind,
  normal priority. Fields: `phone_app/README.md`, "Reports from phones". `kind` is `request`, `crash`, `anr`, `native` or
  `error` (P388: a test version by itself at a red error sentence; kept and counted apart from the others). An older server
  answers `error` with `report_invalid`, and the phone deletes that report.
  Speed records (P336) use the same call with `kind` = `speed` and their own fields (`phone_app/README.md`, "Speed
  records"): once a day, only while `settings.speed_record` is `"yes"`; also `speed_off` (417: delete them).

## Phone sign-up (P82; owner, 26 November and 2 December 2026)

How a person gets ERP Mobile's key: they ask in the app, their project manager confirms their identity in person,
an admin approves, and the app receives a single-use invitation of the sign-in service (made at that moment, for that
install, so the business system never holds a usable link) with which it creates its key
(the enrolment flow `erp-mobile-enrollment`, the sign-in service's half of P82). A person who **had** a key and lost it
(a fingerprint was added, a new phone, a lost key) **re-keys** instead (P172, below): a live face check the server
issues and checks itself, then their project manager's confirmation; the full sign-up stays open to them as the
stricter way. The calls are in the module `phone_app`:
`/api/method/erpnext_drive_integrations.phone_app.mobile_signup.<name>`. All of them are part of the contract
fingerprint. The rules are in `phone_app/README.md`.

**Five calls are open** (the person has no key yet): `request` and `status`, and the re-key's `rekey_request`,
`rekey_cue` and `rekey_face`, POST only. The proxy lets exactly these five paths past the sign-in gateway; send them
without a Bearer header. The others are for signed-in people, as any
call on this page. Every refusal carries `code`.

**From the app's own screens and HTTP client (#225 L10, K1 to K3).** The whole sign-up runs in the app's welcome
screens ("Request access", the check code, waiting, the key), with no browser and no Custom Tab, on every Android
version: `request` and `status` are plain POSTs (a JSON or form body; no cookie, no CSRF token, no Bearer header);
the invitation comes back in `status` as an App Link the app reads itself (below); the enrolment flow is the sign-in
service's, run by the app through that service's flow API (the sign-in service's half of P82). The project manager's
and the admin's calls are ordinary signed-in calls with the Bearer token.

### The app's side

1. The app makes an **install ID** once, at its first start: random, 32 to 128 of `A-Z a-z 0-9 _ -` (for example 32
   random bytes in base64url), kept in the app's private storage, never shown. It is the app's proof that a request
   is its own. The server keeps only its hash. A reinstall makes a new one (and the person asks again).
2. The person reads the confirmation text ("only my own fingerprints and face are enrolled on this phone", the SOP's
   text, its version) and confirms it with their fingerprint. Then the app sends `request`.
3. The app shows the **check code** large on the screen. The person shows it to their project manager, who types it in.
4. The app polls `status` (every 15 to 60 seconds while the screen is open; on opening the app otherwise). Once the
   state is `approved` it gets `invitation_url` **once**: a verified App Link on the ERP host,
   `https://<ERP host>/erp-mobile-invite#itoken=<token>&flow=erp-mobile-enrollment` (#225 L9). The ERP host serves
   the app's `assetlinks.json`, so Android opens the link in ERP Mobile (the app's intent filter names the host and
   the path `/erp-mobile-invite`). The app takes `itoken` and `flow` from the fragment, never an address from the
   link, and at once runs the enrolment flow against the sign-in service it already knows, creating the key. It
   never stores or shows the link and is never asked to type a code. The token is in the fragment, which a browser
   never sends to a server: opened in a browser, `/erp-mobile-invite` is a static page that drops it from the
   address bar and says to open the app; nothing is used up.
5. `status` answers `enrolled` after the key is enrolled. The app then signs in as usual.

### `request` (POST, open)

| Argument | Need | What |
|:--|:--|:--|
| `email` | yes | the work mail address (it becomes the user name) |
| `mobile` | yes | the mobile number, 10 to 15 digits; `+`, spaces and dashes allowed |
| `first_name` | yes | as on the identity document, typed in English letters (our internal communication is English only; owner, 6 December 2026, replacing "any script" of 5 December): letters, spaces, `. ' -`, up to 60 characters; no digits, no other script |
| `surname` | no | the same; many people have one name |
| `photo` | yes | a face photo, `data:image/jpeg;base64,...` (or png, webp), below 3 MB, at least 100 pixels a side |
| `install_id` | yes | see above |
| `confirmation_version` | yes | the version of the confirmation text the person confirmed with their fingerprint |
| `request_id` | yes | P157's request ID (or `X-Request-ID`): a resend with the same ID from the same install answers the first answer (`repeated: true`); other content under the same ID is refused (`request_id_mismatch`) |

**Answer:** `{signup_id, check_code, state: "pending_identity", expires_at}`, the same for everyone: a person who is
found, one who is not, and one asked for too often today, and after the same minimum time (1.5 seconds). Nothing in it
tells whether the mail address or the number belongs to anyone. A person found is told by mail at their own address
on record (never the one typed in) that ERP Mobile was asked for on their account. `signup_id` is 48 characters, valid only with this install ID; `check_code` is 6 digits;
`expires_at` is UTC (`2026-12-05T10:00:00Z`), the end of the wait for the two approvals.

The person is found among active Employees (work, personal or preferred mail, user, mobile) and enabled system users
(mail, mobile): exactly one person, by either. Two different people behind the mail address and the number, a
disabled user or an employee who left count as nobody.

**Refusals:**

| Code | When |
|:--|:--|
| `not_available` | (403) the feature `phone_app` is switched off |
| `install_id_invalid` | the install ID is missing or not of the form above |
| `request_id_needed`, `request_id_invalid` | no request ID, or not one |
| `request_id_mismatch` | the same request ID with other content |
| `rate_limited` | too many requests from this network address in an hour or from this install in a day (settings) |
| `email_invalid`, `mobile_invalid`, `name_invalid` | a field is not usable |
| `confirmation_needed` | no `confirmation_version` |
| `photo_invalid` | the photo cannot be read, is too small or too big |

### `status` (POST, open)

`signup_id`, `install_id`, and after the enrolment `key_pk`, `key_proof`. **Answer:** `{signup_id, state, check_code, expires_at}` and, once, `invitation_url`.

**The new phone proves its key (P217, S10, fifth review).** Right after the enrolment flow made the passkey, the app
calls `status` again with `key_pk` (the new key's pk, as the enrolment flow's `app_keys` record names it) and
`key_proof` = `<signed>.<signature>`, built as `X-Signed-Decision` is: `signed` is the base64url (padding optional) of
the UTF-8 JSON `{"signup_id": "<this request's signup_id>", "key_pk": "<key_pk>"}`; `signature` is the base64url
ECDSA P-256 / SHA-256 signature (DER, or the 64-byte r||s form) by the new key over the bytes
`unformat-new-phone-key-v1\n` followed by those JSON bytes (kind `new-phone-key`). The server checks it against the
public key the sign-in service keeps for that key (`app_keys[key_pk].public_key_spki`, kind `phone`), records the key
as the request's own and looks for the enrolment at once. While an earlier new phone of the person is undone and still
watched, only a proven key is enrolled. Any other new key is removed: one first seen before this phone got its link at
once, a later one after `rekey_prove_minutes` (15) unproven; meanwhile it signs nothing (its check-ins and decisions are
refused as with no phone key). Each removal forgets the cached phone key and ends the person's ERP sessions, app tokens,
send-only token and sign-in service sessions; the proper phone signs in again by itself with its own passkey. Refusals:
`key_proof_wait`: the sign-in service does not list the key yet, or could not be reached. The app shows "Finishing the
new phone's set-up" and sends the same proof again by itself (every 30 seconds) until it is taken or the request ends.
`key_proof_invalid`: a wrong signature, other fields, a key from before the approval or not a phone key; the app shows
"This phone could not be confirmed. Ask for access again." When the waiting phone's key was not proved in time, the
request is closed `expired` ("The new phone did not prove its key in time") and the admin is alerted; the app shows the
expired state and the person asks again. The app sends the proof on every enrolment; it is harmless when no watch is
open. Sent with the request in any other state, it is ignored.

| `state` | What it means for the app |
|:--|:--|
| `pending_identity` | waiting for the project manager; show the check code |
| `identity_confirmed` | waiting for the admin |
| `face_needed` | a re-key waiting for the face check (`rekey_cue`, `rekey_face`); a re-key's answers carry no `check_code` |
| `face_matched` | a re-key whose face matched, waiting for the project manager's confirmation |
| `approved` | the first answer in this state makes the invitation and carries `invitation_url`; `expires_at` is the link's end: open it at once. The same install may fetch it **once more within `link_refetch_minutes`** (10) of the first (the owner's P1, 2 December 2026: a lost answer); later answers carry no link. When the sign-in service could not make it, the answer has no link and the next poll tries again |
| `enrolled` | the key is enrolled; sign in |
| `refused` | refused after the identity check (by the admin); the person asks again only after speaking to them |
| `expired` | not decided in time, the link not used in time, the person no longer active, or another request of theirs was approved; ask again |

**Before the identity check, a refusal reads as waiting.** A request refused, or closed early, before the project
manager confirmed the identity answers `pending_identity` until its own `expires_at`, then `expired`, exactly like a
request for nobody: otherwise a stranger who asked with someone's mail address would learn that it has an account.
The real person hears the refusal from the project manager in person.

The link is handed under a row lock, so two calls at once cannot both get it. **A lost answer** (the network dropped
it; the owner's P1, 2 December 2026): the same install's `status` hands the link **once more**, within
`link_refetch_minutes` (10 by default, 1 to 30, owner only) of the first fetch. It is the **same** single-use
invitation, read back from the sign-in service by its name (CONTRACT.md 5.4 lets the ERP view invitations; it may not
be allowed to delete one, so making a fresh one and removing the first could leave two), so no link is ever kept in
the business system. Already used or past its end: no link. Both fetches are logged on the request (its timeline,
and `link_handed_at`, `link_refetched_at`), never the link. After that, or another install: the admin approves again,
which replaces the invitation, and the next `status` hands the new link.

**Refusals:** `not_available`, `install_id_invalid`, `rate_limited` (status checks per install and hour),
`not_found` (404: the sign-up ID is not one this install got; also for a changed ID).

### `pending` (GET) and `detail` (GET), signed in

`pending` answers `{items: [...]}`: the requests this person may decide now, never their own. A project manager gets
those waiting for their identity check; an admin those waiting for the approval, approved ones not yet enrolled (to
approve again or refuse) and any waiting request (to refuse). The Inbox has them too: a `waiting` item with
`about: "signup"`, reason `verify`, doctype `Phone Sign-up Request`.

Each item: `name`, `state`, `kind` (`First phone` or `Replacement`, known at the approval; `Re-key` from the start), `employee`,
`employee_name`, `person_name`, `first_name`, `surname`, `email`, `mobile` (as entered), `requested_at`,
`expires_at`, `checker_role` (`project_manager`, or `hr_head` when the person has no project manager), `identity_by`,
`identity_at`, `id_document`, `approved_by`, `approved_at`, `link_handed`, `version`, `actions` (`confirm_identity`,
`approve`, `confirm_rekey`, `refuse`), and for a re-key `rekey_reason`, `face_passed_at`, `face_cue`, `face_score`,
`rekey_confirmed_by`, `rekey_confirmer_role`, `rekey_confirmed_at`. The check code is never in it: the project manager
reads it from the person's phone. A project manager's `pending` holds the re-keys whose face matched and that they may
confirm; an admin's holds every waiting re-key (to refuse).

`detail` (`name`) answers one item, with `has_photo` (P229): true for the one who checks the identity while it waits
for that check (and for a re-key's confirmer while its face matched), while the request has not expired and the person
is active, and for the confirmers of a new phone accepted at once during its Undo window (P217) while the person is
active, when the photo is still
kept. On the key phone it
also carries `photo` (a data URL; kept for the apps of today, `photo` below is the way to read it), and that counts as
a view of the photo (written in the Access Log), counted apart from the stream (`photo_detail_views_per_hour`, 60,
P232); over that count `photo` is left out and `has_photo` stays true. **Refusals:** `not_found`, `not_allowed`, `not_signed_in`, `not_available`.

### `photo` (GET), the one who confirms (P229)

`name`. Answers the request's face photo itself (`image/jpeg`, `Cache-Control: no-store, private`,
`X-Content-Type-Options: nosniff`), never a file address: only on the key phone, only for whoever `detail` gives
`has_photo`. At most `photo_views_per_hour` (30, 5 to 300, P232) views of the stream per person per hour; `detail`'s
copy has its own count, so an app that refreshes often never uses this one up. Each view is written in the Access Log
through Frappe's deferred insert as the viewer (rows appear when the scheduler flushes the queue); when that fails the
stream fails closed and `detail` leaves only the photo out. The photo is kept outside Frappe's files (a random name in the site's private store, no address; the
request's `photo` field holds only that name, at a level no role reads), so nobody, an admin included, downloads it
as a file. **Refusals:** `phone_only`, `not_allowed` (also for a request that does not exist), `no_photo` (deleted:
decided or expired), `rate_limited`, `not_signed_in`, `not_available`.

### `confirm_identity` (POST), the project manager

`name`, `check_code` (the 6 digits on the person's phone), `id_document` (the type of original document checked:
`Aadhaar`, `PAN card`, `Driving licence`, `Voter ID`, `Passport` or `Company ID card`; the number is never sent),
`phone_list_seen` (1: the phone's fingerprints and faces were checked with the person and only theirs are left),
`version` (the item's `version`), `request_id`. Answers `{code: "done", name, state: "Identity confirmed", version}`.
The photo is deleted then. The account the invitation will be for (`account`) is fixed now. The admins get the
request in their Inbox.

Only a project manager of the person's site (an enabled Approver member of an enabled site where the person is a
member or assigned), never the person; when the person has none, the HR Head. "The person" counts every account of
theirs: a caller who shares an employee record, a mail address or a mobile number on record with the person is the
person (`own_request`).

**Refusals:**

| Code | When |
|:--|:--|
| `not_found` | (404) no such request |
| `version_needed` | no `version` |
| `decided` | the request is no longer waiting for the identity check (`now` in the answer says its state) |
| `changed` | it changed since it was opened |
| `own_request` | (403) it is the caller's own request |
| `not_allowed` | (403) not the person's project manager (or HR Head) |
| `expired` | it waited too long |
| `person_inactive` | the person left or was disabled |
| `id_document_needed` | no document type, or one not on the list |
| `phone_list_needed` | `phone_list_seen` not given |
| `check_code_wrong` | not the code on the person's phone (nothing is kept). The last allowed wrong code (`check_code_tries`, 5 by default) refuses the request: that call is answered, not refused, with `{code: "check_code_wrong", name, state: "Refused", version}` |
| `request_id_needed`, `request_id_mismatch` | P157 |

### `approve` (POST), the admin

`name`, `version`, `request_id`. Checks the sign-in service and its flow and notes the person's ERP Mobile keys
(the old keys of a replacement); the single-use, expiring invitation itself (flow `erp-mobile-enrollment`, fixed data
`{username, email, erp_signup_request}`, the user name being the person's ERP user, which is their full mail address)
is made at the app's next `status` and handed to it there, so no usable link is ever kept in the business system.
Answers `{code: "done", name, state: "Approved", kind, account, version, invitation_expires_at}`. The person's other
waiting or approved requests close (one phone per person), and the person is told by mail at their own address. On an
approved request not yet enrolled, `approve` again removes the earlier invitation and lets the app get a new one (a
link that was lost), until the request's own `expires_at`; the old keys stay those of the first approval.

A System Manager who is a real person (never the user Administrator), not the person, and not the one who confirmed
the identity, under any of their accounts (the same employee record, mail address or mobile number on record).

**Refusals:** `not_found`, `version_needed`, `decided`, `changed`, `not_allowed` (not an admin; or the request is a
re-key, which the admin never approves: the project manager confirms it), `own_request`, `second_approver_needed` (the caller confirmed this identity), `expired`, `person_inactive`,
`no_erp_user` (the person has no enabled ERP user yet: make it, with the full mail address, then approve),
`account_changed` (the account linked to the person is not the one fixed at the identity check, or a user made
afterwards does not carry the person's mail address on record), `no_signin_account` (the person has no active account
in the sign-in service under that user name: the enrolment flow never creates people, so the admin adds them there
first), `signin_admin_account` (the person is a sign-in administrator: their key is issued by a sign-in
administrator, not through this sign-up),
`signin_service_not_configured` (the site config `cloud_signup_authentik` is missing or wrong),
`signin_service_error` (the sign-in service refused or could not be reached, or listed a key without saying which app
made it; nothing was approved), `request_id_needed`, `request_id_mismatch`. `expired` also stops a new link for an
approved request after the request's `expires_at`.

### `refuse` (POST), the project manager or the admin

`name`, `reason` (required, up to 280 characters), `version`, `request_id`. The project manager refuses at the
identity check; the admin at any step until the phone enrolled (an approved request's invitation is removed from the
sign-in service first). The photo is deleted. Answers `{code: "done", name, state: "Refused", version}`.

**Refusals:** `not_found`, `version_needed`, `decided`, `changed`, `own_request`, `not_allowed`, `reason_needed`,
`request_id_needed`, `request_id_mismatch`. A handed invitation the sign-in service does not let the ERP remove (its
issuing account may add and view invitations, not delete them) stays until its end (single use, at most a day): the
refusal still holds, and the admin is alerted to remove it in the sign-in service.

**`busy` (409), for `confirm_identity`, `approve`, `confirm_rekey` and `refuse`:** the database refused the decision because another
call changed the same records a moment before (for example the Inbox delivering the previous step). Nothing was
done; send the same call again with the same request ID.

### The re-key (P172; owner, 2 December 2026)

Replaces "both approvals again" for a person who had a key. **Online only and decided by the server**: nothing of it
runs on the phone alone, and the invitation is made only after the face check and the confirmation.

1. `rekey_request` (POST, open): `email`, `mobile`, `install_id`, `reason` (`fingerprint_added`, `new_phone` or
   `lost_key`), `confirmation_version` (the confirmation the person gave with their fingerprint: only their own
   fingerprints and face are on the phone), `request_id`. **Answer:** `{signup_id, state: "face_needed", expires_at}`,
   the same for everyone, after the same minimum time (1.5 seconds). A request (kind `Re-key`) is made only for a
   person found as in `request` who has an enabled ERP user, a **registered face** and **had a key** (an enrolled sign-up of that account: a first key always goes through the full sign-up); they are told by mail at their
   own address. Rate limited as `request`. **Refusals:** `not_available`, `install_id_invalid`, `request_id_needed`,
   `request_id_invalid`, `request_id_mismatch`, `rate_limited`, `email_invalid`, `mobile_invalid`,
   `rekey_reason_needed`, `confirmation_needed`.
2. `rekey_cue` (POST, open): `signup_id`, `install_id`. **Answer:** `{nonce, action, expires_at}`: a random cue the
   server keeps, `turn_left` or `turn_right` (the person turns their head to their own left or right), valid for
   `rekey_cue_seconds` (120 by default) and for one answer; a new cue replaces the last. A blink is not issued: the
   server's face detector gives five points (eyes, nose, mouth corners), from which it can tell a turned head but not
   closed eyes, and a cue the server cannot check is no cue. **Refusals:** `not_available`, `install_id_invalid`,
   `rate_limited` (per install and hour, as `status`), `not_found` (not a re-key this install got, or past its
   expiry), `decided` (the face check was already passed).
3. `rekey_face` (POST, open): `signup_id`, `install_id`, `nonce`, `photo` (straight at the camera), `cue_photo` (the
   head turned as asked), both `data:image/jpeg;base64,...` as the camera took them, **not mirrored**, and
   `request_id`. The server, on its own reading of both photos (the face engine's `examine_points`, never the
   phone's points or scores):
   - takes the cue once (`cue_expired` when none is waiting or it ran out, `cue_invalid` for another nonce);
   - needs one clear face in each (`no_clear_face`, `photo_invalid`) and both live at the face engine's live line
     `live_ok` (`not_live`; stricter than the crowd search's floor);
   - checks the turn: the front photo straight (the nose within half of `rekey_turn_percent` of the eyes' middle) and
     the cue photo turned the asked way by at least `rekey_turn_percent` hundredths of the eye distance
     (`cue_not_followed`);
   - matches the front photo against the person's **registered** face only (the templates of their registration,
     never the self-update ones) at `rekey_match_percent` (0.55 by default, never at or below the crowd search's
     line + 0.05), and the cue photo at the crowd search's line (`face_not_matched`).
   **Answer:** `{signup_id, state: "face_matched"}`; after a passed check, a resend with the same request ID and the
   same content answers the same with `repeated: true`; other content under that ID is refused
   (`request_id_mismatch`, P157) and uses up neither the cue nor a try. A request for nobody, or one refused before its face check, gets the same refusals in the same
   order (the last one `face_not_matched`) after the same minimum time. Only answers with a valid cue are counted: at
   most `rekey_face_tries_day` per request a day (`rekey_tries_exceeded`), and as many per person, counted only for
   live photos that followed the cue (so photos sent to someone's request by another cannot use up their day) and
   kept silently: over it, even the right face is answered `face_not_matched` (so the count tells nobody whether a
   person exists), the person is told by mail at their own address, and the admin is alerted (the project manager and
   HR register the face again in person). The live line is the face
   engine's `live_ok` and never below 0.80 (fixed in code). The straight photo is kept for the one who confirms (in
   `detail`) and deleted at the confirmation, a refusal or an expiry; the cue photo is never kept. The request keeps
   the cue, both scores, the lower live chance and the measured turn. **Refusals:** `not_available`, `install_id_invalid`, `request_id_needed`,
   `request_id_invalid`, `rate_limited`, `not_found`, `decided`, `rekey_tries_exceeded`, `cue_expired`, `cue_invalid`,
   `photo_invalid`, `engine_off`, `rekey_not_available` (the face engine on this server cannot give its own points or
   its live check), `no_clear_face`, `not_live`, `cue_not_followed`, `face_not_matched`.
   **For the owner's account** (P398) nobody confirms it: `confirm_rekey` and `approve` answer `owner_only`, it is
   never accepted at once, and a face that is not the one the owner accepted is `face_not_usable`; the new phone goes on
   with `owner_recover_state` ("The owner and the administrators").
4. The project manager (signed in) gets it in the Inbox (`waiting`, `about: "signup"`) and calls
   **`confirm_rekey`** (POST): `name`, `version`, `request_id`. Who may confirm: the project managers of the person's
   sites; the person's line manager (Employee "Reports To") and the HR Head only when the person has no project
   manager, or when the project manager has not decided within `rekey_fallback_hours` (24, owner only; they are then
   told by the Inbox, once; the request's `version` changes then, so a project manager who had it open opens it
   again); **never the person** under any account (`own_request`), and the role is recorded (`rekey_confirmer_role`:
   `project_manager`, `line_manager` or `hr_head`). Only after the face check passed (`decided` before it). The
   sign-in service is checked and the person's ERP Mobile keys are noted as the old keys, as at an approval.
   **Answer:** `{code: "done", name, state: "Approved", kind: "Re-key", account, confirmer_role, version,
   invitation_expires_at}`. The person's other waiting requests close, and the person is told by mail.
   **Refusals:** `key_suspended` (403: the person's key is suspended; HR lifts it first; RK-S4, added
   6 December 2026), `not_found`, `not_allowed` (not a re-key, not one who may confirm it, or the account never had a
   key), `version_needed`,
   `decided`, `changed`, `own_request`, `expired`, `person_inactive`, `account_changed`, `no_signin_account`,
   `signin_admin_account`, `signin_service_not_configured`, `signin_service_error`, `request_id_needed`,
   `request_id_mismatch`, `busy`.
5. The app's next `status` makes the invitation and hands `invitation_url` once, as after an approval. The
   invitation's fixed data carries the re-key mark: `{username, email, erp_signup_request, rekey: true}`, in the
   enrolment flow `erp-mobile-enrollment` until the sign-in service's CONTRACT.md names its own re-key call and flow
   (one function, `signup_rules.fixed_data` with `invitation_flow`). The enrolment and the removal of the old keys are
   as below. The admin may refuse a re-key at any step until it enrolled (`refuse`), and never approves one.

**Several re-keys:** when a person's re-keys that passed the face check within `rekey_window_days` (90) reach
`rekeys_before_hr_alert` (2), the HR Head is told (bell) and the admin inbox has an alert: HR reviews it with the
person (the SOP: sharing a phone or a fingerprint is a disciplinary matter).

### A new phone accepted at once (P217, S10; owner, 11 December 2026)

For a person who had a key and signs in on the new phone with their passkey (a fresh sign-in, for example by QR from
the old phone or a computer). The face match is the **server's own**, as in `rekey_face`; the phone's scores are never
used.

1. `rekey_start` (POST, signed in on the new phone): `reason`, `install_id`, `request_id`. Makes a re-key for the
   session's own person (never for an account named in the call). **Answer:** `{signup_id, state: "face_needed",
   expires_at}`; then `rekey_cue` and `rekey_face` as above. Needs a sign-in at most `rekey_signin_minutes` old
   (10, owner only, 1-30), read from the sign-in service's own session record (`auth_time`), and the sign-in's
   methods (`amr`) are kept on the request. **Refusals:** `not_available`, `not_signed_in`, `install_id_invalid`,
   `rekey_reason_needed`, `request_id_needed`, `request_id_invalid`, `request_id_mismatch`, `rekey_auto_off` (the
   owner switched `rekey_auto` off: the person uses `rekey_request`), `rate_limited`, `signin_too_old` (sign in again,
   then start at once), `key_suspended`, `signin_admin_account` (an administrator's new phone is confirmed in person),
   `person_inactive`, `not_allowed` (the account never had a key: a first key goes through the full sign-up),
   `rekey_not_available`.
2. `rekey_face` then accepts the new phone **at once** (no approver step) when all hold: `rekey_auto` is on, the front
   photo matched the registered face at `rekey_auto_match_percent` (owner only, 50-100; empty means
   `rekey_match_percent` + 5, never below `rekey_match_percent`), and the sign-in counts under `rekey_auto_passkey`
   (O5, owner only; **2, the owner's answer, by default**: a synced passkey on the new phone, or a sign-in whose `amr`
   names the cross-device passkey through the old phone (`hybrid`); 1: only the QR sign-in; synced means an `amr` that shows a passkey, `hwk`, `swk`, `webauthn` or `passkey`, with no
   `pwd` or `otp`; any other `amr`, or none, never counts and goes to the project manager). The request records the way
   used (`rekey_signin_way`: `synced`, `hybrid`, `unknown`). Its answer is then `{signup_id, state: "approved"}`, the person is told
   by mail, and every recorded confirmer (project managers, line manager, HR Heads; never the admin as such) gets an
   Inbox item (`decide`, reason `verify`, doctype `Phone Sign-up Request`, state `Approved`; its push carries no name,
   P230; it rings once, or for a confirmer without the app is mailed once, and is never reminded), open for the Undo window also after the enrolment and closed
   by the Undo, a refusal or at the window's end. Never at once within `rekey_auto_cooldown_days` (30, owner
   only, 1-365) of an Undo of the same person's new phone. When a check does not hold, the answer is `{signup_id, state: "face_mismatch_review"}` (not a refusal) and the request
   waits for `confirm_rekey` as above. The front photo is kept privately for the Undo window (O9), then deleted.
3. `rekey_undo` (POST, a **signed decision**, see "a signed decision" in the refusals of every verify, approve and pay): `name`, `reason`, `request_id`. Who: the ones
   who were told (the project managers of the person's sites, or the fallback confirmers), never the person; within
   `rekey_undo_hours` (72, owner only, 1-168) of the acceptance. It removes the invitation, then every key of the app
   on the person's account that was not there at the approval (also one enrolled while the request still said
   `Approved`; nothing changes when the keys cannot be listed, `signin_service_error`), ends the person's ERP
   sessions, app tokens and send-only token, and their sessions at the sign-in service (its
   `core/authenticated_sessions/`; when that fails the Undo still stands, the admin is alerted, and the answer says
   `signin_sessions_ended: false`; also when it lists no session of the person, which cannot be told from a wrong
   answer), sets the request `Undone` (app state `undone`)
   with `undone_by`, `undone_at` and `undo_reason`, deletes the kept photo, writes the Activity Log, and tells HR (bell
   and admin alert) and the person (mail). Suspending the key stays HR's own choice (O7). The request's `detail`
   shows the kept photo and `undo_until` to those who may undo. **Answer:** `{code: "done", name, state: "Undone",
   keys_removed, signin_sessions_ended}`. **Refusals:** the signed decision's (`phone_only`, `signature_*`), `not_found`, `not_allowed`,
   `own_request`, `decided`, `undo_window_over`, `reason_needed`, `signin_service_not_configured`,
   `signin_service_error`, `request_id_needed`, `request_id_mismatch`, `busy`.

### How the ERP learns that the phone enrolled

By asking the sign-in service, not by being told: on the app's `status` (at most every 30 seconds once the link was
handed) and every 5 minutes, the ERP reads the person's keys as the sign-in service's contract says
(`integrations/authentik/app-keys/CONTRACT.md`, 5.8: `authenticators/admin/all/?user=`, each WebAuthn key's own record
for its AAGUID, and the person's `attributes.app_keys`) and looks for a key of ERP Mobile (AAGUID
`3afe8bda-553a-4a9d-bf07-f7a98be90bd6`) that was not there at the approval **and** that the sign-in service's rule
accepted (its entry in `app_keys`; a key without one is from an unfinished step and does not count). Then the request is `Enrolled`, its invitation is removed, and for a replacement or a re-key the
keys of ERP Mobile the person had at the approval (the old keys) are checked: the enrolment flow removes them when the
new key enrols; any left are removed by the ERP, and an admin alert says so if that fails. Chosen over an event from
the sign-in service because it needs no new open address on the ERP and no shared secret for a webhook, and because
the key list is the truth either way (an event can be lost; the list cannot). A link that was handed but led to no
key found before it expired raises an admin alert (for example a key enrolled with another AAGUID).

## Mobile number check (P184; owner, 4 December 2026)

The person's own phone sends an SMS with a one-time code to the company's receiving number; the server matches the
code and the sender with the mobile number **on the person's record**. It proves control of the number only. The
calls are in `erpnext_drive_integrations.phone_app.api`, for signed-in people; all are refused `not_available` when
the feature `phone_app` is off and `not_signed_in` without a sign-in.

### `number_check_start` (POST)

Takes `request_id`. Makes a new code for the number on record (an earlier waiting code of the person ends) and
answers:

| Field | Meaning |
|---|---|
| `check` | the check's name |
| `state` | `waiting` |
| `to` | the receiving number chosen for this check, `+` and digits. It can differ from one check to the next: always use the one in this answer |
| `code` | 8 characters (`2`-`9`, `A`-`Z` without `I` and `O`) |
| `text` | the SMS body to fill in: it carries the code. Send it unchanged; small letters are accepted |
| `expires_at`, `expires_in_s` | when the code ends (UTC, `2026-12-05T06:10:00Z`) and its life in seconds |

The app opens the phone's SMS app with `to` and `text` filled in and the person presses Send; the app never sends
an SMS itself. A repeat with the same `request_id` gets the same check and code while it waits (no second try is
used); after the code's time the repeat's answer has no `code` and no `text`. `request_status` answers for a lost
one, without the code.

| Code | When |
|---|---|
| `number_check_not_configured` | the admin has no confirmed receiving number yet |
| `no_number_on_record` | the person's record has no mobile number: HR adds it |
| `number_check_tries_exceeded` | the day's tries (`number_check_tries_day`, default 5) are used up: the project manager is told and verifies in person |
| `request_id_needed`, `request_id_invalid`, `request_id_mismatch` | as for every write |

### `number_check_status` (GET)

Answers `state` (`none`: no check yet; `waiting`; `matched`; `expired`; `wrong_number`: the code came from another
number than the one on record), `number_verified` (the number on record **now** is verified; a changed number needs
a new check), `how` (`sms`, `in_person` or null), `expires_at` (while waiting), `tries_left` and `in_person`.
`in_person` true means the day's tries are used up and no code is still waiting: the app shows "Your manager will
call you". Poll it gently while the screen is open (the limit is `status_per_install_hour` per person). Refusal:
`rate_limited`.

### `number_checks_pending` (GET) and `number_check_in_person` (POST): the project manager's fallback

`number_checks_pending` answers `items`: the people whose number the signed-in project manager (or admin) verifies
in person, each with `user`, `employee`, `person_name`, `number` (the number on record, which is the one to call)
and `check`. The project manager also gets an Inbox item of the kind `decide`, reason `verify`, for the record
`Phone Number Check`: the app opens this list for it.

`number_check_in_person` takes `user`, `reason` (5 to 280 characters with something visible) and `request_id`. The
project manager (or the admin) called the number on record and saw that phone ring (SOP
`number-check-in-person`). It is a verify: on the key phone, with the refusals of "Device and presence security".
Answers `code` `done`, `check`, `user`, `state` `matched`, `how` `in_person`.

| Code | When |
|---|---|
| `not_found` | no such enabled person |
| `own_request` | the person themself, under any of their accounts |
| `not_allowed` | not the person's project manager and not the admin |
| `no_number_on_record` | nothing to call: HR adds the number |
| `already_verified` | the number on record is verified already |
| `reason_needed` | no reason, or one too short or too long |

### `number_check_receive` and `number_check_receiver_beat` (POST): a receiver's phone

One app for everyone (owner, 5 December 2026). The admin designates a few receiving numbers, each the SIM in a
person's own **Android** key phone. **The app shows its receiver module when `bootstrap`'s `granted` holds
`{module: number_receiver}`** (see "What the admin gave this app") and hides it when that is gone. Both calls are
refused `not_allowed` for anyone the admin did not designate, and for a designated person on anything but their
key phone. Both are also accepted with the send-only token (RV-S1, 10 December 2026; see "Sending while the phone is
locked"), so a locked receiver phone keeps handing messages over and checking in.

**Signed by the receiver phone's own key (MD, 10 December 2026, option A).** `number_check_receive` also takes
`request_id` and `signature`, and needs both, with the session and with the send-only token alike. The phone makes an
EC P-256 key in its hardware once, without user authentication (so it signs while the phone is locked), and registers
it with the full session (`number_check_receiver_key_challenge`, `number_check_receiver_key_register` below). For each
hand-over it signs, with that key, the bytes `unformat-number_check_receive-v1` + a newline + the canonical document:
UTF-8 JSON of exactly `{"received_at", "request_id", "sender", "text"}` with the values exactly as sent (an absent
`received_at` is `null`), keys sorted, no spaces (`,` and `:` only). **Only** `"` (as `\"`), `\` (as `\\`) and
U+0000 to U+001F are escaped: `\b`, `\f`, `\n`, `\r`, `\t`, every other one as `\u00xx` in lower case. **Every other
character stays as itself, in UTF-8**: `/`, DEL (U+007F), the C1 controls (U+0080 to U+009F), U+2028, U+2029,
`<`, `>`, `&`, `=`, `'` and all non-ASCII text (never a `\u` escape). A text or sender that is not valid Unicode (a
lone surrogate) cannot be signed and is refused `receiver_signature_bad`. A fixed example with these characters is in
`tests/test_number_check.py` (`test_the_signed_bytes`) for the app's own test. For example
`{"received_at":"2026-12-05T06:10:00Z","request_id":"<id>","sender":"+919876543210","text":"VERIFY ABCD2345"}`.
`signature` is base64url (ECDSA with SHA-256, DER as Android gives it, or the 64-byte r||s form). Refusals, before
anything is kept: `receiver_key_needed` (no key registered: register it, then send again), `receiver_signature_needed`,
`receiver_signature_bad` (not this key's, or over other bytes), `request_id_needed`. A copied send-only token alone can
no longer mark a check Matched. Once per request ID: a repeat gets the first answer with `repeated`.

**The check-in is signed too** (option A: a copied token alone must not keep a dead receiver alive).
`number_check_receiver_beat` also takes `request_id`, `sent_at` (UTC, `2026-12-05T06:10:00Z`: the phone's clock
corrected to the server's, within 15 minutes of it) and `signature`, by the same key, over
`unformat-number_check_receiver_beat-v1` + a newline + the same canonical rule applied to exactly
`{"battery_pct", "charging", "request_id", "sent_at"}` as sent (an absent one is `null`; a number sent as a number,
a text as a text). The same refusals: `receiver_key_needed`, `receiver_signature_needed`, `receiver_signature_bad`,
`request_id_needed`; and `receiver_clock_wrong` for a well-signed check-in whose `sent_at` cannot be read or is more
than 15 minutes from the server's clock (the app asks the person to set the phone's date and time to automatic; no
new registration is needed). A
repeat of a request ID within half an hour counts once.

`number_check_receiver_beat` takes `battery_pct` (0 to 100) and `charging` (true or false), both optional, and
answers:

| Field | Meaning |
|---|---|
| `ok` | true |
| `every_s` | call it again every so many seconds (300 by default; an admin setting, so read it from each answer), whether or not messages arrive |
| `silent_after_s` | after this much silence the admin is told that this receiver is not checking in |
| `word` | the fixed word (`VERIFY`): **hand over only SMS that begin with it, one space and an 8-character code, at most 500 characters, in any case, and drop every other on the phone** (RV-S2, 10 December 2026; the server reads nothing else, and looks up only that code) |
| `state` | `testing`: the admin has not sent this number its test message yet, no check is sent to it; `confirmed`: in use |
| `keep_s` | P310: keep a message that waits (no answer yet) at most this long, then drop it: the server stops matching it then too (`number_check_late_hours`, 24 hours by default, 1 to 72; an older server leaves it out, and the app keeps 24 hours) |

`number_check_receive` takes `sender` (as the phone shows it), `text` (the whole SMS, unchanged) and `received_at`
(when the SMS arrived on the phone; optional, please send it, as `2026-12-05T06:10:00Z`: UTC, whole seconds, RV-S5;
a time without a zone is read as the site's own, an unreadable one as "now"), `request_id` and `signature` (above).
It answers `{ok: true}` (with `request_id`) for **every** message,
matched or not: the server decides, the app never looks for a code and keeps none.

- Hand over an SMS that begins with `word`, a space and a code in both states (the test message is one of them).
  Never hand over any other: on a person's own phone their other messages must not leave it.
- A dual-SIM receiver phone may hand over an SMS of ours that reached its other SIM (RV-S6): it counts as on this
  receiver, which is harmless, since the proof is still the sender's number on record, as signed by this receiver's
  own device key.
- Keep a message until the call has answered `ok`, and send it again after a failure (no signal, a timeout, a
  5xx). Sending one twice is safe. Delete it from the app's queue after `ok`.
- After `not_allowed` or `not_signed_in`, stop and re-read `bootstrap`: the admin may have switched the receiver
  off.
- A handed-over message also counts as a check-in.
- **A silent wake-up:** when anyone starts a check, every receiver gets a data message of kind `receiver_wake`
  with nothing else in it, at high priority (RV-S4). It shows nothing; on it the app makes sure its receiver is
  running and checks in. An app without the receiver module ignores it.
- **Woken for a missed check-in (RV-S3, 10 December 2026):** a receiver that has not checked in for 1.5 times
  `every_s` gets the same `receiver_wake` from the five-minute watch; the check-in it answers with counts as one, so a phone
  that Android holds asleep is not reported silent while it answers. A receiver that never checked in is woken at most
  three times, then left alone until its first check-in. The admin is still told after `silent_after_s`; the admin
  inbox names a receiver by the last four digits of its number (NP-16).

### `number_check_receiver_test` (GET): the admin

For the Desk's button on a Number Check Receiver (admin only): takes `receiver`, answers `to` and `text`, the SMS
to send from any phone to a receiver that waits for its test message. Refusals: `not_allowed`, `not_found`,
`receiver_confirmed`.

### What the admin gave this app: `granted` in `bootstrap`

`bootstrap` answers `granted`: a list, empty for most people, of what the admin gave this person beyond their roles'
modules. The app shows each while it is in the list and removes it when it is gone (re-read `bootstrap` when the
app comes to the front, and on any alert). It gives no permission: every call checks for itself.

| Item | Shown while |
|---|---|
| `{module: number_receiver, state: testing or confirmed}` | the admin has this person's phone on as a number-check receiver |
| `{module: site_boundary, site, site_label, expires_at, expires_in_s}` | this person holds an open invitation to record that site's boundary once; `expires_at` is in the site's time, `expires_in_s` counts from the answer |

**The access number (P396).** Any call signed in with the app's own sign-in may send the header `X-Unformat-Access: 1`; its
answer then carries the same header with the person's number as it is now, digits only. The app asks with a call it makes anyway,
when it comes to the front and at most every 5 minutes, and compares it with the `access_number` of its last start answer: another
one means "read `bootstrap` again". Without the question no answer carries it; a call with the send-only token never gets it. An
answer without the header (an older server, or the number could not be read) says nothing.

For `site_boundary` the app calls "Site boundary"'s `start` with the `site` and **no token**: the server uses the
person's own open invitation. The invited person also gets an Inbox item (`work`, reason `given`, record
`Field Site Boundary Token`) while the invitation is open.

## Phone alerts: the order of the messages for one mark (S5 on #225; 2 December 2026)

A phone alert is a data-only FCM message (`mobile_push/rules.py`, `message`; what it carries and why: the
notification service's README). Every message that names a thing by its `mark` (a decision, work, a returned entry,
and `remove`) also carries `seq`: a whole number written as digits (FCM data values are texts; read it as a 64-bit
number and compare numbers, never texts). It is the order of the waiting record behind the message (the moment the
record was made, in microseconds on the server's clock; do not show it as a time). A decision (or a piece of work)
waits for a person again only after their earlier one about the same thing was closed, so the newer alert has a
higher `seq` than the earlier alert and its `remove`. A `remove` carries the highest `seq` among the records it closed for the person. A `reminder` has no mark
and no `seq`.

What the app does with it:
- Keep, for each alert it shows, its mark and its `seq`.
- A `remove` whose `seq` is **lower** than the `seq` of the alert shown for that mark is a late removal of an earlier
  alert (a removal goes at normal priority and an alert at high, so it can arrive after the thing waited again):
  ignore it. Equal or higher: take the alert away. A `remove` without `seq` (queued before this release) applies as
  before, and so does any `remove` for an alert shown without `seq` (one that arrived before this release).
- Do not hide a new alert because of a removal it came after: an alert is shown as it comes, and `waiting` corrects
  the list.
- `waiting` stays the list that sets the app right when a message is lost: a mark not in its `items` no longer waits.

### `alert_id`: one alert, shown once (P299, 17 December 2026)

The name is `alert_id`, not `event_id`: chat pushes carry `event_id`, and the app reads a push with `event_id` as a
chat message.

Since P299 the server tries a message again when Google did not take it (no network, Google busy) for up to an
hour. If Google took a try but its answer was lost, the phone can get the same message twice. So **every message**
(every kind, a `remove` included) carries `alert_id` in `data`: up to 32 characters of hex text, the same in every
try of one alert and different for each new alert (for a waiting record it is fixed by the record, so even a second
send job for it carries the same id). It says nothing about the thing.

What the app does with it:
- Keep the `alert_id`s it has handled in the last two days (a short list is enough).
- A message whose `alert_id` is in that list is a repeat: drop it, show and ring nothing. A message without
  `alert_id` (queued before this release) is handled as before.
- `alert_id` does not replace `mark` and `seq`: a repeat is dropped first, then the rules above apply.

The messages are data only (no notification block), so there is no `android.notification.tag`; the app's own
notification id per mark keeps one banner per thing. An alert that asks for a decision (`approval`, `verify`,
`approve_on_phone`) or says an entry was `returned` now lives a day at Google instead of an hour (a phone switched
off for longer still gets it when it comes back); `remove` and `send_wake` a day too, every other kind an hour.

### `access_changed`: the person's own access changed (P396, 25 December 2026)

After a role, a place in a site's team, a department somebody heads or the account of a person changed, one message of kind `access_changed` goes to that
person's phone, with nothing but `v`, `kind` and `alert_id`. The app shows its own fixed sentence, "Your access in the app has
changed.", and takes nothing from the message: the open app reads `bootstrap` again (first finishing what is open), a closed one
at its next opening. An app that does not know the kind drops it. It has no `mark`: its entry goes with the next start answer.

## Site boundary (P177)

Method path `erpnext_drive_integrations.custom_hr.site_boundary_service.<call>`. A refusal answers HTTP 409 with
`{"ok": false, "code": ..., "message": ...}`; the codes are in `docs/guides/site-boundary.md`.

| Call | Who | Takes | Answers |
|---|---|---|---|
| `issue_token` (POST) | admin | `site`, `user` | `{ok, token, name, expires_at}`; the token is shown once, give it to the person in the app; while the person has an open, unexpired invitation for the site: `token_already_open` (409) with that one's `name` and `expires_at`, never its token (P215: a resend after a lost answer makes no second invitation) |
| `cancel_token` (POST) | admin | `token` (its `name`) | `{ok}` |
| `start` (POST) | admin, or the invited person | `site`; `token` optional (without it the invited person's own open invitation for the site is used; owner, 5 December 2026); `zone` optional: the name of a new zone this walk records (P215; refusals `zone_label_invalid`, `zone_label_taken`, `zone_limit_reached`; the boundary's lock does not apply); `way` optional (P302): `walk` (the default) or `corners`, refused `corner_points_off` while the admin's `boundary_corner_points` is `no` (checked after the person's own open session is found, so a corner walk started before the switch went off can still be resumed or cancelled), and `way_invalid` for anything else; `confirm` optional (P298): the `name` of a zone drawn on the map and not yet confirmed on site, which this walk confirms (refusals `zone_unknown`, `zone_not_open` for a zone that is not drawn, not in use or already confirmed, `zone_invalid` with `zone` too; the boundary's lock does not apply) | `{ok, session, way, settings: {point_accuracy_m, max_points, min_area_m2, max_area_m2}}`; refused `session_open` while one is open for the site: the person's own with `yours: true`, `session`, `started_at`, `count` (points kept), `way` (`walk` or `corners`, P302), to go on with it or cancel it; another person's with `yours: false`, `started_at`, `count`, and its `session` with `may_cancel: true` only for the admin and the HR Head, who get it even when they may not record (NP-2). One invitation starts at most `tries_per_invitation` recordings (site config `custom_hr_boundary`, default 5, 1 to 20; `too_many_tries`). When a row it needs is held too long by another call, `start`, `add_points`, `close` and `cancel` answer 409 `busy`: nothing is kept, send it again. Open sessions of the site with no new point for `idle_hours` end first, by themselves (cancelled, refusal `idle`) |
| `add_points` (POST) | who started it | `session`, `points`: `[{latitude, longitude, accuracy_m, device_captured_at}]` in walking order (P302, a `corners` recording only: a corner nobody can reach adds `offset_m`, `offset_bearing` and `offset_by`, where the latitude and longitude are the spot the person stood on; see below); `seq` optional: the walking-order number (1..n, as in the signed list) of the batch's first point | `{ok, count}`; one point too inaccurate refuses the batch (`point_inaccurate`). With `seq` safe to repeat (NP-1): points already kept are not added again; all kept: `{ok, count, repeated: true}`; a hole (`seq` past `count` + 1) is refused `seq_gap`, points differing from those kept at those numbers `seq_mismatch`, a `seq` below 1 or not a number `seq_invalid`. A refusal of an open session carries `count` |
| `close` (POST) | who started it | `session`, `signed`, `signature`; `zone` optional (a new name for a zone walk whose name was taken, P215); `reason` optional (a zone walk's approval at once needs it, the key-phone rule; see "Site zones") | `{ok, site, points, area_m2}`; a signature refusal leaves the session open to retry, a shape refusal closes it as refused; a recording under an invitation the admin cancelled is refused `token_cancelled` (left open), one whose invitation another recording already used `token_used`; an invitation that expired while its walk went on still closes (offline first). A `corners` recording (P302, #430) with fewer corners stood on (not typed; one counts only 5 m or more from every one counted before it, #430) than the admin's `boundary_corner_min_stood` (default 3) is refused `too_few_stood` with `least` (that number) and the message "Stand on at least N corners. Type a corner only when you cannot reach it."; the session stays open to tap more corners, and nothing is verified first. A zone walk (P215) answers also `zone`, `zone_status` (`Proposed`, or `Approved` when the walker may approve it) and `may_decide` (true when the walker may approve this zone, so an app can say where to do it) and leaves the site's boundary as it is; an accepted zone walk uses its invitation up, as a boundary walk does. A confirming walk (P298, `start` with `confirm`) answers `{ok, site, points, area_m2, zone, zone_status, site_confirmed: true}`: the walked corners replace the drawn ones, and the zone is `Approved` only when the walker may approve it on the key phone with `reason`, else `Proposed` again for the approver (a changed shape is approved again); a zone decided, retired or confirmed meanwhile refuses the walk `zone_not_open` (closed as refused, its invitation stays open) |
| `cancel` (POST) | who started it; since 10 December 2026 also the admin and the HR Head, for anyone's open session (NP-2) | `session` | `{ok}`; a closed one `session_closed`; the session keeps `cancelled_by` |
| `boundary` (GET) | admin, the site's people | `site` | `{ok, points: [[lat, lon], ...], current, history, margin_m}` |

- The app may record points by tap at corners or automatically as the person walks; send them in the order walked,
  in batches. The closing side is implied; sending the first point again at the end is fine.
- **Corner points (P302; owner and MD, 19 December 2026).** `start` with `way=corners`: the app sends a point only
  where the person tapped "This is a corner". For a corner nobody can reach, the person stands at the nearest
  reachable spot and the point carries that spot (latitude, longitude, accuracy as for any point, so
  `point_accuracy_m` applies to it) with `offset_m` (metres, above 0 and at most the admin's
  `boundary_corner_offset_max_m`, default 50), `offset_bearing` (degrees from true north, 0 to below 360) and
  `offset_by` (`compass`, or `hand` for one of eight directions picked by the person, 0, 45, ... 315 only (another bearing is `offset_invalid`, #430), taken only up to
  `boundary_corner_offset_manual_max_m`, default 15). All three or none. A batch with such corners that cannot be read
  (one missing, not a number, out of range, or in a `walk` recording) is refused `offset_invalid`, and one with
  corners too long `offset_too_far`; a typed corner sent into a `walk` session is refused `way_mismatch` (nothing kept); either answer carries `count` (the points kept) and `bad`, the walking-order
  numbers of only those corners (after `count`; the ones that cannot be read are named first). Nothing of the batch is
  kept: the app takes those corners off the phone, records each again in its place, and sends from `count` + 1. A
  corner already kept is never checked again against a limit lowered later. The session
  keeps the point as sent (the audit); at `close` the server computes the corner itself (the forward great-circle
  formula on the mean earth), runs the same shape checks, margin and approval on the corners, and keeps the computed
  corner in the boundary (or the zone) with the same `offset_m`, `offset_bearing` and `offset_by`, which mark it as typed. With
  `seq`, a point sent again with another distance or direction is `seq_mismatch`.
- **One signature per recording, at close (N16)**, by the key phone's key (one fingerprint, not one per point):
  - `signed` = base64url of UTF-8 JSON `{user, site, session, points: [[seq, latitude, longitude, accuracy_m,
    device_captured_at], ...], closed_at}`, `seq` 1..n in walking order, values exactly as sent to `add_points`; a
    typed corner's row (P302) is `[seq, latitude, longitude, accuracy_m, device_captured_at, offset_m, offset_bearing,
    offset_by]` (the spot stood on, then the distance and direction as the server kept them: metres to 2 decimals,
    degrees to 1, then `compass` or `hand`);
  - `signature` = ECDSA P-256 / SHA-256, base64url, DER or r‖s, over `unformat-boundary-v1` + "
" + the **decoded**
    bytes of `signed` (the UTF-8 JSON, not the ASCII of its base64url text);
  - the server verifies it against the person's `public_key_spki` (CONTRACT 9) and compares every stored point with
    the signed list: `signature_needed`, `signature_invalid`, `signature_mismatch`, or `signature_unavailable` (no
    enrolled phone key, or the server's key check is not installed yet).
- An invitation is single use: since 10 December 2026 (NP-2) it is used up when its recording is accepted (`close`),
  not at `start`, so after a refusal, a cancel or an idle end the invited person walks again with it until it
  expires. The invited person's own open session is still theirs: `start` again answers `session_open` with it.
- After a lost answer or a stopped app (10 December 2026, NP-1, NP-2): `start` names the open session and how many
  points it keeps; the app sends its points again from `count` + 1 with that `seq` (or the whole walk from `seq` 1),
  and closes. A session stays open until it is closed, cancelled, or has had no new point for `idle_hours`
  (default 24, 6 to 168, setting `custom_hr_boundary`), when the next `start` at the site ends it (read again under a
  lock, so a walk that just sent points is not ended).

## Site zones (P215)

Method path `erpnext_drive_integrations.custom_hr.site_zones.<call>`. A site may have several zones, kilometres apart
(a plant, a camp, two tunnel portals): each a walked polygon (`site_boundary_service.start` with `zone`) or a circle.
**A check-in or team mark inside any approved zone of the site is inside;** the site's walked boundary counts as one
approved zone, and a site without either keeps its point and radius. A refusal answers HTTP 409
`{ok: false, code, message}`; a permission refusal HTTP 403 `{ok: false, code: "not_allowed", message}`.

| Call | Who | Takes | Answers |
|---|---|---|---|
| `zones` (GET) | admin, the site's people | `site` | `{ok, site, main_boundary: [[lat, lon], ...], zones: [{name, zone_label, shape (Polygon, Circle), status (Proposed, Approved, Rejected, Retired), center_latitude, center_longitude, radius_m, area_m2, points, proposed_by, proposed_by_name, proposed_by_role_word, proposed_on, decided_by, decided_by_name, decided_by_role_word, decided_on, source, site_confirmed, needs_site_confirm, counts, confirmed_by, confirmed_by_name, confirmed_on, confirmed_how}], zone_approver, outside_zones, zone_max_distance_km, drawn_needs_site_confirm, may_decide, approve_signed, margin_m, max_zones}`; `site_unknown`, `not_allowed` (403). `approve_signed` true: this server takes one fingerprint for a new zone and its approval (see "One fingerprint" below); without it an app never sends such a signature. P298: `source` `walked`, `circle` or `drawn` (a zone from before P298: `walked` for a polygon, `circle`); `site_confirmed` true for a walked zone, null for a circle, for a drawn zone whether it was confirmed on site; `confirmed_how` `walk` or `check_in` (null when not confirmed); `needs_site_confirm` true for a drawn zone not yet confirmed at a site that requires it; `counts` true when the zone lets check-ins in now (approved, and not waiting for confirmation) |
| `zone_settings` (POST) | admin, on the key phone | `site`, `reason` (5 to 1,000 characters); any of `zone_approver` (`project_manager`, the default, or `admin`), `outside_zones` (`review` or `refuse`), `zone_max_distance_km` (1 to 200), `drawn_needs_site_confirm` (P298: `1` (the default) or `0`, also `true`/`false`); only those sent change | `{ok, zone_approver, outside_zones, zone_max_distance_km, drawn_needs_site_confirm}`; `setting_invalid`, `site_unknown`, `not_allowed` (403), `reason_needed`, `phone_only` and the guard's codes |
| `propose_circle` (POST) | admin, the site's project manager | `site`, `label`, `latitude`, `longitude`, `radius_m`, `reason` optional (needed for an approval at once) | `{ok, zone, label, status, area_m2}`; `not_allowed`, `site_unknown`, `circle_invalid`, `area_too_small`, `area_too_large`, `zone_label_invalid`, `zone_label_taken`, `zone_limit_reached`, `zone_too_far`, `site_point_missing` |
| `propose_drawn` (POST) (P298) | admin, or the person holding an open invitation for the site (as `site_boundary_service.start`) | `site`, `label`, `points` (`[{latitude, longitude}, ...]` in order around the edge, at most `max_points`; a JSON text or a list), `signed`, `signature`, `request_id` (16 to 80 of `A-Z a-z 0-9 _ -`, or the `X-Request-ID` header), `token` optional, `reason` optional (needed for an approval at once) | `{ok, zone, label, status, area_m2, source: "drawn", site_confirmed: false, needs_site_confirm, counts, may_decide, request_id}` (`may_decide`: the person may approve this zone); a resend with the same `request_id` gets the first answer with `repeated: true` and makes no second zone; the same ID with other content `request_id_mismatch`; refusals keep nothing (the ID may be sent again): `request_id_needed`, `not_allowed`, `site_unknown`, `token_invalid`, `token_not_yours`, `token_used`, `token_cancelled`, `token_expired`, `zone_label_invalid`, `zone_label_taken`, `zone_limit_reached`, `drawing_off`, `points_invalid`, `point_invalid`, `too_few_points`, `too_many_points`, `boundary_crosses`, `area_too_small`, `area_too_large` (also `max_area_m2`: the limit now), `zone_too_far`, `site_point_missing`, `signature_needed`, `signature_invalid`, `signature_mismatch`, `signature_unavailable` |
| `decide_zone` (POST) | the site's zone approver (`zone_approver`), the admin always; on the key phone | `zone`, `decision` (`approve`, `reject`), `reason` (5 to 1,000 characters; `remarks`, the earlier name, is taken when no `reason` is sent) | `{ok, zone, label, status, area_m2}`; `zone_unknown`, `not_allowed`, `decision_invalid`, `zone_not_open`, `reason_needed`, `drawn_too_large` and `drawing_off` (P298, approving a drawn zone), `phone_only` and the guard's codes (`key_suspended`, `away_today`, `no_check_in`, `send_only`) |
| `retire_zone` (POST) | as `decide_zone` | `zone`, `reason` (as `decide_zone`) | the same; a retired zone is kept as history and lets nobody in; `zone_unknown`, `not_allowed`, `zone_not_open`, `reason_needed`, `phone_only` and the guard's codes |
| `invitations` (GET) | admin | `site` optional | `{ok, invitations: [{name, site, site_label, issued_to, issued_to_name, issued_to_role_word, issued_by, issued_by_name, issued_by_role_word, expires_at}]}`: the open walk invitations (issued, not expired), never the token's value; cancel one with `site_boundary_service.cancel_token`; `not_allowed` (403) |
| `people` (GET) | admin | `query` (2 characters at least; `%` and `_` match themselves), `site` optional | `{ok, people: [{user, name, role_word, department}], more}`: active employees with an enabled sign-in whose name or user ID holds `query`, at most 20, read with the caller's own ERPNext permissions (`frappe.get_list`); `user` is the user ID to pass to `site_boundary_service.issue_token(site, user)`; `role_word` at `site` when given; `department` the employee's department or null (to tell people of the same name apart; no contact details); `more` counts only enabled people; `query_too_short`, `not_allowed` (403) |

- **Site settings and their defaults.** `outside_zones`: a site saved before P215 has no value, which means `refuse`,
  so nothing loosens on migrate; a site created after it starts at `review`; the admin switches each existing site
  with `zone_settings` (the owner to confirm). `zone_max_distance_km`: a new zone's centre (a circle's centre, a
  walked zone's middle) lies within this distance of the site's point, or of its walked boundary's middle for a site
  without a point (`zone_too_far`; `site_point_missing` without either); default 30.
- **Zone decisions follow the key-phone rule (P172; owner review on #319).** `decide_zone`, `retire_zone` and
  `zone_settings` are approvals under `presence.guard` (refused `key_suspended`, `away_today`, `no_check_in`,
  `send_only` as every approval), from the person's key phone only (`phone_only`, from a computer, a tablet or an
  Apple sign-in), with a reason of 5 to 1,000 characters (`reason_needed`). Each is recorded in the Activity Log
  (subject `site-zone`, with the reason); the zone keeps the reason in `decision_remarks`.
- **A zone proposed by someone who may approve it is approved at once** when the proposal also meets that rule (the
  key phone, a `reason`, the guard passed; `propose_circle` and a zone walk's `close` take `reason`); otherwise it
  waits as `Proposed`, so proposing from a computer still works. Only `no_check_in`, `send_only` and
  `signature_needed` (no `X-Signed-Decision` came with it, or an empty or malformed one) from the guard leave it waiting; any other refusal of the
  guard (`away_today`, `key_suspended`, a signed decision that does not hold: `signature_invalid`,
  `signature_mismatch`, `signature_expired`, `signature_used`, `key_check_unavailable`) refuses the proposal itself and
  nothing is kept. The plain signature of a drawing or a walk (`signed`, `signature`) is not a signed decision: the phone
  app sends no `X-Signed-Decision` with `propose_drawn` or `close`, so while signed decisions are on such a zone waits
  also with a `reason`, and is approved with `decide_zone`, unless it was signed as an approval too (next point). When approved at once, the admins get an Inbox notice
  (`inform`, "A new zone of a site is in use."). Otherwise it waits, and the site's zone approvers (for `admin`: the
  enabled System Users holding System Manager) get an Inbox decision (`decide`, reason `approval`, record
  `Field Site Zone`). Neither carries a name or a number.
- **One fingerprint for a new zone and its approval (owner, 24 December 2026, #225).** `propose_drawn` and a new zone's
  `close` also take a drawing or a walk signed as an approval, only where `zones` answers `approve_signed`: the same
  `signed` JSON with these fields added, under a first line of its own, so a plain signature never counts as an approval:
  - the first line is `unformat-drawn-zone-approve-v1` for a drawing, `unformat-boundary-approve-v1` for a walk;
  - `label` (the zone's name as sent; a drawing has it already), `reason` (as sent, without the spaces around it),
    `signed_at` (the phone's clock, ISO 8601 with its offset) and `clock_offset_s` (left out when not known), the last
    two as in `X-Signed-Decision`.

  It is checked like the plain one, and the name and the reason must be what was sent: anything else is refused whole
  (`signature_invalid`, `signature_mismatch`). Signed within `decision_signature_seconds` of the server's clock, it
  stands in for the signed decision, for this one zone only: the person must still be allowed to approve it, on the key
  phone, and a suspended key (`key_suspended`), a day away (`away_today`) and today's check-in (`no_check_in`: the zone
  waits) count as for any approval. Earlier, later, or with a time that cannot be used, the zone is kept as `Proposed`
  and the guard is not asked, so a drawing sent late never ends a person's sessions. It counts once: a drawing by its
  `request_id`, a walk by its session. For the site's edge or a confirming walk it is refused `signature_mismatch`, and
  the walk stays open. A walk closed again under a new `zone` name needs a new signature.
- **A check-in or team mark outside every zone** (an own check-in or its correction, a supervisor's capture, the face
  queue, a face phone's offline sync): at a site whose `outside_zones` is `review` it is kept with `outside_zones:
  true` and `outside_fence: true` in the answer and on the entry (`entry`, `approvals`), and goes to the site's
  approvers ("Self check-in outside the site's zones: please review"); at `refuse` it is refused `outside_fence` as
  before. The location must still be real and accurate enough. Such an entry is never approved by itself, and
  `review_many` does not approve it in a batch: its result is `{name, ok: false, skipped: true, code:
  "review_one_by_one"}` and the entry is approved with `review` on its own. A team mark carries the mark from its face
  capture to its entry. A check-out outside every zone is refused `outside_fence` at both settings (the automatic
  check-out closes the day).
- **A project manager's own check-in or check-out** inside any approved zone is at the site (not away, no HR
  confirmation); between the zones it is away, as before.
- **A zone walk** (`site_boundary_service.start` with `zone`): `close` takes an optional `zone`, a new name. When the
  name was taken or the site's zones were filled meanwhile, the walk stays open (`zone_label_taken`,
  `zone_limit_reached`, `zone_label_invalid`, each with `walk_open: true`; the same codes as `start` and
  `propose_circle`) and the walker closes it again with a new `zone`; a walk too far from the
  site is refused (`zone_too_far`).

- **A zone drawn on the map (P298).** The corners are tapped on the site's map (see "Site map"); the same shape checks
  as a walk apply, without a GPS accuracy (a drawn corner keeps `accuracy_m` null). **One signature**, by the key
  phone's key, as a walk's: `signed` = base64url of UTF-8 JSON `{user, site, label, request_id, points: [[seq,
  latitude, longitude], ...]}` (`seq` 1..n, the values exactly as sent in `points`, `label` as sent), `signature` =
  ECDSA P-256 / SHA-256, base64url, DER or r‖s, over `unformat-drawn-zone-v1` + "\n" + the decoded bytes of
  `signed` (a walk's signature never passes here, nor this one for a walk). It goes to the site's zone approver as any
  proposal; an invitation is used up by it. **A drawn zone starts not confirmed on site.** It is confirmed by a
  corner walk (`site_boundary_service.start` with `confirm`), or by an own check-in kept inside it (within `margin_m`)
  by its drawer or one of the site's project managers, with a location at least as accurate as a walked point
  (`point_accuracy_m`); a check-in confirms the shape as drawn. When that check-in is
  rejected later (by the approver, HR or the admin), a zone in use always goes back to not confirmed on site, until a
  later check-in or a corner walk confirms it. A drawing is at most
  `drawn_max_area_m2` large (Phone App Settings, default 200,000 m²; `area_too_large`, with the limit as `max_area_m2` in the
  answer, so the phone names it in hectares: whole, else at most two decimals, rounded down), a walk `max_area_m2`; `decide_zone`
  does not approve one over a limit lowered since (`drawn_too_large`). A limit that cannot be used switches off drawing
  only (`drawn_zones` null, `drawing_off`). **Per site, `drawn_needs_site_confirm`** (admin, on
  the key phone, `zone_settings`; default `1`): while it is on, a drawn zone that is not confirmed lets nobody in,
  even when approved (`counts: false`): the fence is as if it were not there. A check-in is then checked against the
  site's other approved zones (and its walked boundary), or, at a site with none, its point and radius as before;
  outside them it follows `outside_zones` (kept for the approver's review with `outside_zones: true`, or refused
  `outside_fence` with that code), never dropped. `0` lets an approved drawn zone count at once. Walked zones and circles are unchanged.

## Site map (P298)

Method path `erpnext_drive_integrations.custom_hr.site_map.<call>`. One map file per site, made by
`tools/site_map/make_site_map.py` (a Sentinel-2 picture as JPEG tiles, zoom 10 to 16 by default, shaded with the
Copernicus DEM; building outlines in the metadata) as a PMTiles v3 file, kept as a private File attached to nothing and
owned by Administrator; the Field Site names it. A refusal answers HTTP 409 `{ok: false, code, message}`; a permission refusal 403 `not_allowed`.

| Call | Who | Takes | Answers |
|---|---|---|---|
| `site_map` (GET) | admin, the site's people | `site` | `{ok, site, map}`: `map` null when the site has none yet (the app offers the walk), else `{version, made_at, url, bounds: [west, south, east, north], min_zoom, max_zoom, scene_date, credit, size_bytes, sha256}`; `url` is `site_map_file` for this site; show on the map at all times "Contains modified Copernicus Sentinel data <year>", with the year from `credit`, and the whole `credit`, word for word, one tap away under "Map data" (a `credit` without that sentence: the whole of it on the map; agreed: owner, 24 December 2026, #225, 8029228636); on a map too low for that (small screens with large text) at least its first whole line, underlined, and a tap opens all of it (agreed: owner, 25 December 2026, #225, 8062644230); `site_unknown`, `not_allowed` (403) |
| `site_map_file` (GET) | as `site_map` | `site` | the file's bytes (`application/octet-stream`, a download named `site-map-<version>.pmtiles`, `Cache-Control: no-store, private`, `X-Content-Type-Options: nosniff`); check it against `sha256`; `map_missing`, `site_unknown`, `not_allowed` (403) |
| `upload` (POST) | the map-maker only: header `X-Site-Map-Token` | `site` (query); the whole PMTiles file as the request body (`application/octet-stream`) | `{ok, site, version, sha256, size_bytes}`; the version goes up by one and the previous file is removed; `not_allowed` (403; also when no token hash is set), `map_too_large` (413), `site_unknown`, `map_invalid` (not PMTiles v3, tiles that are not JPEG, metadata that cannot be read or unpacks to more than 8 MB, bad bounds or zooms), `map_credit_missing` (the metadata's `attribution` must hold "Contains modified Copernicus Sentinel data"), `map_wrong_place` (the bounds do not hold the site's point) |

- The file's metadata (gzip JSON) carries `attribution` (the full credit), `scene_id`, `scene_date`, `cloud_cover`,
  `buildings` (a GeoJSON FeatureCollection of outlines, `height_m` when known), `buildings_source`, `terrain_source`,
  and when the map-maker could add them (each may be missing): `roads` (a FeatureCollection of LineStrings, property
  `class`: `major`, `minor` or `path`), `water` and `green` (FeatureCollections of Polygons; the app draws all three), `streets_source`,
  `heights_source` (whose model estimates the heights are),
  `made_by`, and `elevation_min_m` / `elevation_max_m` when the ground was read.
- The upload token opens nothing but `upload`: it is not a Frappe sign-in. The site config `custom_hr_site_map`
  keeps only its SHA-256 (`upload_token_sha256`); `max_mb` (default 25, 1 to 256) is the largest file `upload` keeps.
  Frappe reads the whole body before `upload` runs, so the real limits are also Frappe's `max_file_size` (default
  25 MB) and the frontend's body limit (nginx `client_max_body_size`). The default of 25 matches them; do not
  raise `max_file_size` or the frontend's limit for the maps, because that raises the largest body of every route
  that is open without a sign-in too. A site's map is a few MB. The
  map-maker reaches the ERP directly on the server's private side (MD, 21 December 2026). `upload` refuses a caller
  who is signed in or whose request passed the sign-in gateway (`X-authentik-username`), and every request whose path
  is not exactly its own `/api/method/...site_map.upload` (`not_allowed`, 403), so Frappe's `cmd` form never reaches
  it, in the query or in the body. That check is the real guard: only the gateway's bearer route excludes the upload
  (`!PathRegexp(site_map\.upload)`, and `!QueryRegexp(cmd)` for a `cmd` in the query). The routes open without a
  sign-in (the token endpoint, the phone's sign-up, the vendor check, file links, the chat webhook) and the phone's
  report upload take a request with a `cmd`, and the gateway never sees one in a body. Tests evaluate every gateway
  route against the upload's own paths, and the server's refusal on every path a route takes. The map-maker never
  follows a redirect (the token would go with it) and says to use the private address.
- No map file is public: it is private, attached to nothing and owned by Administrator, so no file rule gives it to
  anyone; the app reads it through `site_map_file` only, after the site check.

## Site entry and exit times for a missed check-in (P288; owner, 17 December 2026)

The owner's words: "this is not tracking. ignore where he goes and what he does. only record in and out of the fence..
only to support his missed attendance claims". The key phone of a person who checks themselves in records, with the
phone's own geofencing, only when it enters or leaves the circle of one of the person's own `check_in_sites`
(`latitude`, `longitude`, `radius_m`), only inside one of the site's shifts widened by `fence_shift_margin_minutes`,
and only while the owner's setting `fence_times` is `yes` and the person accepted version 6 or later of the face and
attendance agreement (their Active Biometric Consent). `bootstrap` answers `fence_times` (true or false) for exactly
that: the app registers nothing while it is false. No position is sent or kept. Kept `fence_keep_days`
(default 45, at most 90), then deleted by a daily job (`fence_times.purge`). Guide: `docs/guides/fence-times.md`.

### `fence_event` (POST)

| Argument | Required | Meaning |
|---|---|---|
| `site` | yes | one of the person's own `check_in_sites` (`not_your_site` otherwise) |
| `kind` | yes | `entered` or `left` |
| `at` | yes | when the phone saw it, ISO 8601 on the phone's clock (as a late save's `made_at`) |
| `clock_offset_s` | no (0) | server minus phone, as a late save |
| `accuracy_m` | no | the accuracy the phone reported, metres; an unusable value is kept empty, never refused |
| `request_id` | yes | the client ID: a resend gets the first answer (`request_log.once`), a resend with other content `request_id_mismatch` |
| `mock` | no (0) | 1 when the phone said the location was made up (a mock location app); refused `mock_location`. The phone drops such a crossing itself too |

Only from the key phone: its own sign-in or the send-only token it holds (`fence_event` is in the token's calls; it is
not signed by the phone key, because nobody is at the phone when it crosses a fence and every key signature needs a
fingerprint, as for `phone_heartbeat`). Answers only `name`: the answer is kept with the request ID (App Request) and
carries no time. Refusals: `fence_times_off` (403), `phone_only` (403), `mock_location`, `not_allowed` (403: no Active
Employee, or a field worker, who is marked by the supervisor), `agreement_needed` (403: agreement version 6 not
accepted), `not_your_site` (403), `outside_shift`, `fence_invalid`, `time_invalid`,
`time_future`, `too_old_to_save` (older than `late_save_max_days`), `clock_invalid`. Nothing is kept on a refusal;
the phone drops a refused event and keeps one that got no answer.

### `fence_claim` (POST): "I was at the site but missed my check-in"

`day` (YYYY-MM-DD, not in the future, within `fence_keep_days`), `reason` (5 to 1,000 letters), `request_id`. The
person's own Frappe HR **Attendance Request** (`reason` On Duty, that one day, the reason as its `explanation`), saved
as a draft as the signed-in person under Frappe HR's own permissions. It is decided where Attendance Requests are
decided: today HR on the Desk (Frappe's Submit), on the phone by the approver on record once P283 is merged; nothing
is accepted by itself. No copy of the times is written on the request. Answers `name`, `day` and `events` (the
person's own fence times of that day, as `fence_day` lists them, read again for every answer: only `name` and `day`
are kept with the request ID). The daily job also deletes the kept request IDs of `fence_event` and `fence_claim`
older than `fence_keep_days`. Refusals: `fence_times_off`, `not_allowed`, `agreement_needed`,
`day_invalid`, `day_too_old`, `reason_needed`, `reason_too_long`, `checked_in_that_day` (an own check-in that day that
was not rejected), `duplicate` (an Attendance Request for that day that is not cancelled), and Frappe HR's own.

### `fence_day` (GET): the times of a day under review

`employee`, `day`. Only for a day the person claimed through `fence_claim` and whose Attendance Request still waits (a
draft for exactly that one day, as the claim's kept answer names it; a draft anyone else made, or one whose dates were
changed afterwards, does not count; `not_under_review` otherwise), and only to HR (HR Manager, HR User) and the person's shift request approver on record
(the Employee's `shift_request_approver`, else their department's), never to the person themselves (`not_allowed`).
Answers `employee`, `day`, `claim` (the Attendance Request) and `events`, oldest first: `site`, `site_label`, `kind`,
`at`, `accuracy_m` (null: not reported) and `received_at` (an event that arrived long after its time is weaker
evidence). Refusals: `not_found`, `day_invalid`, `day_too_old`, `not_allowed`, `not_under_review`.

## Not on this page

`move` and the admin's setup calls (`setup_options`, `create_shifts`, `save_site`, `unassigned`, `enroll`) are in
`api.py`. **Nobody moves workers directly** (owner, 1 December 2026; P159): teams are requests (see "Team requests
and the approval screen"). `move` with `Ongoing`, by the project's HR Exec, the HR Head or the admin, makes team
requests and moves nobody until they are approved (`moved: []`, `requested[]`, `pending: true`); `This shift` is
refused (`shift_moves_off`); a supervisor, an engineer or a project manager is refused (403, `not_allowed`).
`enroll` makes first-team requests the same way.

**A project manager anywhere is one everywhere (G1; owner, 1 December 2026).** A person who is an enabled project
manager (approver) of any enabled site marks nobody (`save_capture`, `face_capture`, `face_identify`), registers no
face (`face_enrol`, whatever other roles they hold, HR and admin included), asks for no re-registration and gets no
face files on their phone (`face_phone_challenge` and `face_phone_register` answer `face_part_not_granted`; a phone
already registered loses its face part at its next contact), at any site. Refused with 403 `not_allowed`: "A project
manager approves and does not mark attendance or register faces, at any site." `bootstrap` answers `supervisor` and
`verifier` false at every site for them. Their own check-in and their approvals are unchanged. For the release:
`bench --site <site> execute erpnext_drive_integrations.custom_hr.service.project_managers_who_mark_anywhere` lists
who is a project manager at one site and a supervisor or engineer at another. Nobody moves a worker, within a site or
between sites: every team change is a team request (P159), and `enroll` asks for a new worker's first team. `save_site` refuses a site where one person is the project manager and
a supervisor or engineer (`pm_also_marks`). Other ERPNext approvals use Frappe's own
`frappe.model.workflow.get_transitions` and `apply_workflow`; those take no request ID and no revision from us yet.

## The owner and the administrators (P398; owner, 25 December 2026)

Method path `erpnext_drive_integrations.custom_hr.owner_api.<call>`. New calls: an app that does not know them works as
before. Everything a person sees comes from the server: a refusal and some answers carry the agreed `text`; a refusal
whose message is only its code has no agreed text yet, and the app shows its general "not possible" line for it.
Every POST of a signed-in person takes `request_id`, is signed by the phone key (`X-Signed-Decision`, as an approval) and
is made in the app itself on the key phone (`phone_only` otherwise). "Approval" below: the day's rules hold too (check-in,
not away). The owner's own calls do not hang on them, so nobody can lock the owner out by marking them absent. With
`decision_signature` switched off the calls signed by the owner answer `signature_needed`.

### The screens and their calls

| Screen | Call | Takes | Answers |
|---|---|---|---|
| Profile: what am I | `owner_state` (GET) | | `owner`, `administrator`, `named` (asked to become the owner), `has_owner`, `owner_name`; for the owner also `to_confirm`, `master_password` (true once made), `master_password_at` (28 December 2026: when it was last set, the site's own time without a zone; null: none, or set before this field came), `recovery_mail`, `face_ready`; `named_user`, `named_name` for who may take a naming back; `list_to_confirm` (27 December 2026). For the owner and the person named: `signin_administrator` (28 December 2026; true: this person also administers the sign-in service, so no way of "Getting ownership back" can give them a new phone; false; null: not known at the moment). For the person who may confirm, whenever there is no confirmed owner now (27 December 2026; since 28 December also when there was one before and the record was rebuilt or the ownership taken back on the server), also when it is empty: `roles_to_go` (a list of `user`, `full_name`, `roles`: which administrators lose which roles by it; `line`: the agreed sentence for this row, to be shown as it is) and `no_hr_head_then` (true: nobody is HR Head after it) with `no_hr_head_line` (its agreed sentence, null when it is false). Show the lines before `owner_confirm`. Not sent when a confirmed owner passes the ownership on, although `owner_confirm` takes the same steps then |
| An administrator names the owner (only while there is none) | `owner_name` (approval) | `user` | `code`, `user`; ends by itself after 7 days |
| Take the naming back (an administrator, the owner, or the person named) | `owner_name_withdraw` | `user` (28 December 2026, the app must send it: the person whose naming is taken back; `named_user`, or oneself) | `code`; `request_too_old` when somebody else is named by now. A call without `user` takes back whichever naming stands, as before |
| "Make your master password" (text `make_password`), for the person named, and for the owner of the site config (`to_confirm`) | `owner_confirm` | `master_password` | `code` and the fields of `owner_state` |
| The owner passes it on; the next one confirms with `owner_confirm` | `owner_pass_on` | `user` | `code`, `user` |
| The owner: a new master password | `owner_password_set` | `master_password` | `code` |
| The owner: a recovery email (text `add_mail`) | `owner_mail_set`, then `owner_mail_confirm` | `address`; `code` | `code` `mail_code_sent` with `text`; `code` |
| The owner: accept the face registered for me (while `face_ready` is false, and before the project manager's confirmation puts a new one in use) | `owner_face_accept` | | `code`, `waiting`, `face_ready` |
| Administrators | `administrators_list` (GET) | | `items` (`user`, `full_name`, `own`, `administrator`, `owner`, `enabled`, `paused`, `paused_at`, `paused_by_name`, `paused_reason`, `may_remove`, `may_lift`, `may_pause`), `count`, `may_add`, `may_leave` |
| The owner adds or removes one | `administrator_add`, `administrator_remove` | `user` | `code`, `user`; remove also `owner_is_administrator` |
| Step down | `administrator_leave` (approval) | | `code`, `owner_is_administrator` |
| Emergency pause | `administrator_pause` (approval) | `user`, `reason` (5 to 1,000 characters) | as `person_block` (also the step `chat`), with `paused` |
| The owner lifts it | `administrator_lift` | `user` | `code`, `user`. After `signin_service_error` the owner's decision is stored all the same: the person stays paused for now, and the lift finishes by itself once the sign-in service answers. An app must not say "nothing was changed" for this answer |

### Getting ownership back

1. **The new phone** does the ordinary re-key: `rekey_request` (with the address the owner signs in with), `rekey_cue`,
   `rekey_face`. The day's numbers per person do not hold for the owner; those per phone and network address do. After `face_matched` it calls
   `owner_recover_state`; `not_found` means "not the owner": go on as for everybody (`status`).
2. `owner_recover_*` (POST, **open**, no `request_id`): each takes `signup_id` and `install_id` of that re-key, is limited
   as `status`, and answers `state`:
   - `choose`, with `ways` in the agreed order: `old_phone`, `master_password`, `recovery_email`, `vote`;
   - `face_needed`: the face check is older than an hour, or the 24 hours are over: `rekey_cue` and `rekey_face` again
     with the same `signup_id`, then `owner_recover_state`;
   - `voting` (`votes`, `needed`); `waiting` (`text`, `accepted_from`); `stopped` (`text`);
   - `accepted`: go on with `status`, which gives the invitation.
3. The ways: on the **old phone** the owner calls `owner_new_phone_accept` (signed). `owner_recover_password`
   (`master_password`): then 24 hours (`waiting`, with `text`; since 26 December 2026, at once before; `request_running`
   while another way runs); five wrong ones close it for an hour. `owner_recover_code_send`, then
   `owner_recover_code` (`code`, 8 digits, 15 minutes, five tries, five mails a day): then 24 hours.
   `owner_recover_vote_ask`: the administrators are asked; enough votes start the 24 hours. From the start of the 24 hours the request
   lives until a day after their end (`accepted_from`), also when that is later than the `expires_at` of `rekey_request` or `status`: go by `owner_recover_state`. An
   owner who also administers the sign-in service is refused at the first step of every way: `signin_admin_account` (28 December 2026); so is one
   without an active account there under their mail address: `no_signin_account`. While that service does not answer, or shows us nobody at all, the way begins. After a lost answer the app
   asks `owner_recover_state` first and never sends a password or a code again by itself.
4. **An administrator, or the owner's old phone:** `owner_recovery_pending` (GET): `running`, `state`, `text`,
   `accepted_from`, `votes`, `needed`, `may_vote`, `may_stop`, and always `stops`, the last ten stops, newest first
   (`by`, `by_name`, `at`): show them, so nobody stops the owner unseen. For an administrator `running` is also false
   while a phone waits that the old phone accepted. `owner_recovery_vote` (approval): `votes`, `needed`,
   `reached`; `not_found` when nothing waits for a vote, or the request has ended. `owner_recovery_stop`: `code` `stopped`, `text`; also between the acceptance and the new phone's key. An
   administrator stops only a request with 24 hours; one the old phone accepted at once answers `nothing_to_stop` to everybody but the
   owner. No administrator, project manager or HR refuses or undoes the owner's re-key (`actions` is empty).
   Nothing here names the way, nor that there is a master password.

### Who is installed: heads, HR Head, administrators (27 December 2026; the phone app has no screen for it yet)

Method path `erpnext_drive_integrations.custom_hr.installed.<call>`. For the owner, and before the handover for the first administrator; everybody else gets
`owner_only`, a paused administrator `admin_paused` from every one of these calls. The start answer (`bootstrap`) says with `chooses_heads` (true or false) whether to show the page; missing means no.
These calls are not yet in the list the `contract` number is made of (`contract.py`), so the number did not change: the app's own change adds them with its screen.

| Call | Takes | Answers |
|:--|:--|:--|
| `installed_list` (GET) | nothing | the fields of the next table |
| `installed_choices` (GET) | nothing | `code`, `people`: `user` (what `installed_give` takes), `full_name`, `department` (its record name, or null), `sign_in_name` (or null until the person has signed in once), `head_until_handover` (new; true: chosen as head of a department now, by whoever asks, this person ends as one at the handover, as `until_handover` in the list says it afterwards: an administrator by whichever account, or only at the sign-in service; false once there is an owner, and for whoever the person already named as the owner chooses; missing means not known), enabled accounts only; `departments`: `name` (what `installed_give` takes) and `label` (what to show) |
| `installed_give` (POST, signed) | `user`; `role`: `administrator`, `hr_head` or `department_head`; `department`: only for `department_head`; `request_id` | `code` `done`, `user`, `role` |
| `installed_take` (POST, signed) | the same | the same; an administrator taken off by the owner: also what `administrator_remove` answers |
| `installed_confirm` (POST, signed) | `mark` of the list that was shown; `request_id` | `code` `done`; `request_too_old`: the list changed since, read it again ("The list has changed. Please look again. Nothing was changed.") |

| `installed_list` answers | What it is |
|:--|:--|
| `code` | `done` |
| `items` | one row for each role a person holds, as below |
| `to_confirm` | true for an owner who has not confirmed the list yet |
| `mark` | goes back with `installed_confirm` |
| `no_hr_head` | true: no HR Head is there: the account is off, or the staff record says that they have left (its state, or a leaving date that has passed) |
| `handover_done` | false until the first owner has confirmed |
| `both_until_handover` | the caller's own account while they may choose themselves as HR Head although they are an administrator (show "Until the handover only."), else null |
| `setup_line` | for the first owner until they confirm the list: one line on what was done during set-up without a message, or "What was done during set-up could not be counted completely. Call the person who runs the server.", else null |
| `merged_lines` | new, for the owner until they confirm the list: one sentence for each department that became part of another ("Stores is now part of Accounts. Its head was taken off. Please look at the list again."); missing or empty means none. While it is not empty show these instead of the question about people chosen before |
| `setup_uncounted` | the parts that could not be counted or read; `setup_line` says it for what was done during set-up, for `areas` show nothing |
| `no_top_line` | for the first owner until they confirm the list: one line naming the departments without a head and the projects without a project manager, else null (its wording is proposed) |
| `ended` | for the owner until they confirm the list: who ended as a head at the handover, each `user`, `full_name`, `department`, `at`: administrators, by whichever account, whom no owner had chosen, and what the first administrator had chosen for themselves; else empty |

| A row of `items` | What it is |
|:--|:--|
| `role` | `administrator`, `hr_head`, `department_head` |
| `user`, `full_name` | the account and the name |
| `department` | the record name for a head, else null |
| `by`, `by_name`, `at` | who chose them and when (the site's own time); null from before this rule; `by_name` also null when it was done on the server |
| `enabled` | whether the account is on |
| `left` | new; true: the account is on, but the staff record says that the person has left (its state, or a leaving date that has passed); never the owner. Show nothing yet: its words are not agreed |
| `owner` | whether it is the owner's account |
| `unknown` | true: holds the role, but the record does not know them (given in the database) |
| `both_roles` | the account of the same person in the other role (their own when one account holds both), or null |
| `until_handover` | true for one person who holds both while the site is set up, and for a head who ends at the handover: an administrator by whichever account, or what the first administrator chose for themselves; not what the person already named as the owner chose |
| `same_name` | true: an administrator and an HR Head have the same name; it may be two people |
| `was_hr_head` | true: the HR Head's role was taken off this administrator |

They stand in `custom_hr/installed.py`. `owner_state` answers `list_to_confirm` to the owner while the list waits; it blocks nothing. Refusals beside those of
`administrator_add` and `administrator_remove`: `two_roles` (an administrator is never the HR Head, with a second account neither, the owner neither). The texts of
the screen are in the guide, section 3a. The person who was chosen or taken off gets `access_changed`; `access_number` changes for a head of a department too.

### Who can see a department, a project or a group (27 December 2026; the phone app has no screen for it yet)

| What | Call | Sends | Answers |
|:--|:--|:--|:--|
| My areas, for a head, a project manager, the HR Head (groups) and the owner (groups, only the HR Heads in them) | `team_tasks.areas.areas_list` (GET) | | `on` (false until the owner switched the rule on: `areas` is empty, show nothing); `areas`: `kind` (`department`, `project`, `group`), `area`, `label`, `people` (`user`, `name`, `by`, `at`), `waiting` (`user`, `name`: the first day's list, or let into an area merged into this one), `placed` (`user`, `name`: a record puts them here since the rule is on; it opens nothing before a yes), `history` (`act`: `in`, `off`, `no`, `over`, and `own` or `not` when a place from the records was confirmed or not; pass over any other; `name`, `by`, `at`); `people`: whom one may let in (`user`, `name`, `owner_decides`); `rooms` (HR Head and owner): chat rooms a new record would open (`area`, `label`, `mark`, `departments`, `projects`, `sites`). `at` in seconds. Kind `manager` (`area` is the project; the owner, before the handover the first administrator): new project managers, only `placed`. Kind `level` (`area`: `top`, `pm` or `supervisor`; the same people answer): people without a department whose designation has that level, only `placed`. Kind `group` with an `area` that begins with `site:`: a field site of no project, only `placed`. Empty `areas`: show nothing |
| Let somebody in | `team_tasks.areas.area_let_in` | `kind`, `area`, `user`, `request_id` | `code`: `done` |
| Take somebody out | `team_tasks.areas.area_take_back` | the same | the same |
| Answer the first day's list | `team_tasks.areas.area_answer` | `kind`, `area`, `yes` and `no` (lists of `user` from `waiting`), `request_id` | the same; all or nothing |
| Confirm who a record puts here | `team_tasks.areas.area_answer` | the same with `of` = `placed` and users from `placed` | the same |
| Confirm what a chat room belongs to | `team_tasks.areas.area_room` | `area` and `mark` from `rooms`, `request_id` | the same; `request_too_old` when the records changed since |

**The app version that has the screen calls `areas_list` once at each start; a version without it never does.** By that the server knows that the
owner's phone has the screen, and lets the owner switch the rule on (Phone App Settings, `areas_by_top_person`; refused `area_no_screen`).

The four POST calls are signed decisions and need signal. Refusals beside those of a signed decision: `area_head_only`, `area_manager_only`,
`area_hr_head_only` (with their sentences), `area_not_on`, `owner_only`, `area_not_for_yourself`, `area_already`, `area_not_in`, `person_inactive`, `not_found`,
`request_too_old` (read the list again), `server_only`.

### One personal record (27 December 2026)

Method path `erpnext_drive_integrations.custom_hr.personal_api.<call>`. The page "Read one personal record" of the owner and of an HR Head who is no
administrator: show it when the start answer says `answers_personal_records`. An administrator asks on the computer; one of these two answers here.

| Call | Takes | Answers |
|:--|:--|:--|
| `owner_data_list` (GET) | | `code`, `waiting` and `open` (rows as below), `minutes` (how long an approved record stays open, at most 60), `messages`; for the owner also `roles`, `kinds`, `days`, `most_days` (else `{}`, `[]`, null, null) |
| `owner_data_decide` (approval, signed) | `case`: the row's `name`; `approve`: `1` or `0`; `hold_back`: only with `approve` 1, why the person should not be told yet (5 to 1,000 characters), left out for "tell them"; `request_id` | `code`, `case`, `state` (`Open` or `Refused`); with `Open` also `until` |
| `message_hold` (approval, signed; the HR Head who answers for the record, or the owner) | `case`; `reason` (5 to 1,000 characters): why the person should not be told yet; `request_id` | `code`, `case`. Only while `hold` of the case's row in `messages` is null: the owner is asked. The owner's own word counts at once |
| `message_decide` (approval, signed; the owner alone) | `case`; `hold`: `1` (yes, hold it back) or `0` (no, tell them); `request_id` | `code`, `case`, `until` (how long it is held back; null when the person is told: at once, or when the record is read for the first time) |
| `owner_data_end` (POST, not signed: it only takes away) | `case`, `request_id` | `code`, `case`, `state`. Ending one that is over already answers the same |

A row of `waiting` (what this person answers) and `open` (the owner: everything open; an HR Head: the single records). One whose time
is over is not in the list any more:

| Field | What it is |
|:--|:--|
| `name` | the case: `case` of the other calls |
| `kind` | `record`, or `window` (only in the owner's `open`) |
| `state` | `Waiting` or `Open` |
| `administrator`, `administrator_name` | who asks: the account and the name to show |
| `whose` | the name of the person whose record it is. Null when it is about several people or about somebody unknown, in a row that somebody else answers, and for a window |
| `person_is` | only in `waiting`: `left` (the staff record says that the person has left) or `asker` (they count as the one who asks: the same account, mail address or number). The person is not told then. Null otherwise, and when it is about several people or somebody unknown. Show it before the yes, in these words (agreed by the owner, 27 December 2026; `{whose}` is `whose`, `{name}` is `administrator_name`): `left`: "{whose} has left. They will not be told."; `asker`: "By the staff record, {whose} is the same person as {name}. Nobody will be told." An unknown value like null |
| `may_end` | only in `open`: whether **this** person may end it; the same check as `owner_data_end`, also where `whose` is null. Show the button by this field alone |
| `reason` | what the administrator wrote |
| `record_type`, `record_name` | the kind of record ("Salary Slip") and its ID; null for a window |
| `data_kinds`, `days` | a window's kinds ("employees, pay") and days; null for a record |
| `creation`, `opened_at`, `ends_at` | when it was asked, opened, and ends: the site's time, no zone; null while not yet |
| `closed_at`, `closed_because` | always null here |

`messages`: whom an approved case was not told yet: `case`, `whose`, `administrator_name`, `read_at`, `hold` (null, `asked`, `held`), `hold_by`, `hold_reason`,
`hold_until`, `question`, `line`. **The owner's question:** where `question` is not null, show `line` (the whole sentence, ready), `hold_reason` under it, and Yes and No:
`message_decide` with `hold` `1` and `0`. `question` is `hold` (an HR Head asks) or `longer` (the days are over); both fields are null for everybody else. An unknown value
like `hold`. **Without an answer** the person is told: to `hold` when the case is over, an hour at most after it was opened, and up to ten minutes later; to `longer` 7 days
after it was first asked. How long a yes holds is the owner's setting `mailbox_hold_days` (14; 1 to 90).

**The alert.** A question comes as every other approval does: kind `approval`, no `about`, a `mark`, and nothing that says whose record, who asks or what waits. In
`notifications.api.waiting` its item has `doctype` `Personal Data Case`, `docname` (the case), `reason` `approval`, `state` `Waiting`: open this page, never
`approval`. It is reminded as every decision, and leaves the phone when somebody answered, the administrator took the question back, it is 7 days old, or this
person may not answer it any more.
**The owner's question about a message** comes the same way, with `state` `Hold`: open this page at the row of `messages` with that `case`.

Refusals: `message_hold`: `phone_only`, `signature_*`, `hr_head_only`,
`owner_only`, `own_request`, `administrator_no_approval`, `reason_needed`, `case_unknown`, `case_closed` (the person was told, or it is held already), `signin_service_error`, and those of every
approval. `message_decide`: `phone_only`, `signature_*`, `owner_only`, `case_unknown`, `case_closed`, and those of every approval. `owner_data_list`: `phone_only`, `owner_only`, `administrator_no_approval`. `owner_data_decide`: `phone_only`, `signature_*`, `hr_head_only`,
`owner_only`, `own_request`, `administrator_no_approval`, `case_unknown`, `case_closed` (somebody answered already, or it is over: read the list again),
`record_not_found`, `administrator_unknown`, `reason_needed`, `signin_service_error`, `server_only`, and those of every approval (`no_check_in`,
`away_today`). `owner_data_end`: `phone_only`, `case_unknown`. `hr_head_only`, `own_request` and `no_hr_head` have their agreed text; the message of the others here can be only the code.

**On the computer.** The calls of an administrator for one record. `ask`, `mine` and `read` answer only on the administrator's own computer, signed in there with
the key phone (`computer_only`, `sign_in_again`); `finish` answers from anywhere, because it only takes away. No page uses them yet.

| Call | Takes | Answers |
|:--|:--|:--|
| `ask` (POST, 20 an hour) | `record_type`, `record_name` (the record's own ID), `reason` (5 to 1,000 characters) | `code`, `case`. A try with an ID that does not exist is written in the record of what administrators do |
| `mine` (GET) | | `cases`, newest first: the administrator's own questions and windows, with the fields above but `whose`, `person_is` and `may_end`, and those below |
| `read` (POST, 120 an hour) | `case` | `code`, `case`, `record_type`, `record_name`, `whose` (the person's name; null for several people or somebody unknown), `until`, `left_s`, `fields`: each `label` with `value`, or with `rows` for a table. No files, pictures or passwords. Every read is written down, and the first one tells the person |
| `finish` (POST) | `case` | `code`, `case`, `state`. The question is taken back, or the record closes |
| `waiting` (GET) | | as `owner_data_list` without `code`, for the owner or an HR Head, on the own computer signed in with the key phone |
| `question` (POST, 30 an hour) | `case` | the yes of who answers it as a QR code, as `computer_change_start`; `computer_only`, `sign_in_again` |

| Field of `mine` | What it is |
|:--|:--|
| `state` | `Waiting`, `Open`, `Refused` or `Ended` |
| `until`, `left_s` | of what is open now: the end with its time zone, and the seconds left (count with these: the computer's clock may be wrong); else null |
| `closed_by`, `closed_by_name` | `you`; `other`, with the name of who refused or ended it; `system`: nobody answered for 7 days, the time was over, or the record became the owner's to answer for. Null while it waits or is open |

Refusals: `ask`: `administrator_unknown`, `computer_only`, `sign_in_again`, `answers_not_ready` (the phone app cannot answer yet), `reason_needed`, `record_type_not_personal`,
`record_not_found`, `case_waits_already` (this record waits for an answer, or is open for this person already), `no_hr_head`, `no_owner`, `own_request`, `signin_service_error`,
`server_only`, `limit_reached`. `mine`: `administrator_unknown`, `computer_only`, `sign_in_again`. `read`: those of `mine`, `record_not_found`, `case_closed`, `limit_reached`. `finish`: `case_unknown`.

### Refusals

Each has its agreed text as the message, beside the `code` (`owner_rules.TEXTS`; the texts and their groups are in the guide "The owner and
the administrators"): `password_weak`, `password_common`, `password_wrong`, `password_locked`, `owner_phone_needed`, `owner_only`, `not_allowed`, `phone_only`, `signature_needed`, `phone_not_confirmed`, `owner_exists`,
`owner_named_already`, `not_named`, `no_owner`, `several_owners`, `own_request`, `not_found`, `person_inactive`,
`already_admin`, `not_admin`, `last_admin`, `role_profile`, `already_paused`, `not_paused`, `admin_paused`,
`password_needed`, `mail_invalid`, `mail_not_outside`, `mail_not_sent`, `code_wrong`, `code_expired`, `code_limit`,
`way_not_available`, `request_running`, `request_too_old`, `already_voted`, `nothing_to_stop`, `face_needed`,
`face_not_usable`, `face_owner_only` (a face registered over the owner's), `owner_record_unreadable` (the kept record is
damaged: any call of an administrator, and every step about ownership, until the server repairs it). With the text they
had: `reason_needed`, `key_suspended`, `signin_service_error`, `stale_decision`, `account_rule`, `rate_limited`,
`not_available`, `install_id_invalid`, the approval's and the signature's. **Any call** may answer `admin_paused` (401: a
paused person; the app signs out) or `admin_not_confirmed` (403: the role was given around the owner). Desk and API
saves of accounts, roles, profiles, permissions and server code answer `owner_phone_only`, `leave_on_phone_only`,
`administrator_protected` or `server_only`. A download of a database backup answers `server_only` too.

## Mailboxes (P398; owner, 27 December 2026)

Who opens a second mailbox for whom. Method path `erpnext_drive_integrations.custom_hr.<module>.<call>`. New calls: an app that does not know them works as before. All only in the app on
the key phone (`phone_only`); every POST takes `request_id` and is signed (`X-Signed-Decision`, kind `approve`), and is not sent again late (`decision_too_old`). Show the screen when the
start answer says `decides_mailboxes`. The server checks every call again.

| Call | Arguments | Answer |
|---|---|---|
| `mailbox_access.mailbox_list` (GET) | none | the fields below |
| `mailbox_access.mailbox_open` | `mailbox` (address), `reader` (user), `reason` (a personal one: at least 5 letters), `emergency` 0/1, `successor` 0/1, `hold_back` (why the owner should hold the message back; optional) | `id`, `kind`, `until` (seconds, or null) |
| `mailbox_access.mailbox_close` | `id` | `code` |
| `mailbox_access.mailbox_share` | `mailbox` | `code` |
| `mailbox_access.mailbox_change_decide` | `ids` (JSON list), `approve` 0/1 | `stays` |
| `mailbox_left.mailbox_extend` | `id`, `reason` | `until` |
| `mailbox_left.mailbox_successor` | `mailbox`, `successor` (user; without it nobody) | `code` |
| `mailbox_message.mailbox_message_hold` (the HR Head) | `id`, `reason` | `code` |
| `mailbox_message.mailbox_message_decide` (the owner) | `id`, `hold` 0/1 | `until` or null |

| Field of `mailbox_list` | What it is |
|---|---|
| `decides` | `hr_head` or `owner`: as what the caller sees the list |
| `hours`, `left_days` | how long an emergency and the mailbox of somebody who left stay open |
| `mailboxes[]` | `address`, `kind` (`shared`, `personal`), `whose`, `left`, `takes_no_mail`, `successor` (user or null), `owner_decides` (an HR Head's, a former one's or a former owner's), `may_decide` |
| `open[]` | `id`, `mailbox`, `kind` (`shared`, `left`, `emergency`, `found`: there before), `whose`, `user` (the reader's account, as in `readers`; null for `found`), `name` (two readers may have the same: tell them apart by `user`), `until` (seconds or null), `may_decide`, `may_extend`, `ends_soon` |
| `readers[]` | `user`, `name`, `shared`, `personal` (may be chosen for that kind), `owner_may` (an HR Head: the owner may choose them for any mailbox) |
| `no_staff_record[]` | `user`, `name`, `mailboxes`, `record` (`none`, `not_active`): readers for whom nothing ends by itself when they leave |
| `new_shared[]` | groups that are not on the list of shared mailboxes yet |
| `changes[]` | own mailboxes that wait for an answer: `id`, `name`, `before`, `after`, `others` |
| `message`, `messages[]` | when the person hears of an emergency (`at_once`, `over`); who has not heard yet: `id`, `whose`, `name`, `start`, `end`, `hold` (null, `asked`, `held`), `hold_by`, `hold_reason`, `hold_until` |

**Refusals about a mailbox** (agreed by the owner on 27 December 2026; the codes are the same as before). Each sentence ends with "Nothing was changed.":

| Code | Sentence |
|:--|:--|
| `mailbox_hr_head_only` | Only the HR Head decides this. |
| `mailbox_no_hr_head` | There is no HR Head yet. Ask the owner. |
| `mailbox_two_roles` | You are HR Head and administrator. Ask the owner to change one of the two. |
| `mailbox_owner_decides` | Only the owner decides about this mailbox. |
| `mailbox_not_for_yourself` | You cannot decide this for yourself. Ask another HR Head or the owner. |
| `mailbox_reason` | Please write why. |
| `mailbox_still_here` | This person still works here. It opens only in an emergency. |
| `mailbox_open_already` | This mailbox is already open for this person. |
| `mailbox_own_already` | This is already the person's own mailbox. |
| `mailbox_reader_own` | This person needs a mailbox of their own first. |
| `mailbox_reader_admin` | An administrator cannot open somebody's personal mailbox. |
| `mailbox_second_only` | This could not be done. |
| `mailbox_of_the_owner` | This mailbox cannot be opened. |
| `mailbox_not_one_person` | This mailbox cannot be opened. |
| `mailbox_not_ready` | This does not work at the moment. Try again in a few minutes. |
| `mailbox_name_waits` | A name or mail address was changed and the owner has not answered yet. Try again after that. |
| `mailbox_not_longer` | Only the mailbox of somebody who has left can stay open longer. |

`may_decide` is this caller's, by the rule of the signed call: the owner for a mailbox with `owner_decides`, an HR Head who is no administrator for every other one, nobody for their own
or for the owner's. For the owner, a reader with `owner_may` counts beside it. Closing is open to everybody who gets the list. The refusals and their texts: `owner_rules.MAILBOX_CODES` and
the guide [content privacy](../../docs/guides/content-privacy.md).

## Device and presence security (P172; owner, 2 December 2026)

The rules: [the guide](../../docs/guides/device-and-presence.md) and the SOPs
[second devices](../../docs/sop/second-devices.md), [enrolment and re-keying](../../docs/sop/app-key-enrolment-and-rekey.md),
[promoters exempt from check-in](../../docs/sop/promoters-check-in-exemption.md) and
[work from home](../../docs/sop/work-from-home.md).

**Which device a call comes from** is the sign-in service's claim `unformat_device` in the ERP's ID token, kept on the
ERP session when it is made: `phone`, `tablet`, `qr` (a laptop, desktop or thin client signed in by the phone's QR
code) or `apple`. The phone app's tokens carry the device of the sign-in they came from. Any other value, no claim, a
password session, an API key or another OAuth client is no device.

**Refusals of every verify, approve and pay** (attendance `verify`, `review`, `review_many`, `hr_confirm`,
`attendance_exception_review`, `attendance_exception_record_day`, `attendance_day_cancel`, `attendance_closing_enter`, `face_registration_decide`, `face_queue_resolve` and `face_queue_reject`,
`team_request_decide`, `approval_decide`, `approval_amend`, the phone sign-up decisions, `presence_incident_decide`, and every workflow
decision and payment through the Desk or REST), and of every submit:

| Code | When |
|---|---|
| `apple_pay_limit` | an Apple sign-in (Apple group, owner's switch on) paying or approving a payment above `apple_pay_limit` (default ₹25,000), or one that is not one amount (a payroll, a payment order): the key phone is needed |
| `phone_only` | verify, approve or pay not on the key phone (submit works on any signed-in device); also the payment apps' own paying calls (bulk pay and submit, a RazorpayX payout), and a decision in a leave application's, expense claim's or shift request's own approval field. A member of the Apple exception group signed in with Apple counts as their phone while the owner's `apple_signin_approvals` is on; each such action is recorded as `apple-signin` |
| `no_check_in` | no check-in today, after `check_in_grace_minutes` (default 60) from the person's shift start; a check-in waiting to sync on the key phone counts when the phone sends it in the header `X-Unformat-Pending-Check-In` (`<signed>.<signature>`, the same as the check-in's own) |
| `away_today` | the person is absent or on leave today (without approved work from home): their sessions end, the day is flagged and HR is told; the key is suspended only when HR confirms |
| `key_suspended` | HR confirmed an incident: the key is suspended, every request is refused and signed out until HR lifts it |
| `signature_needed`, `signature_invalid`, `signature_mismatch`, `signature_expired`, `signature_used`, `stale_decision`, `decision_too_old` | **a signed decision** (P217, S10; owner, 11 December 2026): from the key phone's app, every verify, approve or pay also carries the header `X-Signed-Decision: <signed>.<signature>`, signed by the phone's key (kind `decision`, the check-in's scheme) over `{user, method, request_id, body_sha256, signed_at}`: `method` the called method (or the request path), `body_sha256` the SHA-256 hex of the raw request body as sent, `signed_at` the phone's clock (ISO 8601). Refused when missing or not checkable (`signature_needed`, `signature_invalid`), when a signed field differs from the request (`signature_mismatch`), when `signed_at` lies more than `decision_signature_seconds` (120, owner only, 30-600) ahead of the server's clock or behind it, except the app's resend of the same request up to its kind's hours after it (P311: `decision_resend_hours_<kind>`, owner only, see `bootstrap`'s `decision_windows`; `decision_resend_hours`, 24, 1-72, for a call of no kind; a document of no kind: the fewest hours of any kind; a call of a fixed kind deciding a document of a known kind: the fewer hours of the two; a later guard of the same request, a bulk call or a hook that pays, is checked against its own kind with the same age; with 0 hours, payments by default, the refusal says the decision needs signal; signed ahead of the server's clock, it says the phone's clock is ahead and the answer carries `reason`: `clock_ahead` beside the code, so the app tells the two apart without reading the sentence) (MD, 11 December 2026: after a lost answer or no signal the app sends the signed request again by itself, no second fingerprint) (`signature_expired`), or when the same signature comes again while its first request is still being carried out, or after one that kept no request ID (`signature_used`; kept for twice `decision_signature_seconds`, the resend time and a minute). A resend of a carried-out request gets its first answer; a request refused after its signature passed keeps nothing, so the app's automatic resend of it passes with the same signature. A pay without an outside payout too; a pay with a RazorpayX payout keeps its mark unless the owner's `pay_resend_after_rollback` (no) is yes and RazorpayX still keys the payout by the Payment Entry's name; a Payment Entry made in the same request always keeps it. The payment apps' paying calls take `request_id` and answer a repeat with the first answer. A resend older than `decision_signature_seconds` (a late resend) must name the revision of what it decides, still current, else `stale_decision`; a late resend of a call that names no document is refused `decision_too_old` ("Open it again and decide again"). The field each call sends on a late resend is in the table below ("Late resends of signed decisions"). Owner-only switches: `decision_signature` (`yes`; `no`, the owner's exception of 14 December 2026 until the app that signs ships, accepts these decisions unsigned on any site, with a standing notice in the admin alert inbox; `test_site_only` is retired) and `decision_web_view_unsigned` (O3, the owner: `no`: a decision from the phone's own browser session, without the app's token, is refused `signature_needed`; signed approvals are on in production only when no decision is made from a web view, so every decision screen is native before production). An Apple-exception sign-in cannot sign: its decisions pass unsigned only while the owner's `apple_signin_approvals` is on (O2, the owner), each recorded for the owner's daily summary; otherwise `signature_needed` |

#### Late resends of signed decisions

(P217, S10, fourth and fifth reviews.) A signed decision sent again later than `decision_signature_seconds` is carried
out only when it sends the revision of the document it decides and that is still the current one (`stale_decision`
otherwise); a call that names no document is refused `decision_too_old` ("Open it again and decide again"). A
`revision` is compared as text; `modified` and a time field as a moment (any form Frappe or the lists give, to the
microsecond). A test reads this table and fails when a call in it stops naming its document (`presence.decides`) or
names another document or field than the table says.

| Call | Document | Compared with | Send on a late resend |
|:--|:--|:--|:--|
| `phone_app.signup.approve` | Phone Sign-up Request | `modified` | `version` (the request's `version`) |
| `phone_app.signup.confirm_identity` | Phone Sign-up Request | `modified` | `version` |
| `phone_app.signup.refuse_request` | Phone Sign-up Request | `modified` | `version` |
| `phone_app.signup.confirm_rekey` | Phone Sign-up Request | `modified` | `version` |
| `phone_app.signup.rekey_undo` | Phone Sign-up Request | never stale | nothing: an Undo only takes access away (fifth review, Q) |
| `custom_hr.teams.decide` | Field Team Request | `revision` | `version` (its `revision`) |
| `custom_hr.service.verify_entry` | Field Attendance Entry | `revision` | `revision` |
| `custom_hr.service.hr_confirm` | Field Attendance Entry | `revision` | `revision` |
| `custom_hr.service.review_entry` | Field Attendance Entry | `revision` | `revision` |
| `custom_hr.attendance_exception.review` | Field Attendance Exception | `revision` | `revision` |
| `custom_hr.attendance_exception.record_day` | Field Attendance Exception | `revision` | `revision` |
| `custom_hr.attendance_exception.cancel_day` | Field Attendance Entry | `revision` | `revision` |
| `custom_hr.face_queue.resolve` | Field Face Capture | `modified` | `version` as `face_queue_pending` gives it |
| `custom_hr.face_queue.reject` | Field Face Capture | `modified` | `version` as `face_queue_pending` gives it |
| `custom_hr.face_service.confirm_registration` | Field Face Enrolment | `pending_enrolled_at` | `version` as `registrations_to_confirm` gives it |
| `custom_hr.pay_privacy.review_request` | the named request | `modified` | `modified` (as its page gives it) |
| `onboarding.vendor.approve` | Vendor Onboarding | `modified` | `modified` (the Desk form sends it) |
| `onboarding.vendor.reject` | Vendor Onboarding | `modified` | `modified` (the Desk form sends it) |
| `onboarding.amendment.approve` | KYC Amendment | `modified` | `modified` (the Desk form sends it) |
| `notifications.approvals.decide` | the named document | `modified` | `version` as the approvals list gives it |
| `notifications.approvals.amend` | the named (cancelled) document | `modified` | `version` as `approval_document` gives it |
| `custom_hr.presence._pay_app_call` | Payment Entry | `modified` | `modified` of the Payment Entry (`docname`) |
| `custom_hr.hr_requests.make` | Employee | never stale | nothing: a make overwrites nothing; a repeat gets the first answer (request ID) |
| `custom_hr.hr_requests.decide` | the named request | `modified` | `modified` (as the list gives it) |
| `custom_hr.hr_requests.cancel` | the named request | `modified` | `modified` (as the list gives it) |
| `custom_hr.hr_writes.leave_apply` | Employee | never stale | nothing: a create overwrites nothing; a repeat gets the first answer (request ID) |
| `custom_hr.hr_writes.attendance_mark` | Employee | never stale | nothing: a create overwrites nothing; a repeat gets the first answer (request ID) |
| `custom_hr.hr_writes.leave_allocate` | Employee | never stale | nothing: a create overwrites nothing; a repeat gets the first answer (request ID) |
| `custom_hr.hr_writes.leave_cancel` | Leave Application | `modified` | `modified` (as the leave list gives it) |
| `custom_hr.hr_writes.allocation_decide` | Leave Allocation | `modified` | `modified` (as the allocation list gives it) |
| `custom_hr.hr_writes.attendance_correct` | Attendance | `modified` | `modified` (as the attendance list gives it) |
| `custom_hr.hr_writes.contact_save` | Employee | `modified` | `modified` (as `hr_employee_contact` gives it) |

No late resend (`decision_too_old`; these name no document; a test finds them in the code and compares this list, and
the phone's own list with it): `custom_hr.api.admin_role_set`, `custom_hr.api.admin_setting_set`,
`custom_hr.api.admin_user_enable`, `custom_hr.api.create_shifts`, `custom_hr.api.person_block`, `custom_hr.api.person_unblock`,
`custom_hr.api.pn_join`, `custom_hr.api.review_many`, `custom_hr.api.save_site`, `custom_hr.api.tablet_allow`,
`custom_hr.content_guard.content_change_decide`,
`custom_hr.full_rights_api.owner_full_rights_decide`,
`custom_hr.installed.installed_confirm`, `custom_hr.installed.installed_give`, `custom_hr.installed.installed_take`,
`custom_hr.face_api.face_phone_lift`, `custom_hr.face_api.face_unblock`, `custom_hr.mailbox_access.mailbox_change_decide`,
`custom_hr.mailbox_access.mailbox_close`, `custom_hr.mailbox_access.mailbox_open`,
`custom_hr.mailbox_access.mailbox_share`, `custom_hr.mailbox_left.mailbox_extend`, `custom_hr.mailbox_left.mailbox_successor`, `custom_hr.mailbox_message.mailbox_message_hold`,
`custom_hr.mailbox_message.mailbox_message_decide`, `custom_hr.pay_privacy.review_document`,
`custom_hr.owner_api.administrator_add`, `custom_hr.owner_api.administrator_leave`,
`custom_hr.owner_api.administrator_lift`, `custom_hr.owner_api.administrator_pause`,
`custom_hr.owner_api.administrator_remove`, `custom_hr.owner_api.owner_confirm`,
`custom_hr.owner_api.owner_face_accept`, `custom_hr.owner_api.owner_mail_confirm`,
`custom_hr.owner_api.owner_mail_set`, `custom_hr.owner_api.owner_name`,
`custom_hr.owner_api.owner_name_withdraw`, `custom_hr.owner_api.owner_new_phone_accept`,
`custom_hr.owner_api.owner_pass_on`, `custom_hr.owner_api.owner_password_set`,
`custom_hr.owner_api.owner_recovery_stop`, `custom_hr.owner_api.owner_recovery_vote`,
`custom_hr.personal_api.owner_data_decide`, `custom_hr.personal_api.owner_role_set`,
`custom_hr.personal_api.owner_window_open`, `custom_hr.personal_api.message_hold`,
`custom_hr.personal_api.message_decide`,
`custom_hr.site_zones.decide_zone`, `custom_hr.site_zones.propose_circle`, `custom_hr.site_zones.retire_zone`,
`custom_hr.site_zones.zone_settings`, `outside_access.api.release`, `phone_app.api.number_check_in_person`,
`phone_app.api.number_check_receiver_add`, `phone_app.api.number_check_receiver_remove`,
`team_tasks.areas.area_answer`, `team_tasks.areas.area_let_in`, `team_tasks.areas.area_room`, `team_tasks.areas.area_take_back`,
`private_network.api.approve`, `private_network.api.expire`, `private_network.api.one_time_key`,
`private_network.api.remove`, `private_network.waiting.approve`, `private_network.waiting.refuse`; and bulk pay.

For these the app promises nothing after a lost answer. It sends the change again only within
`decision_signature_seconds` of the fingerprint (`bootstrap`'s `decision_windows.signal_seconds`); after that it asks
`request_status` only, and says "not made" only when it is certain.

The site walk's close is not a decision: `site_boundary_service.close` (BoundaryWalk.CLOSE) carries its own boundary
signature by the phone key over the walked points (`signed`, `signature`) and is never asked for `X-Signed-Decision`.
A zone drawn on the map (`site_zones.propose_drawn`) carries its own signature over the corners too; the app sends no such
header with it, so it is not in the list above and the app may send it again by itself.


**A second device's session** (`tablet`, `qr`) is refused and ended on any request with `session_idle` (no use for
`second_device_idle_minutes`), `session_expired` (`second_device_max_hours` from its sign-in) or `network_mismatch`
(the network rule is on and the phone's last heartbeat is older than twice `same_network_check_minutes` or from
another network).

### `phone_heartbeat` (POST)

Takes `network` (optional: the app's own fingerprint of its network, 1 to 200 characters, kept for the review). The
app sends it every `same_network_check_minutes` while the network rule is on. The server keeps the address **its own
proxy** sees for the phone's request (never an address the phone reports; every other request of the key phone
counts too) and compares each second device's address with it at once. Only from the key phone; it is not signed by
the key (every signature needs a fingerprint, the sign-in service's CONTRACT.md 8.5): the phone's own sign-in
authenticates it until the owner chooses a stronger binding. Answers `rule_on`, `check_minutes` and `ended`
(second-device sessions signed out because they were on another network). Refusals: `phone_only`, `network_needed`.

### Sending while the phone is locked: the send-only token (BG-1b; owner, 6 December 2026)

The owner, 6 December 2026: "the offline submission is important and we dont need the user to do another signin to
send what he already submitted". Entries finished on the phone (above all while offline) go out when the network
returns, with the phone locked or the app closed, without a fingerprint. The full session stays fingerprint-locked as
before; a separate **send-only token** sends.

#### `send_token_issue` (POST)

Takes nothing. Only from the key phone's own app sign-in (the app's token whose sign-in is the phone; a tablet, a
laptop signed in by QR code, an Apple sign-in and the phone's browser session are refused `phone_only`). Issuing again
replaces the person's live token (one per person and phone). **Answers** `token` (given once; the server keeps only
its SHA-256 digest), `header` (`X-Unformat-Send-Token`), `expires_at` (server time: `late_save_max_days` from now,
default 5, and never past the phone sign-in's own maximum age), `max_days` and `calls` (the calls below).
**Refusals:** `phone_only`, `key_suspended`, `key_check_unavailable` (the sign-in service could not say which phone
key is enrolled; try again), `send_only` (asked with a send-only token).

The app keeps the token sealed by a hardware key that needs no fingerprint (BG-1c), asks for a new one at each
unlocked sign-in or when it is told `send_token_invalid`, and calls `send_token_revoke` at sign-out.

#### Using it

The request carries the header `X-Unformat-Send-Token: <token>` and **no** `Authorization` header and no cookie
session; it runs as the token's person, with every check the call makes anyway (the offline check-in's key signature
is unchanged: it was signed when it was made). It is accepted only by:

| Call | Under the send-only token |
|---|---|
| `self_check_in` | only a check-in taken without signal (`offline` true); an online check-in is refused `send_only` |
| `self_check_out` | only a check-out taken without signal (`offline` true; BG-S1); an online check-out is refused `send_only`; signed (below) |
| `face_sync` | as with the session |
| `self_correct` | signed (below) |
| `team_tasks.add` | only a task for the person themselves (`responsible` is the person, no `chat_room` or `chat_event`; BG-S4); anything else answers `{ok: false, code: "send_only"}`; signed (below) |
| `team_tasks.act` | only `start`, `wait` and `done` on a task the person is responsible for (BG-S4); every other action (`confirm`, `reopen`, `cancel`, `assign`, `move_due`, and any added later) and another person's task answer `{ok: false, code: "send_only"}`; signed (below) |
| `phone_heartbeat` | as with the session (it counts as the key phone's) |
| `request_status` | only for the person's own request IDs of the calls above; another call's ID is refused `send_only` |
| `send_token_revoke` | ends this token |
| `number_check_receive`, `number_check_receiver_beat` | a number-check receiver's phone (RV-S1, 10 December 2026): as with the session; still only for a person the admin designated, on their key phone. `number_check_receive` is the one verify allowed under the token, because each hand-over must also carry the receiver phone's device-key signature (option A, MD, 10 December 2026): a copied token alone marks nothing. `number_check_receiver_beat` is signed by the same key, so a copied token alone cannot keep a dead receiver alive. The key itself is registered with the session only |

Every other call (also `bootstrap`, every list and detail, every decision, `send_token_issue`), Frappe's own routes
(`/api/resource`, `/api/v2/document`, `frappe.client`, `run_doc_method`) and every page are refused `send_only`, as is
the header sent together with an `Authorization` header or a cookie session. Inside an allowed call, a verify, approve
or pay is refused `send_only`, except the receiver's signed hand-over above. The token is not an OAuth token and not a session anywhere: Frappe does not know it.

#### A wake-up to send (BG-S9, 10 December 2026)

A person with a live send-only token whose key phone has not been heard for `send_wake_after_minutes` (Phone App Settings, default 30, 15 to 240; no request, no heartbeat)
gets one phone data message of kind `send_wake`, at high priority, kept by Google for a day (so a phone out of signal
gets it when it is back), with nothing in it but `v` and `kind`: no name, amount, place or count. On it the app runs
its sending now. One per silence: the next only after the phone was heard again and fell silent again; one that Google
took for none of the person's phones is tried again at the next run (every 15 minutes). An app that does not know the
kind ignores it. High priority for a message that shows nothing is an exception to the owner's P158 rule, accepted
by the owner on 11 December 2026 (Android may lower an app that does it often; watched on real phones).

#### A signature per late save (BG-S6; owner, 6 December 2026)

Under the token, `self_correct`, `self_check_out`, `team_tasks.add` and `team_tasks.act` are each signed by the phone
key **when the entry was saved** (the fingerprint the person gave then), so a token copied out of a phone cannot make
new writes. Two more fields, inside `payload` for `self_correct` and `self_check_out`, as arguments for the task calls:

- `late_signed`: base64url (padding optional) of the UTF-8 JSON object the phone signed, at most 8192 bytes. It holds
  **every field the call sends**, with the same names and values, except `signed`, `signature` (a correction's own
  check-in signature, unchanged), `late_signed`, `late_signature` and `photo`; plus `photo_sha256` (the SHA-256, hex,
  of the photo's bytes as sent: the base64 after the data URL's comma, decoded; null without a photo), `user` (the
  person's user ID) and, always, `request_id` and the time it was saved: `made_at` (the late save's own field), for a
  check-out `device_captured_at`. For the task calls, the fields are the call's arguments: `add`: `title`,
  `description`, `kind`, `priority`, `due_date`, `project`, `department`, `responsible`, `needs_proof`, `needs_check`,
  `chat_room`, `chat_event`, `request_id`, `made_at`, `clock_offset_s`; `act`: `name`, `action`, `reason`, `note`,
  `proof_file`, `to_user`, `due_date`, `revision`, `request_id`, `made_at`, `clock_offset_s` (and `photo_sha256`). A
  field the request leaves out is compared as empty, so the signature covers its absence too; numbers are compared as
  numbers.
- `late_signature`: ECDSA P-256 with SHA-256 by the person's enrolled phone key (DER as Android gives it, or the
  64-byte r||s form), base64url, over the prefix of the call, a newline, then the exact bytes of `late_signed`:

| Call | Prefix |
|---|---|
| `self_correct` | `unformat-late-self-correct-v1` |
| `self_check_out` | `unformat-late-self-check-out-v1` |
| `team_tasks.add` | `unformat-late-task-add-v1` |
| `team_tasks.act` | `unformat-late-task-act-v1` |

The prefix differs from the check-in's (`unformat-check-in-v1`) and between calls, so no signature can be replayed as
another kind of write; the `request_id`, the time and the content inside bind it to this one write. The key and the
checks are the offline check-in's: the key the sign-in service holds for the person. Refusals (an error for
`self_correct` and `self_check_out`, an answer `{ok: false, code}` for the task calls): `signature_needed` (none sent),
`signature_invalid` (unreadable, or not this key's signature over this call's prefix and these bytes),
`signature_mismatch` (a field sent differs from the one signed, or the document has no `request_id` or no time),
`key_check_unavailable` (the sign-in service could not say which key is enrolled; send again later). A refused write
keeps nothing and leaves its request ID unused. Without the token (the unlocked app's session) nothing changes: the
fields are not needed and, when sent, ignored.

**The same request whichever credential sends it (BG-S5).** A `request_id` is looked up by itself
(`request_log._earlier`): the first call kept with it is answered again when the same person sends the same call with
the same content, and refused `request_id_used` for another person or call, `request_id_mismatch` for other content.
Which credential sent it (the send-only token or the session) is not recorded and not compared, and `late_signed` and
`late_signature` are not part of the content. So the app may send a write under the token and, after an unlock, send
the same request with the session (with or without the signature): it gets the first answer with `repeated: true`.

**The heartbeat's interval (BG-S8).** `same_network_check_minutes` (admin setting) defaults to 15 and may be set from
15 to 30; the smallest is 15, so a background job every 15 minutes keeps up with it. The rule allows a heartbeat up to
twice that old.

**Refusals:** `send_only`; `send_token_invalid` (401: unknown, ended or expired; the app waits for its next unlocked
sign-in and asks for a new one); `key_check_unavailable` (the sign-in service could not say which phone key is
enrolled: the token is not ended, try again later); `key_suspended`; the signature's codes above; and each call's own.

**What ends it** (written on its record and in the Activity Log, subject `send-token`): a new one (`replaced`),
`send_token_revoke` (`revoked`), the phone app's sign-out or the end of the sign-in it came from at the sign-in
service, or that sign-in's maximum age (`signed_out`: checked at every use), the user disabled or the Employee no
longer Active (`user_disabled`), a suspended key (`key_suspended`), every session of the person ended: a suspension,
an away-today incident, the admin's `person_block` (`sessions_ended`), the kill switch `end_other_sessions`
(`kill_switch`), a new phone key: a re-key or a replacement enrolled, or another key enrolled than at its issue
(`rekeyed`), and its time (`expired`).

**Resting** (P311; owner and MD, 20 December 2026): after `send_key_idle_days` (3, owner only, 1-30) without opening
the app with the fingerprint (a request of the key phone's normal app sign-in, which keeps its `last_seen` at most once a
minute; a request under this token never counts), the token is refused `send_token_invalid` but not ended; the app
deletes it and asks for a new one at the next opening.

#### `send_token_revoke` (POST)

Takes nothing. Under the send-only token, ends that token; from a signed-in session (any device of the person), ends
every live one of the person. **Answers** `ended` (how many).

### `pn_join` (POST): the key phone joins the private network (P241; built ahead, off)

The app carries its own private-network node (a userspace node, no VPN). Signed in and unlocked, with `private_network`
(B71) yes in `bootstrap`'s `settings` (yes only where phones can join: the switch on, the phones' values and the narrow key service set), it
asks once for a join key, joins, and keeps the node sealed on the phone; later starts need no key. It asks again only
when the kept node was removed (the control server deletes a silent phone node after 30 minutes; the server removes a
person's phone nodes at a suspension, a deactivation or a new phone key) or after a wipe.

**Takes** `request_id`, and is **signed by the phone key like a decision** (P217): the header `X-Signed-Decision` over
the method `erpnext_drive_integrations.custom_hr.api.pn_join`, the `request_id` and the SHA-256 of the exact body,
which is the JSON `{"request_id":"<id>"}` (the app's signed-decision body, keys sorted). Only from the key phone's own
app sign-in (as `send_token_issue`). A signature counts once: a resend after a lost answer is refused `signature_used`
(the key is never kept for a repeat answer), so the app signs a new request. **Answers:**

| Field | Meaning |
|---|---|
| `key` | a single-use join key, tagged `tag:phone`, given once; the server keeps only its id (Activity Log `private-network: phone key <id>`) |
| `control_url` | the control server's address for the node, `https://name[:port]`, no path |
| `server_address` | this server's address on the private network, `100.x.y.z:443` inside 100.64.0.0/10 (port 443 only); the app sends the server's own name there, so TLS still checks that name |
| `expires_in` | seconds the key stays valid: `private_network_key_minutes` (owner, default 10, 1 to 60) times 60, never past the phone sign-in's own end |

**Refusals** (the code beside the sentence; the app then works as before and tries again later):

| Code | Status | Why |
|---|---|---|
| `private_network_off` | 417 | `private_network` is no, or the site has no valid phones' values (`cloud_private_network.phones`) |
| `phone_only` | 403 | not the key phone's own app sign-in |
| `signature_needed`, `signature_invalid`, `signature_mismatch`, `signature_expired`, `signature_used`, `decision_too_old` | 417 | the phone key's signature over this request is missing or does not hold (as for a decision) |
| `key_check_unavailable` | 417 | the sign-in service could not say which phone key is enrolled |
| `key_suspended` | 401 | the person's key is suspended |
| `private_network_not_allowed` | 403 | `private_network_roles` names roles and the person has none of them |
| `sign_in_ending` | 401 | the phone sign-in ends within a minute: sign in again |
| `too_many_joins` | 417 | `private_network_joins_per_day` keys today already (admin, default 6, 1 to 48) |
| `control_unavailable` | 417 | the control server could not make a key |
| `send_only` | 403 | asked with the send-only token |

An administrator lists and removes phone nodes with the Devices calls (`private_network.api.devices`, `remove`; P196),
from the key phone: each phone node names `person`, the user its join key was made for.

### `my_sessions` (GET) and `end_other_sessions` (POST): the kill switch (P183)

Owner, 4 December 2026: "End all other sessions". Both only from the key phone (`phone_only` otherwise; an Apple
sign-in is not the phone here, it is one of the sessions that end).

`my_sessions` answers `sessions` and `count`: the person's other sessions on this site, each with `id` (12
characters, only for telling rows apart), `device` (`qr`: a laptop, desktop or thin client signed in by the phone's QR
code; `tablet`; `apple`; `other`: a session with no device), `started` and `last_used` (UTC, `2026-12-05T06:10:00Z`;
`last_used` may be null). No address is given.

`end_other_sessions` takes `request_id` and ends all of them; the phone stays signed in. It answers:

| Field | Meaning |
|---|---|
| `ended` | the sessions ended on this site, as `my_sessions` gives them (empty when there were none) |
| `not_ended` | what could not be ended, to show the person; the admin is alerted too. `signin_service`: the sign-in service could not be asked, so sessions of the other applications may live until they expire. `other_apps`: the sign-in service ended the second devices only. `tablet_block`: the tablet's key is not blocked |
| `tablet_blocked` | the tablet's key is blocked at the sign-in service until the admin allows it again |
| `cancelled_requests` | how many approvals sent to the phone from those devices were cancelled |

A repeat with the same `request_id` gets the first answer; `request_status` answers for a lost one. The other
sessions are signed out at their next request; their app tokens are revoked by a job within moments. It is recorded in the Activity Log (subject `kill-switch`) and the admin gets an alert without the
person's name. With no signal the app shows "Not done yet" and sends the same ID again; it never queues it silently.

#### `tablet_allow` (POST): the admin allows a tablet again

Takes `user`, `reason` (5 to 1,000 characters) and `request_id`. The admin only, on their key phone, never for
their own tablet. Answers `code` `done`, `user` and `tablet_blocked` false. Refusals: `not_allowed`, `own_request`,
`reason_needed`, `not_found`, `signin_service_error`, and the refusals of every approval. Recorded in the Activity
Log (subject `kill-switch`).

### The admin's phone: block a person now and the lists (owner, 6 December 2026)

All are for the admin (System Manager or Administrator) on their key phone (`phone_only` otherwise; an Apple
sign-in never counts; others `not_allowed`). Lists are capped at 500. No names go into any push.

#### `person_block` (POST)

Takes `user`, `reason` (5 to 1,000 characters) and `request_id`. Also needs the day's check-in, as every approval.
Answers `code` (`done`, or `partly` when a step failed), `user` and `steps`: `face_phones` (`outcome`, `phones`,
and `failed` names when some phone was not revoked), `phone_key`, `sessions` (`outcome`, and for sessions
`ended_here`) and `chat` (`outcome`; 29 December 2026). `outcome` is `done`, `nothing_to_do` or `failed`, for `chat` also
`not_set_up` (the sign-in service has not been told how to end chat here); a site without chat answers `nothing_to_do`. `code` is
`partly` for `not_set_up` too. Mail ends with `phone_key` and `sessions`. A failed `chat` carries `chat_not_asked` when the step broke here (it may not be tried again), or `chat_not_ended` (the server goes on
asking for a day) or `signin_service_error`. An app that does not know a step passes over it and goes by `code`. A failed step carries `code`
(`face_phone_not_revoked`, `signin_service_error`, `mark_not_kept`: the key is suspended, but the block's mark was not written, so block again; `send_token_not_ended`: the person's send-only token is still live).
The step `phone_key` also writes the block's own mark (`Key Mark`: who, when, why), first, and it stays when the sign-in service fails (28 December 2026).
`ended_here` is false while a send-only token is live, whatever the code. One failing step never stops the others.
When the database undid the block, the answer is `in_progress`, never `done` or `partly`: the suspended key and the
ended sign-ins stay so, but the send-only token is live again (its end was undone too). The same request sent again
within `decision_signature_seconds` of the first fingerprint does the whole block. Later it is refused (`decision_too_old`, a block names no document) and the admin blocks the person again,
with a new request ID. One critical admin alert without a name
("A block of a person was not finished. ...") stays open until a block of that person is `done`. Recorded in the
Activity Log (subject `block-person`); a critical alert when a step failed. Lifting: `face_phone_lift`,
`tablet_allow`, and for the key `person_unblock` below ([SOP](../../docs/sop/block-a-person-now.md)). `user` is matched as the database stores it, in any case (`HR@X` is
`hr@x`), and every check and step uses the stored name. **Since P398 (owner, 25 December 2026):** the owner is never
blocked (`owner_only`; it replaces P242 of 14 December), and a block of another administrator is the emergency pause
(`administrator_pause` below: the answer also has `paused: true` and the step `api_key`), which only the owner lifts.
While a site has no owner at all, an administrator is blocked as before. Refusals also: `admin_paused`,
`already_paused`. Refusals: `not_allowed`, `own_request`, `reason_needed`, `not_found`,
`last_admin` (the person is an admin and no other admin with an enrolled phone key is left), `signin_service_error`
(the sign-in service could not be read for that check), `phone_only`, `no_check_in`, `away_today`, `key_suspended`.

#### `person_block_state` (GET) and `person_unblock` (POST): let a blocked person in again (P411, owner and MD, 28 December 2026)

Both for the admin on their key phone, as the other calls here.

`person_block_state` takes `user`, changes nothing and answers `user` and `blocked`. When `blocked` is true also `blocked_by` (the
administrator's name), `blocked_at`, `reason` (null when it is not known: the page leaves it out), `block` (text, what `person_unblock`
takes; it stands for all blocks that count now) and `may_unblock` (false for one's own account and while an administrator is paused). With
several blocks it shows the newest. It reads the marks of blocks only (`Key Mark`), and it never says that HR suspended the person: an
administrator does not read incidents. Refusals: `not_allowed`, `phone_only`, `not_found`.

`person_unblock` takes `user`, `block`, `reason` (5 to 1,000 characters) and `request_id`. It is an approval (the day's check-in, the
signature) and counts **only with signal**: later than `decision_signature_seconds` it is refused, with no setting. Send a second try with
the same `request_id` **and the same `block`**.

| Situation | Answer |
|---|---|
| The person is let in again | `code: done`, `user` |
| ... and HR's suspension for an incident stays | the same, with `key_still_suspended: true`; HR's Lift then opens the key |
| No block stands | `code: nothing_to_do`; nothing is done |
| The same `request_id` after an answer | that answer with `repeated: true`; nothing is done, also when the person was blocked again |
| A block came in since `block` was read | refused, `newer_block`; that block stays |
| One's own account | refused, `own_request` |
| An administrator is paused | refused, `admin_paused`: only the owner lifts that |
| The sign-in service did not answer | refused, `signin_service_error`: the block stands; send the same again |
| Someone decides about this person at the same moment, or the database undid it | refused, `in_progress`: the block stands; send the same again |

Refusals also: `not_allowed`, `phone_only`, `reason_needed`, `not_found`, `no_check_in`, `away_today`, `key_suspended`, the codes of the
signature and `request_id_mismatch` (the same `request_id` with other content). A refusal changes nothing and keeps nothing. When the key may have been opened although
the block stands, the server suspends it once more and ends the person's sign-ins; when that is not confirmed either, the admins get one critical alert without a name, and
the Activity Log says who it is (subject `unblock-person: ... not finished`). Every five minutes the server also looks whether the key of each
blocked person is suspended, and suspends it where it is not (`unblock-person: ... closed again`, with the same alert). `person_unblock` lets neither a face phone nor a tablet in again
and does not enable a disabled account. Recorded in the Activity Log (`block-person: ... let in again`).
The sentences of `newer_block`, `own_request`, `admin_paused` and `signin_service_error` are not final: go by the code.

#### `admin_face_phones` (GET)

Answers `items` and `count`. Each item: `name` (what `face_phone_revoke` and `face_phone_lift` take), `user`,
`full_name`, `state`, `face_granted`, `attested_at`, `last_contact`, `revoked_at`, `revoked_by`, `revoked_reason`,
`revoked_kind`, `lifted`, `lifted_by`, `lifted_at`, `lift_reason`. For the admin and, since 10 December 2026
(NP-14), the HR Head (HR Manager), who may already remove and lift a face phone. Since then (NM-1) each item also
carries `user_role_word`, `revoked_by_name`, `revoked_by_role_word`, `lifted_by_name`, `lifted_by_role_word` (and
`user_name`, the same as `full_name` from the User first). A face phone has no site, so a site word (HR Exec,
Project Manager, Engineer, Supervisor) is given only for a person who is an enabled member of exactly one enabled
site, from that site; for anyone else only `Admin` or `HR Head`, or null. Refusals: `not_allowed`,
`phone_only`.

#### `admin_request_trace` (GET)

TR-1 (P216), read only. Takes `user` (a person) or `phone` (a Field Face Phone `name`, as `admin_face_phones` lists
it), `device` (optional: `phone`, `tablet`, `qr` or `apple`) and `limit` (default 50, 1 to 200). With `phone` the
answer is that person's phone sign-ins: the rows do not tell one phone from another. Answers `person` (`user`,
`full_name`, `role_word`), `phone`, `device`, `items` (newest first; each `at`, `device`, `call`, `code`, `http_status`,
`request_id`, `app_version`), `count`, `limit` and `keep_days`. `code` is the call's outcome code (its refusal
code, its answer's `code`, `ok`, or `http_<status>`; for a renewal `refresh_ok`, `refresh_grace`, `refresh_reused`, `refresh_raced`,
`sign_in_ended`, `client_revoked`, `sign_in_expired`). No values, places, record names or other people's names.
Refusals: `not_allowed`, `phone_only`, `person_needed`, `not_found`, `phone_mismatch` (the phone is someone else's),
`device_invalid`, `limit_invalid`.

#### `admin_blocked_tablets` (GET)

Answers `items` (each `user`, what `tablet_allow` takes; `full_name`, `since`, `reason`) and `count`. Read from the
sign-in service; when it cannot be read the answer is the refusal `signin_service_error`, never an empty list.
Refusals: `not_allowed`, `phone_only`, `signin_service_error`.

#### `admin_number_check_receivers` (GET)

Answers `items` (each `name`, `user`, `full_name`, `number`, `enabled`, `silent`, `state`, `battery_pct`, `charging`,
`last_heard`, `last_used_at`; on or off), `count`, `limit` (`number_check_receivers_max`) and `silent_after_s`.
NP-16 (10 December 2026): `number` is the last four digits only (`xxxxxxxx2345`); `silent` is true for a receiver
that is on and has not checked in within `silent_after_s` (or never), as the admin's alert says. Refusals:
`not_available`, `not_signed_in`, `not_allowed`, `phone_only`.

#### `number_check_receiver_key_challenge` (GET) and `number_check_receiver_key_register` (POST): the receiver phone's key (option A, MD, 10 December 2026)

The receiver's own person, on their key phone, with the full session only (the send-only token is refused
`send_only`). The phone asks once at sign-in for a challenge (`{challenge, expires_in_s}`, standard base64, valid
10 minutes, used once), makes an EC P-256 key in its hardware with that challenge as the attestation challenge,
**without user authentication**, and sends `chain` (JSON list, leaf first, Base64 DER each). The server checks it
as a face phone's (`attestation.verify`, the same package, signing digest and minimum security; Google's revocation
list no older than the setting) and keeps the public key as a JWK with the time (`device_key_jwk`, `device_key_at`,
hidden, written only here). Answers `{ok: true, receiver}`. Registering again replaces the key; switching the
receiver off, or giving it to another person, removes it. Refusals: `not_available`, `not_signed_in`, `not_allowed`,
`challenge_expired`, `receiver_key_not_attested` (with `attestation_code`; also a chain that cannot be read),
`receiver_key_unsupported` (not EC P-256), `attestation_list_stale`, `attestation_not_configured`. The key's SHA-256 and its chain's serial numbers
are kept beside it (`device_key_sha256`, `device_key_serials`), as for a face phone; the daily sweep
(`number_check.key_sweep`) removes a key whose chain Google lists as revoked, writes one Activity Log line on the
receiver (no name, no number) and alerts the admin (key `number-check-receiver-key-<its name>`); the phone registers
a new one, and that alert closes by itself. A
Desk insert or edit can never set a key (a new record, also one inserted again after a delete, has none). In the
Activity Log (subject `number-check-receiver`), without the number.

#### `number_check_receiver_add` and `number_check_receiver_remove` (POST; MD-2, 10 December 2026)

The admin's changes to the receivers from the phone, as in the Desk. Both take `reason` (5 to 1,000 characters) and
`request_id` (once per ID), are approvals under the key-phone rule (the admin on their key phone, checked in) and are
written in the Activity Log (subject `number-check-receiver`).

- `number_check_receiver_add` takes `user` and `number` (the SIM in that person's own Android phone). The record's own
  checks apply (`receiver_user_invalid`, `receiver_number_invalid`, `receiver_no_phone`, `receiver_not_android`,
  `receiver_limit`), and `receiver_number_taken` when another receiver, on or off, has this number (`9000033333` and
  `+919000033333` are one number; also from the Desk). `receiver_changed_meanwhile` when another change saved this
  person or this number between the check and the write; the database's own text is never shown. A person who has a
  receiver already gets it back on with this number. Either way it waits for its test message
  (`number_check_receiver_test`).
- `number_check_receiver_remove` takes `receiver` (the list's `name`) and switches it off; its role goes with it and
  its checks keep their link. One already off answers `nothing_to_do`.

Both answer `code` (`done` or `nothing_to_do`), `receiver`, `number` (last four digits), `enabled` and `state`
(`testing` or `confirmed`). Refusals: `not_available`, `not_signed_in`, `not_allowed`, `phone_only`, `reason_needed`,
`not_found` (remove), the record's codes above (add), and the approval's (`no_check_in`, `away_today`,
`key_suspended`).

#### Sign-up `pending`: new field `number_verified`

Each item of the sign-up `pending` answer also has `number_verified` (true or false): the request's mobile number is
the one of its account's newest verified number check (SMS or in person). False while the request has no account.

### The admin's jobs from the key phone: people, settings, site setup (P242, needs 8, 9, 10 on #225)

For the admin (System Manager) on their key phone (`phone_only` otherwise; others `not_allowed`), in
`custom_hr/admin_phone.py`. Every change is an approval under the key-phone rule, as `person_block`: the day's
check-in, the phone key's signature over the request (`X-Signed-Decision`), a `reason` (5 to 1,000 characters), a
`request_id` (once per ID) and one Activity Log row (subject `admin-phone: ...`, with the reason). Refusals of every
change also: `reason_needed`, `no_check_in`, `away_today`, `key_suspended` and the signature's codes.

#### `admin_users` (GET)

Takes `search` (optional; matches the user or the name literally: `%` and `_` are no wildcards). Answers `items` (each `user`, `full_name`, `enabled`, `roles`
without Frappe's own, `admin` (holds System Manager), `own` (the caller)), `count`, `limit` (500) and `assignable`:
the roles `admin_role_set` may give or take (the owner's setting `phone_admin_roles`, those that exist). Desk users
only, without Administrator and Guest; disabled accounts included. Refusals: `not_allowed`, `phone_only`.

#### `admin_role_set` (POST)

Takes `user`, `role`, `action` (`add` or `remove`), `reason`, `request_id`. Answers `code` (`done`, or `nothing_to_do`
when the person already had it or did not), `user`, `role`, `action`, `roles` (the person's roles now). Never one's
own account (`own_request`), never Administrator or Guest (`not_allowed`), the owner's and an administrator's account
only by the owner (`owner_only`, P398), and the role System Manager only by the owner, whatever the list says; desk users only (`not_desk_user`); only an enabled role on `assignable` (`role_not_allowed`;
Administrator, Guest, All and Desk User never, whatever the list says). When the last administrator who can act loses
the role (enabled, not paused, with an enrolled phone key), the owner becomes one in the same step (P398;
`owner_phone_needed` while the owner's phone is not set up, `last_admin` for the owner themselves). The name is matched as the database stores it, in
any case (`HR@X` is `hr@x`). An account whose role profile sets its roles is refused `role_profile` (change the
profile on a computer). Refusals also: `not_found`, `action_invalid`, `signin_service_error` (the last-admin check
could not read the sign-in service).

#### `admin_user_enable` (POST)

Takes `user`, `enabled` (`0` off, `1` on), `reason`, `request_id`. Answers `code` (`done` or `nothing_to_do`), `user`,
`enabled`. Off also ends every session of the person here at once, with their app tokens; the server then answers
their phone `account_disabled`, and **the phone wipes its faces and unsent work** (DA-1), while `person_block` wipes
nothing on the phone. **It does not switch off the person's account at the sign-in service: their mail and files still
work there.** `person_block` cuts a person off completely. Never one's own account, Administrator or Guest, an owner's
account and an administrator's only by the owner; for the last administrator as above. Switching **on** an account that holds a role
outside `phone_admin_roles` (System Manager, for one) is the owner's only (`owner_only`): it would give those rights
back. Refusals also: `not_found`, `action_invalid`, `owner_only`, `signin_service_error`.

`admin_role_set` and `admin_user_enable` also answer `stale_decision` (another save or lock on the account at the same
moment) and `account_rule` with the system's own sentence (reassign a supervisor's workers first, a site's last
approver, at least one System Manager).

#### `admin_settings` (GET)

Takes `page` (optional). Answers `pages` (each `page` and `items`: `key`, `label`, `value` as stored (null or empty:
`default` applies), `default`, `range` (words), `owner_only`, `may_change`) and `owner` (the caller is the owner). The
pages: `app` (Phone App Settings, every key of the module README's table), `face` (Field Face Settings), `signup`
(Phone Sign-up Settings), `approvals` (Field Approval Settings: `<item>_approver`), `exceptions` (Field Attendance
Exception Settings), `crash` (App Crash Settings), `notifications` (Notification Service Settings). The tables
(modules by role, Cockpit figures) and the integration pages stay on the Desk. Refusals: `not_allowed`, `phone_only`,
`page_unknown`.

#### `admin_setting_set` (POST)

Takes `page`, `key`, `value` (a number, text, or a list for a list setting; empty means the default), `reason`,
`request_id`, and `before` (the value as `admin_settings` gave it, as text: empty for none, a list one item per line;
optional for older apps): when sent and the stored value differs, refused `stale_decision`, so a change kept on the
phone and sent again later never overwrites a newer one. The stored value is read under a row lock with the save; a
save that meets another one at the same moment (Frappe's timestamp check, a deadlock, a lock wait that ran out) is
`stale_decision` too, never `setting_invalid`. The page's own checks decide, as on the Desk (ranges, the rules between settings); a security setting
(`owner_only`) is refused `owner_only` for anyone but the owner, by its name before the page is saved. On the phone
the owner alone also changes who reviews and when: `exceptions` `no_location_review_count` and `reminder_days`, and
`approvals` `away_check_in_approver` (marked `owner_only`; the admin still changes them on the Desk). Answers `code` `done`, `page`, `key`, `value` (as now
stored). A change to `app` or `face` makes a new settings version, as on the Desk. Refusals also: `page_unknown`,
`setting_unknown` (not a documented key of that page), `setting_invalid` (the page's own sentence), `not_allowed`.
On `app` and `face`, `setting_invalid` also (for the owner too) while another security setting of that page holds
something else than the newest settings version, so it was written around the page: the save would make it official
unseen. The sentence names it; the owner confirms or restores it on the page in the ERP. When the database undid the
change at its Activity Log row, this call and the other admin changes (`admin_role_set`, `admin_user_enable`, `save_site`, `create_shifts`)
answer `in_progress`, never `done`: send it again.

`computer_request` (optional, P364): the ID scanned from the admin's computer. Then only exactly that waiting change is
saved, once: `page`, `key`, `value`, `reason` and `before` must be what `computer_change` answered. Only from the app
itself, with the phone key's signature, also while signatures are switched off for other calls. Refusals also:
`change_gone`, `change_not_yours`, `change_mismatch`, `computer_signed_out`, `signature_needed`, `in_progress`, `not_saved`
(what the page stored is not what was shown: nothing is changed).

#### Admin work on a computer (P364)

None of these calls saves a setting. The computer's calls answer only the admin's own browser session on a computer
(`computer_only`, `sign_in_again` after `second_device_max_hours`, `not_allowed`); the phone's calls only the admin in the
app on the key phone (`phone_only`, `not_allowed`). The same person must be signed in on both.

| Call | For | Takes | Answers |
|---|---|---|---|
| `computer_list` (GET) | computer | `list_name`: `settings` (`page` optional) or `people` (`search` optional) | as `admin_settings` (`pages`; `may_change` false for every `owner_only` setting, for the owner too) or `admin_users` without `user` (the sign-in name). Also `list_unknown`, `page_unknown`. |
| `computer_change_start` (POST) | computer | `page`, `key`, `value`, `reason` | `change` (the one-time ID), `qr` (SVG), `state` `waiting`, `expires_in_s`, `page`, `key`, `value` (as the page's checks leave it; empty is answered as the default), `before`, `reason` (as stored: Frappe may take markup out; show this one). The person's older waiting change is cancelled (`replaced`). Also `reason_needed`, `page_unknown`, `setting_unknown`, `owner_only`, `setting_invalid`, `nothing_to_change`, `text_not_allowed` (hidden characters, or a line break in the reason; the joiners of Indian scripts are allowed in the reason, right after a virama), `signature_needed` (phone-key signatures are switched off: this way is closed), `qr_unavailable`, `in_progress`; `limit_reached` over 60 an hour. |
| `computer_change_status` (GET) | the computer sign-in that started it | `change` | `state` (`waiting`, `done`, `cancelled`, `expired`), `because` (`saved`, `cancelled`, `replaced`, `not_me` or null), `expires_in_s`, `page`, `key`, `value`, `before`. Also `change_unknown`. |
| `computer_change_cancel` (POST) | the same | `change` | as `computer_change_status`; one already closed stays as it was. Also `in_progress`. |
| `computer_change` (GET) | phone | `change` | `change`, `page`, `key`, `label`, `default`, `range`, `before`, `value`, `reason`, `started_at`, `computer_signed_in_at` (both the site's time), `expires_in_s`. Also `change_gone` (used, cancelled, too old or unknown: one answer), `change_not_yours` (no values), `computer_signed_out`, `stale_decision`; `limit_reached` over 120 an hour. |
| `computer_change_stop` (POST) | phone, "Not me" | `change`, `request_id` | `code` `done`. The change is cancelled, also when it had run out, and the owners and admins are told. No fingerprint. Also `change_gone` (saved or unknown), `change_not_yours`, `in_progress`; `limit_reached` over 120 an hour. |

For a question of `personal_data` (one personal record, or the owner's window for data moving) `computer_change` also answers two fields; an app that does
not know them leaves them out. `heading`: what to show in place of "Change this setting?"; `line`: for a window, one sentence on who, until when and what, to
show in place of `label` and the values. Each is null while its text is not agreed, and `line` for a record. `label` is then an agreed text too, never the
name of a record type. The owner's page `/data-window` starts a window with `personal_api.question` (POST: `user`, `kinds`, `days`, `reason`; answers as
`computer_change_start`, `key` being the case) and reads `personal_api.window_choices` (GET: `administrators`, `kinds`, `days`, `most_days`, `open`).

The QR code holds `ERP-CHANGE:1:<change>`. A change can be confirmed for `computer_change_minutes` (Phone App Settings,
owner only, 5, 2 to 10); one nobody confirmed is deleted after `computer_change_keep_days` (30, 7 to 90).
A try from another person's phone, or with other values, is written in the Activity Log once an hour for the same person
and change.

#### Full rights in the sign-in service, on a computer (P28)

The page `/full-rights`; [guide](../../docs/guides/full-rights.md). `texts`: the page's agreed words.

| Call (`custom_hr.full_rights_api.`) | Who | Answer |
|:--|:--|:--|
| `mine` (GET) | administrator | `cases` (newest first; `state`, `reason`, `line`: the sentence for it or null, `left_s`: seconds left once it is in use), `address`: where an approved one is opened, `texts` |
| `ask` (POST: `reason`) | administrator, on the own computer signed in with the key phone | `case` |
| `waiting` (GET) | owner, on the own computer signed in with the key phone | `waiting` (with `question`; `line`: null, or that nobody could check whether an approval without an answer opened them), `open` (with `line`, `left_s`), each with `own`: whether it is their own; `ended`, `minutes`, `texts` |
| `question` (POST: `case`) | owner, on the own computer signed in with the key phone | the QR code, as the other changes from a computer; `computer_change_status` and `computer_change_cancel` follow it |
| `space` (POST: `case`) | that administrator's Desk in the Windows client, every minute while the space is open | `state` (anything but `Open`: the space closes), `left_s`: null until somebody has signed in there. Refusal: `case_unknown` |
| `finish` (POST: `case`) | that administrator or the owner | `state`: `Ended`, or `Refused` when the owner ended somebody else's question |

#### Site setup: `save_site`, `create_shifts` (POST) and `setup_options` (GET)

From the admin's key phone, `save_site` (`payload` as before) and `create_shifts` also take `reason` and `request_id`
and follow the rules above (Activity Log `admin-phone: save_site <site>` or `create_shifts`); the site's own checks
apply as before (`pm_also_marks`, `self_added`). From a computer they work as before, without them. `setup_options`
is a read and answers the same on the phone. A change to a site from the key phone carries the site's `modified` as
read (from a computer when sent): `save_site` replaces the members and assets whole, so a site changed since is
refused `stale_decision` (also when another save lands between the check and the save). Each member row keeps its own
`enabled` (default 1), and the site keeps its `enabled` unless `enabled` is sent (a new site is on). A yes/no is on
for `true`, `1`, `"1"`, `"true"` or `"yes"`, off for `false`, `0`, `"0"`, `"false"` or `"no"`; `null` leaves it as it
is (a member row: on); anything else is refused `action_invalid`. All of this holds on the computer's path too.

### Approve on the phone, started on a computer (P183)

Owner, 4 December 2026. When a person presses verify, approve or pay on a laptop, desktop, thin client or tablet
(a `qr` or `tablet` session) for one saved document, and has a phone registered for alerts, the action is refused
there with the code **`sent_to_phone`** instead of `phone_only`, and the item is sent to their phone. Nothing is
decided on the computer. Every other route (an API key, a session without a device, an Apple sign-in, an import, a
document that is not saved) is refused `phone_only` as before and sends nothing. So is a business document the app cannot decide: one
without an approval route, or without a step this person may take now (owner, 29 December 2026).

**The alert** has the kind `approve_on_phone` and carries, like every alert, only `about` (the sort of thing),
`mark` (the person's own mark for the document, the same as in `waiting`), `seq`, `needs` (`decide`) and `sound`.
It never carries a document type, a name or an amount, so nothing can be shown on a lock screen that the phone
does not already hold. The same press within 30 seconds sends nothing more.

#### `phone_pending` (GET), for the app

From the key phone only (`phone_only`). Answers `items`, oldest first, and `count`:

| Field | Meaning |
|---|---|
| `mark` | the alert's mark, to match the alert that was tapped |
| `doctype`, `name` | the document; open it with `approval` (or the attendance and sign-up calls for those kinds) |
| `action` | `verify`, `approve` or `pay`: what the person pressed on the computer |
| `about` | the sort of thing, as in the alert |
| `version` | the document's version **now**. If it differs from the version the app last showed, show "This item changed; review it again" before any button |
| `pressed_version` | the document's version when the person pressed the button on the computer (U1-a, 5 December 2026). **When it differs from `version`, the document changed after the press: show "This item changed; review it again" also at the first look.** Null for an item sent before this field existed |
| `pushed_at` | when it was last sent to the phone |
| `from` | `qr` or `tablet`: where it was started |

One alert tapped: open the item whose `mark` it carries. Several waiting: show this list. The decision itself is
made with the usual calls (`approval_decide` and the others) and their `version` and `request_id`; when it passes,
or when the document's route moved on because somebody else decided, the request is closed and leaves this list. A request also leaves the list when it is cancelled on the computer,
by the kill switch, when its document is deleted, or after `phone_request_keep_hours` (default 24, 1 to 72). The
item itself then still waits in the Inbox as before.

#### `phone_request_status` (GET), `phone_request_resend` (POST), `phone_request_cancel` (POST), for the computer

Each takes `doctype` and `name`, for the signed-in person's own request only. `phone_request_status` answers `state`
(`waiting`, `done`, `cancelled`, `expired`, or `none` when nothing was sent), `pushed_at`, `pushes`, `closed_at` and
`resend_after_s`; the computer asks it to update by itself. `phone_request_resend` is "Send again" (`too_soon`
within 30 seconds, `no_request` when nothing waits); `phone_request_cancel` closes the request (`no_request`).

**The Desk's "Sent to your phone" panel.** The refusal `sent_to_phone` carries, beside `code`, `phone_request`
(`doctype`, `name`): the document the action was for (only with this code). The Desk script
`public/custom_hr/phone-request-20261205.js` (in `app_include_js`) reacts to that code alone: it shows the panel with
the sentence to open the app on the phone and decide there, the state (waiting, done, cancelled, expired) asked of
`phone_request_status` every 5 seconds while the panel is open and the request waits, "Send again"
(`phone_request_resend`; the server's own answer, for example `too_soon`, is shown in the panel) and "Cancel"
(`phone_request_cancel`). When the state becomes done the panel closes and the document is reloaded. One panel per
document; closing it stops the asking. It decides nothing.

#### Several documents approved together

Several documents selected in a list and approved together do not send one alert each. Counted from the person's
first request, for 10 seconds:

| Request | Alert |
|---|---|
| the first | as for one document, at once: its sort in `about` (`payment`, `purchase` and so on) and its own `mark` |
| the second | one alert with `about` = `approvals` and a `mark` that stands for no document (it matches no item in `phone_pending`); `seq`, `needs` (`decide`) and `sound` as always |
| the third and later | none |

So the phone gets at most two alerts, however many documents. **For `about` = `approvals` the app says "Several
approvals wait on your phone" and opens the `phone_pending` list** instead of one item; the count comes from
`phone_pending`, never from the alert. It is good to refresh `phone_pending` on every `approve_on_phone` alert.
Each document still has its own item there and is decided separately, exactly as before. A document sent after
the 10 seconds is alerted as a first one again. "Send again" (`phone_request_resend`) sends one document's own
alert, with its own mark.

### `presence_incidents` (GET) and `presence_incident_decide` (POST)

The incidents (a person away today who acted) for HR: the HR Head, or the HR Exec of the person's site. An administrator gets an empty list, and
`not_allowed` for a decision, except the owner while one (27 December 2026; until then the admin too). The shape is unchanged: `name`, `user`, `employee`, `employee_name`
(the person's name; null when it is not known), `site`, `site_label` (the site's name as in bootstrap's
`sites[].label`; null without a site), `day`, `why`
(`absent`, `on_leave`), `state` (`Open`, `Suspended`, `Cleared`, `Lifted`), `suspended`, `actions`, `decided_by`,
`decided_at`, `decision_reason`, `version`. `presence_incident_decide` takes `name`, `decision` (`Suspend`: HR
confirms and the key is suspended; `Clear`: the activity was legitimate, the rest of the day passes; `Lift`: a
suspension ends), `reason` (5 to 1,000 characters; spaces and invisible characters do not count towards the 5), `version` and `request_id`; on the key phone; never by the person.
It answers `name`, `state` and `version`, and at a `Lift` also `key_still_suspended: true` when another incident of the same person is still Suspended:
this incident is lifted, the key stays locked until that one is lifted too (28 December 2026).
A `Lift` also answers `key_kept_by_admin: true` when an administrator's block of the person stands (its `Key Mark` has not ended): this incident is lifted,
nothing is sent to the sign-in service and the key stays as it is. Without such a block the field is not there. Both fields may be there; the app then says
this one. When an administrator decides at the same moment, a `Lift` may be answered `in_progress`: the app sends it again. The app's line, word for word (owner, 28 December 2026): "Lifted. An admin's block stays."
Refusals: `decision_invalid`, `reason_needed`, `not_found`, `not_allowed`, `changed`, `decided`,
`signin_service_error`, and the refusals above.

