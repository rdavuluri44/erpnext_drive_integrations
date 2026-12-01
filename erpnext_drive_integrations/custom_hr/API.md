# Custom HR: what each call takes and answers

For people building a client (the phone app, the field team web page) against the attendance functions of this
module. It covers the person's own check-in and check-out, team attendance, verification and approval, and the face
functions. The rules behind them are in the [module README](README.md).

Written from the code (`custom_hr/api.py`, `service.py`, `access.py`, `domain.py`, `face_service.py`,
`face_queue.py`, `attendance_exception.py`, `exception_rules.py`, `handshake.py`) by the owner's AI agent (Claude). The code is the authority: a change to a call updates this page in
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
| 401 | Not signed in, or the user is disabled | "Please sign in again." |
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
| `location_needed`, `location_invalid` | no usable location was sent (and no `no_location`) |
| `mock_location` | the phone reported a made-up location |
| `photo_needed` | the site wants a selfie and none was sent; for a team mark, a photograph of a present worker (P134) |
| `no_access` | `bootstrap` (403): the account may not use the app (P134) |
| `already_checked_in` | a check-in for this shift and day exists |
| `not_a_site_shift`, `no_shift` | the shift sent is not one of the site's; the site has none |
| `offline_too_old`, `time_future`, `time_needed`, `clock_invalid` | an offline time that cannot be accepted |
| `checkout_before_check_in`, `closed_automatically`, `no_open_check_in` | check-out |
| `not_yours`, `not_returned`, `reason_needed` | a correction |
| `no_employee`, `supervisor_records`, `not_your_site`, `company_mismatch` | who may check in where |
| `request_id_needed`, `request_id_used`, `remarks_too_long` | the request itself; `request_id_used` also for a request ID used by someone else or for another call (P157) |
| `request_id_mismatch` | the same request ID (or `capture_id`) sent again with other content, or a header and an argument that differ (P157) |
| `payload_invalid` | a `payload` that is no object (P157 review) |
| `in_progress` | 409: the first call with this request ID has not finished; send the same call again in a moment (P157) |
| `return_off`, `decision_unknown` | `review`: `Return` is no longer possible (P156); a decision that is not `Approve` or `Reject` |
| `not_allowed` | the person may not do this: for example `move` or `team_request` by anyone but the project's HR Exec, the HR Head or the admin (P159), `review` of a check-in that is confirmed through `hr_confirm`, `hr_confirm` by anyone the approval screen does not name, `team_request_decide` by anyone it does not name (owner, 1 December 2026) |
| `no_team` | `save_capture`, `face_capture`: the worker has no approved team yet (P159) |
| `other_department`, `not_your_team` | `save_capture` (and the face calls that mark): the worker belongs to another department than the ones the person marks for; or neither side names a department and the worker is not in the person's team (P159) |
| `already_marked` | `save_capture`: another supervisor recorded this worker for the shift first (P159) |
| `shift_moves_off` | `move` with `This shift`: workers are not moved for one shift any more (P159) |
| `no_department`, `same_team`, `supervisor_needed`, `request_pending`, `other_site`, `company_mismatch`, `site_disabled`, `already_assigned`, `own_request`, `approver_unknown`, `version_needed` | team requests (P159, see `team_request`) |
| `self_added` | `save_site` (and the Field Site form): the person saving adds themselves to the member list; another admin does it (P159) |
| `not_for_hr`, `already_decided` | `hr_confirm`: the check-in needs no HR confirmation; it was decided already |
| `pm_also_marks` | `save_site` (and the Field Site form): one person is the site's project manager and also a supervisor, engineer or HR Exec (owner, 1 December 2026; HR Exec since P159) |
| `changed` | `review`, `verify`, `self_correct`: the entry changed since the person opened it (417, `TimestampMismatchError`; P158) |
| `not_allowed` (also) | `verify` (403): not the engineer assigned to the entry's supervisor (P158) |
| `not_approver`, `own_record` | `review`: not an approver of the site; the person's own attendance, own submission, or an entry they verified (P158) |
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
| `submit`, `verify`, `review`, `review_many`, `hr_confirm`, `attendance_exception_review` | `request_id` | used when missing; refused when different |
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

**A time.** Every capture sends `gps_captured_at`, the time the location was fetched. It must lie within 5 minutes of
the capture time.

- Online, the capture time is the server's clock at arrival; the phone's clock is not used.
- Offline, the capture also sends `offline: true`, `device_captured_at` (the phone's clock when it was taken) and
  `clock_offset_s` (server minus phone, in seconds, measured at the last connection, for example from `bootstrap`'s
  `server_now`). The server adds the difference to both times. The corrected time must lie within the last day and
  not more than 2 minutes in the future.

**Identifiers the client makes:** `request_id` and `capture_id` are 16 to 80 characters from `A-Z a-z 0-9 _ -`.

**States of an attendance entry:** `Draft`, `Pending Verification`, `Submitted`, `Verified`, `Approved`, `Rejected`,
`Returned`. `Returned` comes only from before 1 December 2026: since then nobody returns an entry (neither the
approver nor the engineer); such entries stay readable and are still corrected. In `team`, a worker with no entry has the state `Not recorded`.

**Versions:** a team capture carries the entry's `revision`, and the server refuses an edit made from an older one.
`verify`, `review` and `review_many` take no version today.

## Start

### `bootstrap` (any)

Takes nothing. Answers who the person is and what they may do. An account that may not use the app at all (no site
of its own, not the attendance manager or System Manager, no HR role, and no active employee record) is refused with
**403** and the code `no_access` (P134), so the app can say "You are signed in, but this account may not use the
app". **HR and the admin need no Employee record** (P158): an HR Manager, an HR User or a
System Manager without one is let in, with `employee` null and no `check_in_sites`.

| Field | Meaning |
|---|---|
| `user`, `full_name` | The signed-in person |
| `employee` | Their Employee ID, or null when no active employee record is linked |
| `manager` | true for the admin: a System Manager, or the user Administrator (the role "Field Attendance Manager" is retired, owner 1 December 2026) |
| `hr` | true for an HR Manager or HR User (P158). A hint for the app's menus; every call checks the roles itself |
| `hr_head` | true for the HR Head: the role HR Manager, who works across every project (P159) |
| `server_now` | The server's clock (the site's local time, `YYYY-MM-DD HH:MM:SS`) |
| `server_now_utc` | The same moment in UTC, ISO 8601 with its offset: `2026-12-01T03:30:00+00:00` (P158) |
| `time_zone` | The site's time zone (System Settings), for example `Asia/Kolkata`; null if it cannot be read (P158) |
| `data_epoch` | The restore marker (P158): a whole number, 0 until the site's data is first put back from a backup, and a new, higher number after every restore or test refresh. When it differs from the one the app kept, the app asks `request_status` again for every save it still holds, since the server may have lost what arrived after the backup |
| `version` | The deployed release (P158): the version of these calls with the commit the server was built from, `0.2.0+<12 characters>` (for example `0.2.0+421473d0c1a2`); plain `0.2.0` when the deployment names no commit |
| `contract` | A 12-character fingerprint of what the apps depend on (the calls and the fields of the attendance records); it changes when they change |
| `minimum_app_version` | The oldest app version this site accepts (`number.number.number`; `0.0.0` without the site setting). The app applies it; the server refuses no call by version |
| `sites[]` | Sites where the person has a team role (all enabled sites for a manager; see `managed`), and since P159 the sites where they do HR's work: every enabled site for the HR Head, their project's for an HR Exec |
| `check_in_sites[]` | Sites where the person may check in themselves; empty when they have no employee record or a supervisor records them |
| `settings` | P141: one flat object of the app's operational settings, then the face numbers of Field Face Settings under their own names (`match_line`, `days_without_sync_stop`, ...). A key the server has no value for is left out, so the app uses its own default. Keys, defaults and ranges: README, "Phone app settings". `modules` is already resolved for the person (their roles' rows, else the company-wide list); `chat_announcement_posters` holds only roles that exist on the site |
| `settings_version` | P141: the number of the settings in force (0 until the first one is recorded). `phone_state` answers it too; a different number tells the app to read `bootstrap` again. A capture is judged by the settings in force when it was taken, never by an older number the phone sends |
| `employee_name` | P142: the Employee's name, or the user's full name without an Employee record |
| `roles` | P142: the person's roles, as `frappe.get_roles`, sorted. A hint for the app's screens; every call checks the roles itself |
| `role_word`, `role_words` | P142: the organisation's word for what the person is, for showing "Name (Supervisor)": the first that applies, and all that apply, from `Admin` (System Manager), `HR Head` (HR Manager), `HR Exec` (HR User), `Project Manager` (a site's approver), `Engineer` (a site's engineer), `Supervisor` (a site's supervisor). `role_word` is null and `role_words` empty when none applies |
| `latest_app_version` | P142: the release the download page really offers (marked current in Phone App Settings, its file there and matching its SHA-256); **left out** when it offers none |
| `app_download_url` | P143: the download page (`/app-download` on this site), open without signing in, with the QR code |
| `has_mailbox`, `mailboxes`, `office_mailbox` | M3: mailboxes are shared in the present setup (owner, 26 November 2026; no personal mailbox). `mailboxes` lists the addresses of every mailbox the person reaches on the mail server: the account they sign in as (the private `cloud_mail_logins`, else their own address; it may be a shared account) and every group account it belongs to, read through the mail alerts' account-listing login and kept for ten minutes. `has_mailbox` is true when there is at least one; `office_mailbox` is the first, or null (kept for the shape asked for in M3). The app lists every mailbox its own JMAP session gives |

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
`self_photo_required` and `own_face_required` (P155: the selfie is checked against the person's own registered face;
a selfie is then always required). The fence
is there so the client can warn before sending; the server decides.

Each of `shifts[]` (only the shifts the site has: a site with only a day shift has one; P134): `name`, `label`
(`Day` or `Night`), `start`, `end` (`HH:MM`), `attendance_date` (the date an
entry made now would belong to; a night shift belongs to the date it starts).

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
| `photo` | when the site wants it | The selfie; `check_in_sites[].self_photo_required` says whether it is needed |
| `latitude`, `longitude`, `accuracy_m`, `gps_captured_at` | yes, unless `no_location` | The place and its time |
| `no_location` | no | `true` when the phone has no location at all; send no coordinates with it |
| `mock_location` | no | `true` when the phone marks the location as made up; the check-in is then refused |
| `remarks` | no | At most 2,000 characters |
| `offline`, `device_captured_at`, `clock_offset_s` | offline only | See "A time" |

Answers `name`, `state`, `check_in_time`, `captured_offline`, `shift` and `attendance_date` (the ones the server
took), `location_missing`, and since 1 December 2026 `outside_fence` and `hr_confirmation_required`. The state is
`Submitted`, or `Approved` at once at a site that needs no approval or for the site's own approver (online only, and
never without a location).

**A site approver's (project manager's) own check-in at their own site** (owner, 1 December 2026: they go out on
official work) has **no fence**: outside it, or without a location (`no_location`), it is accepted, not refused,
and marked `outside_fence` or `location_missing` with `hr_confirmation_required: true`. It is then never approved
automatically and never goes to the site's approvers: HR and the admin are told (bell and Inbox, no names in the
text) and confirm or reject it with `hr_confirm`. Inside the fence it works as before (approved at once, online).
The location must still be accurate enough (`location_inaccurate`) and real (`mock_location`). Everyone else's own
check-in keeps the fence (`outside_fence`). Their own check-out works the same way since 1 December 2026 (see
`self_check_out`); everyone else's check-out keeps the fence.

Where `check_in_sites[].own_face_required` (P155: the site's "Face check at own check-in" is Required and face
attendance is on), the selfie is always needed and checked against the person's own registered face on the server:
refused with `face_not_registered` (no registered face), `own_face_not_matched` (below the match line), `not_live`,
`no_clear_face`, `engine_off` or `engine_failed`. The entry keeps the score as `face_score`.

A retry with the same `request_id` answers `name` and `state` only, and changes nothing. A second check-in for the
same shift and day is refused.

### `self_correct` (POST)

Puts a **returned** own check-in right and sends it again (P122). A **rejected** one cannot be corrected: a
rejection is final (code `rejected_final`; owner, 30 November 2026). Takes `payload`: `name` (the entry), `remarks`
(what was corrected; needed), `revision` (the one the screen showed; optional, as for decisions), `request_id`
(optional, as for `self_check_out`), the place as for `self_check_in` (or `no_location`), `mock_location`, and
`photo` when the entry has none and the site wants one.

Answers `name`, `state` (`Submitted`), `revision`, `location_missing`. The check-in time stays the first one; the
entry goes to the site's approvers again and is never approved without one.

### `self_check_out` (POST)

Takes `payload`: `name` (the check-in's entry), `latitude`, `longitude`, `accuracy_m`, `gps_captured_at` (or
`no_location`), `mock_location`, and the offline fields when offline. No photograph. A check-out without a location
says so in `checkout_method` (`Self check-out, no location`).

Answers `name`, `check_out_time`, `checkout_method` (`Self check-out` or `Self check-out (offline)`), and
`request_id` when `payload` had one. Since 1 December 2026 also `outside_fence` (the check-out was outside the site's
fence) and `hr_confirmation_required`.

**A site approver's (project manager's) own check-out at their own site** (owner, 1 December 2026, Q5: the same as
their check-in) has no fence: outside it, or without a location, it is accepted, `checkout_method` says
`, outside the fence` or `, no location`, the entry is marked `checkout_outside_fence` and `hr_confirmation_required`,
and HR and the admin are told (no names in the text). One HR decision covers the day: a check-in still waiting is
decided with its check-out; a day already approved stays approved and waits for HR's confirmation of the check-out
(`hr_confirm`; an earlier confirmation of the check-in is cleared, and kept in the entry's versions). Everyone else's
check-out keeps the fence (`outside_fence`). A repeat answers the check-out already recorded. It is refused before the check-in time and after the automatic check-out
12 hours later.

### `my_attendance` (GET)

Takes nothing. Answers the person's own check-ins, newest first, at most 100; an empty list when no employee record
is linked. Each: `name`, `site`, `shift`, `attendance_date`, `state`, `check_in_time`, `check_out_time`,
`checkout_method`, `captured_offline`, `location_missing`, `revision` (send it to `self_correct`), `review_remarks`,
`attendance` (the HR Attendance, once approved).

## Team attendance

### `team` (any)

Takes `site`, `shift`, and optionally `search` (part of a name or an Employee ID). `offset` is accepted but not used.

Who: anyone with a team role at the site, and the project's HR Exec, the HR Head and the admin (P159: they ask for
team changes). A supervisor or engineer sees their own workers and, since P159, every worker of the departments they
mark for (`other_team`); an approver, the HR Exec, the HR Head and the admin see all.

Answers `workers[]` (at most 500, by name), `total`, `truncated` (true when more than 500), `attendance_date`,
`missing` (workers with no entry, a draft or a returned one).

Each worker: `employee`, `employee_name`, `designation`, `machine_required`, `supervisor`, `locked` (HR or the
admin reserved this assignment; before 1 December 2026 an approver did), `assignment_source` (`Approver` for a
reserved one, the value older apps know), `entry` (the entry's name, or null when there is none or the person may not
open it), `state`, `revision`, and what the person may do: `can_capture`, `can_edit`, `can_transfer` (P159: the
project's HR Exec, the HR Head and the admin may **ask** for a team change; nobody moves a worker directly). Since
P159 also `department`, `other_team` (true for another team's worker of a department the person marks for: they may
mark them, and the entry is flagged for the project manager) and `team_request_pending` (a team request for the worker
waits for approval).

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
| `mock_location` | no | `true` when the phone marks the location as made up: the mark is refused with the code `mock_location`, nothing is kept, and the site's approvers and the attendance managers get a note naming the person whose phone it was and the worker (P136) |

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
straight to the project manager. A repeat answers the current state. An entry marked by hand is never approved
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
`state`, `work_mode`, `asset`, `machine_required`, `remarks`, `review_remarks`, `photo` (a private file address;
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
own supervisor, `captured_by` who marked).

### `entry_photo` (GET)

Takes `name`. Same people as `entry` (so also HR and the admin for a rejected entry with an exception). Answers the photograph itself (`image/jpeg`), not JSON; 404 when the entry has
none.

## Verification (the engineer)

### `verifications` (any)

Takes `site`. Who: a verifier at the site. Answers the entries waiting for this engineer, oldest first, at most 200:
`name`, `employee_name`, `attendance_date`, `shift`, `attendance_status`, `captured_by`, `revision`. An empty list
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
`captured_by_removed` (to flag them as a hand mark is), and `can_review` (false for the
person's own submission, own attendance, or an entry they verified). A project manager's check-in that needs HR's
confirmation is not listed here (see `hr_confirm`).

### `review` and `review_many` (POST)

`review` takes `name`, `decision` (`Approve` or `Reject`), `remarks` (optional, also for `Reject`; at most 2,000
characters), and optionally `revision` and `request_id`. It answers `name`, `state` (`Approved` or `Rejected`),
`attendance` (the HR Attendance made by the approval; `null` for a rejection), `revision` (the new one), and for
`Reject` also `exception` (the name of the attendance exception the rejection opened).

- **`Reject` is final** (owner, 30 November 2026): no HR attendance is made, the entry cannot be captured or
  corrected again, and the person who recorded it is told that the day is not counted. **It needs no reason**
  (owner, 1 December 2026; before, an empty remark was refused with `reason_needed`). **It opens one attendance
  exception** for HR and the admin (P156, below), in the same transaction. A repeat of `Reject` answers the same,
  with the same `exception` (`null` for an entry rejected before 1 December 2026), and opens no second one.
- **`Return`** is refused at every site (owner, 1 December 2026), with the code `return_off` (417), the code
  older apps already know from a site that did not allow it. The Field Site setting `return_for_correction` is gone;
  `save_site` ignores it when sent.
- **Every refusal carries a code** at the top of the answer (P158): `changed`, `not_approver`, `own_record` (403 for
  an entry the person verified, 417 otherwise), `not_ready`, `attendance_exists`, `remarks_too_long`, `return_off`,
  `decision_unknown`, `not_found`, `employee_inactive`.

`review_many` takes `names` (a list of 1 to 200) with the same `decision` and `remarks` for all, and optionally
`request_id`. An entry in `names` is its name, or `{"name": …, "revision": …}`. Each entry is reviewed on its own;
one refusal does not stop the rest. It answers a list, one per entry:

- decided: `name`, `state`, `attendance`, `revision`, `ok: true`, `code: "done"`, and for a rejection
  `exception`;
- not decided: `name`, `ok: false`, `error` (the sentence) and `code`:
  - `changed`: the entry is no longer what the person saw. Then also `state` and `revision` as they are now, and
    `decided_by` (a user) and `decided_at` when someone has reviewed it;
  - `not_allowed`: this person may not review it. Nothing about the entry is told;
  - `refused`: a rule refused it (not ready for approval, HR attendance already exists, remarks over 2,000
    characters, `Return`);
  - and always `rule` (P158): the rule's own code, as `review` answers it at the top (`changed`, `not_approver`,
    `own_record`, `not_ready`, `attendance_exists`, `return_off`, …). `code` keeps the three values above, so an
    older app reads it as before.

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
`check_out_time`, `checkout_method`, `checkout_outside_fence`, `checkout_only` and `can_confirm` (false for the
person's own). Anyone else: 403, `not_allowed`.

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
decision) and `can_decide`.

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
`default`) for the four items on the screen (`team_setup`, `team_change`, `away_check_in`, `supervisor_review`) and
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

Each of `items` now also carries `path`: where the thing opens in the Desk (`/desk/<document-type>/<ID>`, the ID
URL-encoded), for a thing the app has no screen of its own for (point 4.1).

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
| `amount`, `currency` | the amount as decimal text (`"12500.50"`) and its currency, **read from the document as it is now** (Payment Entry `paid_amount`; Purchase Order and Purchase Invoice `grand_total`; Expense Claim `total_claimed_amount`; the company's currency when the document has none); `null` for other types, and when the person may not read that field (field-level permissions) |
| `actions` | the workflow's actions this person may take now, in the workflow's order (`[]` on their own document) |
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
| `not_through_workflow` (403) | (from Frappe's own calls and the REST routes) a submit or cancel beside the workflow |
| `not_allowed` (403) | an action the workflow does not give this person now, or a document they may not read |
| `refused` | ERPNext refused the action; the sentence is ERPNext's own (a budget check, a missing field) |
| `version_needed`, `request_id_needed` | the call came without them |
| `request_id_mismatch` | this `request_id` was used for another document or another action |
| `action_missing`, `no_workflow`, `own_screen`, `not_found` (no `doctype` or `name` given) | as the words say |

Refusals carry only their own sentence: messages Frappe collected on the way are cleared, and ERPNext's sentence in
`refused` is plain text.

### Attendance review (point 4.3), confirmed

`review` and `review_many` already: check each entry's `revision` on the locked entry (`changed`); carry a
`request_id` out once; answer `review_many` per entry (`done`, `changed`, `not_allowed`, `refused`, with `rule`); and
refuse one's own entry or submission (`own_record`) and an entry the person verified.

## Attendance exceptions (the project manager and HR, P156, P159)

Two kinds (`kind`): a **Rejection** opens one **Field Attendance Exception** for the entry (see `review`); a
**Supervisor review** is opened by the server when a supervisor marked many workers by hand in a rolling seven days
(at most one per supervisor in seven days; no entry). A **rejected face capture** (`face_queue_reject`; owner,
1 December 2026) opens a Rejection too: a capture is no entry, so it names the capture (`face_capture`) and, as
`employee`, the worker the server suggested (or none). Since P159 (owner, 1 December 2026) a **rejection's**
exception is reviewed by the **project manager of the site** (attendance is theirs alone; the one who rejected
included), and a **supervisor review** by whom the approval screen names (`supervisor_review_approver`, by default
the project manager or the HR Head). The admin and the HR Head see every exception, a project manager and an HR Exec
their sites' ones; anyone else is refused with 403 and the code `not_allowed`. Nobody reviews an exception they
marked, one about their own attendance, or their own supervisor review (403, `not_allowed`). HR (the site's HR Exec
or the HR Head), never a project manager, records the corrected day's attendance; the project manager links it.

**An exception** is: `name`, `kind` (`Rejection` or `Supervisor review`), `opened_at`, `site`, `project`;
for a rejection `entry` (the Field Attendance Entry) or `face_capture` (the Field Face Capture), `employee`, `employee_name`, `attendance_date`,
`captured_by` (a user: who marked it), `rejected_by` (a user), `rejected_at`, `rejection_remarks` (may be empty);
for a supervisor review `supervisor` (a user), `window_from`, `window_to`, `hand_marks`, `team_marks`,
`hand_mark_percent` (the others `null`); then `state` (`Open`, `Under review` or `Closed`), `cause` (`Supervisor`,
`Process`, `Technical`, `Other` or `null`), `action_taken`, `attendance_record` (the HR Attendance HR recorded
after the rejection, or `null`), `correction_reason`, `reviewed_by` (a user or `null`), `reviewed_at`, `revision`
(1 when opened, one more at every review), `can_review` (this person may review it now, as above, and it is not
closed) and `days_open` (whole days since it was opened).

### `attendance_exceptions` (GET)

Takes optionally `site` (one site), `state` (`Open`, `Under review` or `Closed`; any other value is refused with
417, code `state_unknown`) and `kind` (`Rejection` or `Supervisor review`; otherwise `kind_unknown`). Without
`state`: those not closed (`Open` and `Under review`). Answers a list of exceptions as above, oldest first, at most
200.

### `attendance_exception_detail` (GET)

Takes `name`. Answers the exception as above, plus `causes` (the list of causes, in order) and `entry_details`, the
rejected entry as it is now: `state`, `attendance_status`, `shift`, `entry_type`, `work_mode`, `asset`,
`captured_at`, `check_in_time`, `remarks`, `review_remarks`, `latitude`, `longitude`, `accuracy_m`,
`location_missing`, `captured_offline`, `face_chosen_by`, `face_score`, `face_registration_unconfirmed`,
`verified_by`, `verification_method`, `verification_flagged`, `verification_remarks`, and `has_photo` (the
photograph itself through `entry_photo`); `null` for a supervisor review or a rejected capture. And
`capture_details` for a rejected face capture: `state`, `shift`, `captured_at`, `captured_offline`, `decision`,
`note`, `suggested_employee`, `remarks`, `source`, `phone_how`, `server_score`, `reason`, `has_photo`; `null`
otherwise. An unknown name: 404, code `not_found`.

### `attendance_exception_review` (POST)

Takes `name`, and optionally `cause`, `action_taken`, `state` (`Under review` or `Closed`), `revision` (the revision
the person opened), `request_id` (as on the other saves: a repeat answers the first answer, with
`repeated: true`), and for a rejection `attendance_record` (an HR Attendance) with `correction_reason` (at most 500
characters). A value that is not sent keeps what is there; an empty one clears it.

**A rejected day is not counted** (owner, 1 December 2026). When HR finds that the worker did work, HR records the
attendance in its own Attendance screen with the reason (allowed by hand for a field worker only to a reviewer,
for the employee and date of an open rejection exception), and links it here. The server creates no attendance. The
record must be for the same employee and date as the rejected entry and not cancelled. Without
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
| `cause_needed`, `action_needed` | closing needs a cause and the action taken |
| `cause_unknown` | the cause is not one of `causes` |
| `state_unknown` | the state is not `Under review` or `Closed` (nobody moves one back to `Open`) |
| `action_too_long` | the action taken is over 2,000 characters |
| `correction_reason_needed`, `correction_reason_too_long` | an attendance record needs a reason, at most 500 characters |
| `attendance_not_found`, `attendance_cancelled`, `attendance_mismatch` | no such Attendance; it is cancelled; it is not for the rejected entry's employee and date |
| `correction_not_for_kind` | a supervisor review has no attendance to link |

## Face attendance

Face attendance is always on (owner, 1 December 2026, after the legal opinion): there is no server-wide switch, and
the refusal `face_off` ("Face attendance is switched off on this site.") is no longer sent; an app may keep handling
it. Without a face engine, face checks answer `engine_off`.

**Every face refusal carries a `code` (P135)**, at the top of the answer beside the sentence, as the own check-in
does. The codes are listed at the end of this page ("Face refusal codes"). A refusal by the hourly limit is Frappe's
429 with the code `limit_reached`; the limits are admin settings (Field Face Settings).

### `face_enrol` (POST)

Takes `employee`, `photos` (a list of 1 to 10 photographs, several angles) and `consent`: `accepted: true`,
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

### `face_registrations_pending` (GET)

Takes `site` (optional). Who: the project manager (approver) of the workers' sites: each sees the registrations of
the workers of their sites, of every kind (owner, 1 December 2026: an HR manager no longer sees or decides them; a
worker without a site is listed for nobody). Answers
`registrations[]`: `employee`, `employee_name`, `site`, `registered_by`, `registered_at`, `look_alike` (true for
the look-alike override), `replaces_a_face` (true when templates are in use today), `may_decide` (false for the
person's own registration), and since P135 `kind` (`first` since 1 December 2026, `second`, `look_alike`,
`reregistration`, `after_deletion`, and since P159 `model_change`: registered again after the face model changed,
when the server could not confirm it is the same person as the confirmed old face),
`requested_by` and `request_reason` (a re-registration's request), `failed_photos_score` (the new face against the
failed photos), and `version` (the waiting registration's time, to send back with the decision). No templates, no
photographs.

### `face_registration_decide` (POST)

Takes `employee`, `decision` (`Confirm` or `Reject`) and `reason` (needed for `Reject`; at most 500 characters),
and, optional (owner, 1 December 2026): `version` from `face_registrations_pending`, so a registration that changed
since it was opened is not decided (`changed`, 417), and `request_id`, so a repeat gets the first answer.
Who: only the project manager (approver) of the worker's site, as a member of its list (P159: never the admin), for every kind (`first`, `second`, `look_alike`,
`reregistration`, `after_deletion`; owner, 1 December 2026: confirming is an approval, the project manager's job),
never the person who registered the face nor the one who asked for the re-registration nor the worker
(`not_allowed`). A worker without a site is refused with `worker_has_no_site` ("This worker has no site, so no project
manager can confirm the face. Assign the worker to a site first."): nobody else decides in their place. `Confirm` puts the new templates in use, removes the old face's self-update templates and
starts the worker's failed attempts and picks afresh; `Reject` deletes them (a look-alike with no earlier face keeps
no record, and its consent is ended). The request of a re-registration is closed as approved or rejected. Answers
`employee`, `decision`, `record_removed`. The person who registered it is told.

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
`captured_by`, `captured_at`, `captured_offline`, `accuracy_m`, `photo` (a private file address), `decision`,
`candidates[]`, `note`, `employee`, `entry`, `remarks`, and since 1 December 2026 `suggested_employee` and
`suggested_employee_name` (the worker the server's own face match found; null when it found none) and `can_approve`
(true when there is a suggestion and the capture waits). `face_queue_mine` never names the suggestion (null, false):
the supervisor may not record that worker.

### `face_queue_resolve` and `face_queue_reject` (POST)

**The project manager approves the server's suggestion, or rejects the capture** (owner, 1 December 2026): never
another worker by name. `face_queue_resolve` takes `name`, and optionally `employee` (when sent, it must be the
suggested worker: otherwise 403, `not_suggested`), `work_mode`, `asset`, `remarks`; it records and submits the
attendance for the suggested worker, as the server's match (`face_chosen_by: matched`), under the same rules as
`save_capture` and `submit`. A capture without a suggestion is refused with `no_suggestion` (417): reject it.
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
`not_received`), `keep_days` (how long the server keeps IDs) and `found[]`:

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
  entries now; the role ended or the phone was removed), `stop_marking_after_days`, `wipe_after_days` (count from the
  last answer the phone received), `server_now`, `last_contact`, and since P158 `server_now_utc`, `time_zone` and
  `data_epoch`, as `bootstrap` answers them, and since P141 `settings_version` (a different number than the one the
  app holds: read `bootstrap`'s `settings` again).
- `limits`: `match_line`, `match_margin`, `resembles_floor`, `live_ok`, `live_floor`, `reregistration_attempts`,
  `reregistration_days`, `reregistration_min_hours`, `attempt_window_minutes`, `picks_before_block`,
  `failed_checks_mark_by_hand` (failed checks **in a row of a capture session** since P155),
  `hand_marks_before_reregistration` (P155; in a rolling 7 days),
  `days_without_sync_stop`, `days_without_contact_wipe`, `capture_per_hour`, `identify_per_hour`.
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
or a phone with this key, and has not lifted it). A refused phone is recorded and gets no face data. Register again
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
approvers and the attendance managers get the team path's note, once per `capture_id`. The rest of the sync goes on.

### `face_reregistration_request` (POST)

Takes `employee`, `reason` (10 to 300 characters) and `request_id`. Who: the worker's own supervisor or engineer.
Refused with `reregistration_not_open` (the answer carries `standing`) until the rule of `reregistration_attempts`
failed attempts is met, or (P155) `hand_marks_before_reregistration` marks by hand (or by a picked name) of the
worker in a rolling 7 days. A re-registration still needs a photo of a failed attempt the server checked:
a hand mark's photo counts, once the server has compared it. Answers `request`, `state` (`Open`), `standing`, or `already_asked: true` with the open
request. The project manager is told. Then register the worker again with `face_enrol` (with a connection); the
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
(System Manager, or Administrator); anyone else is refused (403, `not_allowed`). The phone wipes at its next contact (and after `days_without_contact_wipe` in any case).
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
and engineers of an enabled site; not project managers), the voice
files and the notices for anyone signed in. The list comes from the publisher pins (`deployment/face-models.json`,
written into the folder by `tools/fetch_face_addon.py`): the face part is `auraface_glintr100.onnx`,
`MiniFASNetV2.onnx`, `MiniFASNetV1SE.onnx`, `face_landmarker.task`, `strangers.bin` and (optional) `ict468.bin`; the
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
| `not_allowed`, `not_your_worker` | the person may not do this, or not for this worker |
| `not_active_employee`, `not_registered` | the worker is not active, or has no registered face |
| `limit_reached` | the hourly limit (429), or the sync's captures in the last hour |
| `phone_not_registered`, `phone_not_attested`, `phone_revoked`, `phone_key_unsupported` | the phone |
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
  show_percentage_stats, call, args}], skipped: [{name, reason}]}`. The phone reads each figure by calling `call`
  with `args`, as the person, so ERPNext's permissions decide what is counted. `call` is
  `frappe.desk.doctype.number_card.number_card.get_result`, or a Custom card's method only when the admin allowed it
  (otherwise the card is skipped with `custom_card`); an allowed method is a whitelisted GET method, never
  `frappe.client`, and the phone calls it with GET. Other skip reasons: `report_card`, `dynamic_filters`,
  `filters_invalid`, `no_method`, `no_card`, `no_doctype`. `money` marks a figure with a currency; alerts, the locked screen and the stored
  copy carry no amounts.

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
who is a project manager at one site and a supervisor or engineer at another. There is no move between sites; `enroll` (the
admin) assigns a worker without an assignment. `save_site` refuses a site where one person is the project manager and
a supervisor or engineer (`pm_also_marks`). Other ERPNext approvals use Frappe's own
`frappe.model.workflow.get_transitions` and `apply_workflow`; those take no request ID and no revision from us yet.
