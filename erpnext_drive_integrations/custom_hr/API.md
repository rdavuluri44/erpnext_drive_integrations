# Custom HR: what each call takes and answers

For people building a client (the phone app, the field team web page) against the attendance functions of this
module. It covers the person's own check-in and check-out, team attendance, verification and approval, and the face
functions. The rules behind them are in the [module README](README.md).

Written from the code (`custom_hr/api.py`, `service.py`, `access.py`, `domain.py`, `face_service.py`,
`face_queue.py`) by the owner's AI agent (Claude). The code is the authority: a change to a call updates this page in
the same pull request.

## How to call

- **Address:** `/api/method/erpnext_drive_integrations.custom_hr.api.<name>`, as the signed-in person.
- **Method:** given per call. "POST" means POST only; "GET" means GET only; "any" accepts both.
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
| 403 | Signed in, but not allowed | no access to the site; not the person's own submission; face attendance switched off |
| 404 | The record named does not exist | an unknown entry name; an entry with no photo |
| 417 | A rule refused the request | outside the fence; location too old; already submitted; record changed |

The sentence is in the answer's `_server_messages` (and `exception`). A client can tell the kinds apart by status.
Within 417 one case has a name of its own: a decision on a record that changed since the person opened it answers
with `exc_type` `TimestampMismatchError` (see "Request IDs and revisions").

**Refusal codes (P122):** a refusal of the person's own check-in, correction or check-out also carries `code` at
the top of the answer, beside the sentence:

| Code | Why |
|---|---|
| `outside_fence` | the place is outside the site's fence |
| `location_inaccurate` | the location is less accurate than the site allows |
| `location_old` | the location is older than five minutes |
| `location_needed`, `location_invalid` | no usable location was sent (and no `no_location`) |
| `mock_location` | the phone reported a made-up location |
| `photo_needed` | the site wants a selfie and none was sent |
| `already_checked_in` | a check-in for this shift and day exists |
| `not_a_site_shift`, `no_shift` | the shift sent is not one of the site's; the site has none |
| `offline_too_old`, `time_future`, `time_needed`, `clock_invalid` | an offline time that cannot be accepted |
| `checkout_before_check_in`, `closed_automatically`, `no_open_check_in` | check-out |
| `not_yours`, `not_returned`, `reason_needed` | a correction |
| `no_employee`, `supervisor_records`, `not_your_site`, `company_mismatch` | who may check in where |
| `request_id_needed`, `request_id_used`, `remarks_too_long` | the request itself |
| `refused` | any other rule; the supervisors' screens still answer only this |

Inside `review_many` the code of each entry is in its own result, never at the top.

### Request IDs and revisions (P103)

**Every save answers with the request ID the client sent**, as `request_id`.

- The calls that make an entry (`self_check_in`, `save_capture`) need one and keep it on the entry, as before.
- The calls that only change an entry (`submit`, `self_check_out`, `verify`, `review`, `review_many`) take
  `request_id` as an optional argument (`self_check_out`: inside `payload`). With it, the call is carried out
  **once**: a repeat with the same ID changes nothing and answers the first answer again, with `repeated: true`.
  An ID is 16 to 80 characters of `A-Z a-z 0-9 _ -`. It belongs to the person and the call that used it first;
  used by someone else or for another call it is refused ("This request identifier is already used."). When a
  call is refused, its ID is not used up: the same ID can be sent again after the correction. IDs are kept 90 days.
- Without `request_id` these calls behave as before, and their answers are unchanged.

**A decision is made on the revision the person saw.** `approvals`, `verifications`, `team` and `entry` give each
entry's `revision`. `verify` and `review` take it back as `revision`; `review_many` takes each entry as
`{"name": …, "revision": …}`. When the entry has changed since, nothing is decided and the call is refused (417,
`TimestampMismatchError`, "This record changed after you opened it. Refresh before deciding."). Without a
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

**States of an attendance entry:** `Draft`, `Pending Verification`, `Submitted`, `Verified`, `Approved`, `Returned`.
In `team`, a worker with no entry has the state `Not recorded`.

**Versions:** a team capture carries the entry's `revision`, and the server refuses an edit made from an older one.
`verify`, `review` and `review_many` take no version today.

## Start

### `bootstrap` (any)

Takes nothing. Answers who the person is and what they may do.

| Field | Meaning |
|---|---|
| `user`, `full_name` | The signed-in person |
| `employee` | Their Employee ID, or null when no active employee record is linked |
| `manager` | true for a Field Attendance Manager or System Manager |
| `server_now` | The server's clock |
| `version` | The version of these calls (`0.2.0`) |
| `contract` | A 12-character fingerprint of what the apps depend on (the calls and the fields of the attendance records); it changes when they change |
| `minimum_app_version` | The oldest app version this site accepts (`number.number.number`; `0.0.0` without the site setting). The app applies it; the server refuses no call by version |
| `sites[]` | Sites where the person has a team role (all enabled sites for a manager) |
| `check_in_sites[]` | Sites where the person may check in themselves; empty when they have no employee record or a supervisor records them |

Each of `sites[]`: `name`, `label`, `project`, `project_name`, `company`, `supervisor`, `approver`, `verifier`
(true or false, what the person is there), `shifts[]`, `shift_now` (the shift the server takes now, as in
`check_in_sites[]`; null for a site without shifts), `face_on` (true where face attendance is switched on; today the
same for every site of a deployment, from the site configuration), `supervisors[]` (`user`, `label`), `assets[]`
(`name`, `label`).

Each of `check_in_sites[]`: `name`, `label`, `project`, `latitude`, `longitude`, `radius_m`, `maximum_accuracy_m`,
`shifts[]`, `shift_now` (the shift the server would take for a check-in now) and `self_photo_required`. The fence
is there so the client can warn before sending; the server decides.

Each of `shifts[]`: `name`, `label` (`Day` or `Night`), `start`, `end` (`HH:MM`), `attendance_date` (the date an
entry made now would belong to; a night shift belongs to the date it starts).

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
took) and `location_missing`. The state is `Submitted`, or `Approved` at once at a site that needs no approval or
for the site's own approver (online only, and never without a location).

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
`request_id` when `payload` had one. A repeat answers the check-out already recorded. It is refused before the check-in time and after the automatic check-out
12 hours later.

### `my_attendance` (GET)

Takes nothing. Answers the person's own check-ins, newest first, at most 100; an empty list when no employee record
is linked. Each: `name`, `site`, `shift`, `attendance_date`, `state`, `check_in_time`, `check_out_time`,
`checkout_method`, `captured_offline`, `location_missing`, `revision` (send it to `self_correct`), `review_remarks`,
`attendance` (the HR Attendance, once approved).

## Team attendance

### `team` (any)

Takes `site`, `shift`, and optionally `search` (part of a name or an Employee ID). `offset` is accepted but not used.

Who: anyone with a team role at the site. A supervisor or engineer sees their own workers; an approver sees all.

Answers `workers[]` (at most 500, by name), `total`, `truncated` (true when more than 500), `attendance_date`,
`missing` (workers with no entry, a draft or a returned one).

Each worker: `employee`, `employee_name`, `designation`, `machine_required`, `supervisor`, `locked` (an approver
fixed this assignment), `assignment_source`, `entry` (the entry's name, or null when there is none or the person may
not open it), `state`, `revision`, and what the person may do: `can_capture`, `can_edit`, `can_transfer`.

### `save_capture` (POST)

Records or corrects one worker's attendance as a draft. Takes `payload`:

| Field | Needed | Meaning |
|---|---|---|
| `site`, `shift`, `employee` | yes | The worker must be on the person's team for that shift |
| `request_id` | yes | Names the entry; unique per entry |
| `capture_id` | yes | Names this attempt; the same one, with the same payload, on a retry |
| `attendance_status` | no | `Present` (default) or `Absent` |
| `photo` | when Present | Not needed again when the entry already has one |
| `latitude`, `longitude`, `accuracy_m`, `gps_captured_at` | for a new entry, and whenever a photo is sent | The place and its time |
| `work_mode`, `asset` | when the worker needs a machine | `Operating` with an `asset` of the site, or `Standby`; otherwise `Not applicable` (default) and no asset |
| `remarks` | when Absent | At most 2,000 characters |
| `name`, `revision` | when correcting | The entry and the revision the client last saw |
| `chosen_by` | no | How the worker was chosen: `matched` (the server's face match), `picked` (from the workers `face_identify` offered) or `by_hand`. Kept read-only on the entry as `face_chosen_by`; older apps send nothing |
| `score` | no | The face score (a number from -1 to 1) of the chosen worker, or null; only with `chosen_by`. Kept as `face_score` |
| `offline`, `device_captured_at`, `clock_offset_s` | offline only | See "A time" |

Answers `name`, `state` (`Draft`), `revision`.

- A retry with the same `capture_id` and the same payload answers the same; with a changed payload it is refused.
- When the entry is already submitted, the same `request_id` answers `name` and `state`; another one is refused.
- A correction from an older `revision` is refused ("This record changed. Refresh before editing.").
- One entry per worker, date and shift; an entry made by another supervisor is refused.
- A rejected entry is final: a new capture over it is refused (code `rejected_final`).
- While a second face registration of the worker waits for confirmation, the entry is marked
  `face_registration_unconfirmed` and always goes to the project manager.

### `submit` (POST)

Takes `name`, and optionally `request_id`. Only the person who captured the entry; not for self check-ins.

Answers `name`, `state`: `Pending Verification` (only where the site's `engineer_verification` is on and the
supervisor has an engineer), `Verified` (the engineer captured it), `Submitted`, or `Approved` (a site that needs no
approval, online). With `engineer_verification` off (the default since 30 November 2026), a sent entry goes
straight to the project manager. A repeat answers the current state.

### `my_records` (any)

Takes nothing. Answers the entries the person captured at their sites, last changed first, at most 100: `name`,
`employee`, `employee_name`, `site`, `shift`, `attendance_date`, `state`, `review_remarks`.

## Looking at one entry

### `entry` (any)

Takes `name`. Who: the person who captured it, the engineer of its supervisor and the site's approvers (both once it
is no longer a draft), the person themselves for a self check-in, and managers.

Answers `name`, `employee`, `employee_name`, `site`, `project`, `attendance_date`, `shift`, `attendance_status`,
`state`, `work_mode`, `asset`, `machine_required`, `remarks`, `review_remarks`, `photo` (a private file address;
use `entry_photo`), `latitude`, `longitude`, `accuracy_m`, `captured_at`, `captured_by`, `responsible_supervisor`,
`check_in_time`, `auto_checkout_at`, `check_out_time`, `checkout_method`, `verified_by`, `verified_at`,
`verification_method`, `revision`, `request_id`, `attendance`, `face_chosen_by`, `face_score`,
`face_registration_unconfirmed`, and what the person may do now: `can_review`, `can_verify`, `can_reject` (the
same as `can_review`) and `can_return` (only where the site's `return_for_correction` is on).

### `entry_photo` (GET)

Takes `name`. Same people as `entry`. Answers the photograph itself (`image/jpeg`), not JSON; 404 when the entry has
none.

## Verification (the engineer)

### `verifications` (any)

Takes `site`. Who: a verifier at the site. Answers the entries waiting for this engineer, oldest first, at most 200:
`name`, `employee_name`, `attendance_date`, `shift`, `attendance_status`, `captured_by`, `revision`. An empty list
when no supervisor is assigned to them.

### `verify` (POST)

Takes `name`, `decision` (`Verify` or `Return`), `remarks` (needed for `Return`; at most 2,000 characters), and
optionally `revision` and `request_id`.

Who: the engineer assigned to the entry's supervisor; never the person who captured it, never the person whose
attendance it is, never a self check-in.

Answers `name`, `state` (`Verified` or `Returned`), `revision` (the new one). A repeat of `Verify` by the same
person answers the same.

## Approval (the site's approvers)

### `approvals` (any)

Takes `site`, and optionally `shift` (then only that shift's current attendance date). Who: an approver at the site.

Answers the entries ready for approval, oldest first, at most 200: `name`, `site`, `employee`, `employee_name`,
`attendance_date`, `shift`, `attendance_status`, `state`, `work_mode`, `asset`, `captured_by`, `submitted_at`,
`entry_type` (`Self` for a self check-in), `captured_offline`, `check_in_time`, `accuracy_m`,
`verification_required`, `verified_by`, `verification_method`, `revision`, `face_chosen_by`, `face_score`,
`face_registration_unconfirmed`, and `can_review` (false for the
person's own submission, own attendance, or an entry they verified).

### `review` and `review_many` (POST)

`review` takes `name`, `decision` (`Approve`, `Reject`, or `Return` where the site allows it), `remarks` (needed
for `Reject` and `Return`; at most 2,000 characters), and optionally `revision` and `request_id`. It answers
`name`, `state` (`Approved`, `Rejected` or `Returned`), `attendance` (the HR Attendance made by the approval),
`revision` (the new one).

- **`Reject` is final** (owner, 30 November 2026): no HR attendance is made, the entry cannot be captured or
  corrected again, and the person who recorded it is told that the day is not counted. A repeat of `Reject` answers
  the same.
- **`Return`** (send back to correct) is refused with code `return_off` unless the site's Field Site setting
  `return_for_correction` is on; **off by default**.

`review_many` takes `names` (a list of 1 to 200) with the same `decision` and `remarks` for all, and optionally
`request_id`. An entry in `names` is its name, or `{"name": …, "revision": …}`. Each entry is reviewed on its own;
one refusal does not stop the rest. It answers a list, one per entry:

- decided: `name`, `state`, `attendance`, `revision`, `ok: true`, `code: "done"`;
- not decided: `name`, `ok: false`, `error` (the sentence) and `code`:
  - `changed`: the entry is no longer what the person saw. Then also `state` and `revision` as they are now, and
    `decided_by` (a user) and `decided_at` when someone has reviewed it;
  - `not_allowed`: this person may not review it. Nothing about the entry is told;
  - `refused`: a rule refused it (not ready for approval, HR attendance already exists, no remark for a reject
    or a return, a return where the site does not allow it).

With `request_id` the answer is `{"results": [the list], "request_id": …}`, since a list has no place for the ID.

Who: an approver of the entry's site; never the person who captured it, the person whose attendance it is, or the
person who verified it. A repeat of `Approve` on an approved entry answers the same. An approval is refused when HR
attendance for that worker, date and shift already exists; nothing is overwritten.

## Face attendance

Every call here except `face_withdraw` answers 403 ("Face attendance is switched off on this site.") unless the
site's configuration switches face attendance on.

### `face_enrol` (POST)

Takes `employee`, `photos` (a list of 1 to 10 photographs, several angles) and `consent`: `accepted: true`,
`identity_checked: true`, `agreement_version`, `language` (each at most 40 characters).

Who: HR, a manager, an approver of the worker's site, or the worker's own supervisor or engineer.

Answers `employee`, `angles`, `consent` (the consent record), `live_step_passed`, `look_alike_override`, and
`awaiting_confirmation`. **A second registration** (the worker's face is already enrolled with the current model,
or the look-alike override is used) waits for the project manager of the worker's site or an HR manager
(`face_registration_decide`); until then its templates are not used for matching, the earlier ones (if any) stay in
use, and the site's approvers are told. Otherwise enrolling again (for example after a model change) replaces the
earlier templates at once. The
photographs are not kept. Refused when a photograph looks like a photo of a photo or a screen, and when the face is
already enrolled as another employee (only HR and the Field Attendance Manager are told which one).

### `face_identify` (POST)

Takes `site`, `photo` (`shift` is still accepted and no longer needed). Who: a supervisor or engineer at the site;
on a test site with `hr_may_capture`, HR too (identification only; `face_capture` stays with supervisors and
engineers). The photograph is compared with every active employee deployed on any site of the site's project; the
answer names only workers the caller may record (HR on a trial site: all).

Answers `decision` (`match`, `uncertain` or `none`), `employee` (on a match), `candidates[]` (`employee`,
`employee_name`, `score`), `note` (when the live-face check or another team changed the decision), `deployed`,
`not_enrolled` and `needs_re_enrolment` (counts among those workers). On a trial site (`test_crowd` or
`hr_may_capture`) also `live` (0 to 1, the chance of a live face), and with `test_crowd` a `crowd` object (`size`,
`closest`, `index`, `wins`: a synthetic stranger came out on top).

### `face_sites` (GET)

The sites the person may use for faces: all enabled sites for HR and the Field Attendance Manager, otherwise the
person's own. Answers `sites[]` (`name`, `site_name`, `project`), `match` (the threshold), `hr_may_capture`, and
`test_crowd` (its credit line, or null when off).

### `face_people` (GET)

Takes `site`. Who: HR and the Field Attendance Manager see every worker deployed on the site's project; a member of
the site (supervisor, engineer, approver) sees only the workers they may enrol. Answers `workers[]` (`employee`,
`employee_name`, `designation`, `site`, `face`: `enrolled`, `enrol again`, `awaiting confirmation` or `not
enrolled`, `awaiting_confirmation`, `may_enrol`).

### `face_registrations_pending` (GET)

Takes `site` (optional). Who: an HR manager (every site) or the site's project manager (approver). Answers
`registrations[]`: `employee`, `employee_name`, `site`, `registered_by`, `registered_at`, `look_alike` (true for
the look-alike override), `replaces_a_face` (true when templates are in use today), `may_decide` (false for the
person's own registration). No templates, no photographs.

### `face_registration_decide` (POST)

Takes `employee`, `decision` (`Confirm` or `Reject`) and `reason` (needed for `Reject`; at most 500 characters).
Who: the project manager of the worker's site or an HR manager, never the person who registered the face again nor
the worker. `Confirm` puts the new templates in use; `Reject` deletes them (a look-alike with no earlier face keeps
no record, and its consent is ended). Answers `employee`, `decision`, `record_removed`. The person who registered
it is told.

### `face_agreement` (GET)

Takes nothing; any signed-in person, whether face attendance is on or not. Answers the agreement the registration
screen shows: `version` (the site configuration's `custom_hr_face.agreement.version`, else the draft version of
`docs/sop/face-attendance-agreement.md`), `default_language` (`English`, which governs), `languages[]` and `texts`
(language to text, from `custom_hr_face.agreement.texts`; empty until the deployment sets them). The app sends
the `version` and the language shown back in `face_enrol`'s `consent`.

### `face_withdraw` (POST)

Takes `employee`, `reason` (needed). Same people as `face_enrol`. Works whether face attendance is on or off.
Answers `employee`, `templates_deleted` (true or false).

### `face_capture` (POST)

A team photograph sent without choosing the worker. Takes `payload`: `site`, `shift`, `capture_id`, `photo`,
`latitude`, `longitude`, `accuracy_m`, `gps_captured_at`, and the offline fields when offline.

Answers the capture: `name`, `state`, `decision`, `employee`, `entry`, `note`.

- `Matched`: recognised, recorded and submitted in the supervisor's name; `entry` names the attendance entry.
- `Needs review`: waits for the site's approvers; `note` says why when there is a reason.

A retry with the same `capture_id` answers the same capture.

### `face_queue_pending` and `face_queue_mine` (any)

Both take `site`. `face_queue_pending` (approvers) answers the captures that need review; `face_queue_mine` answers
the person's own captures of the last three days. Oldest first, at most 200.

Each: `name`, `state` (`Needs review`, `Matched`, `Resolved` or `Rejected`), `site`, `shift`, `attendance_date`,
`captured_by`, `captured_at`, `captured_offline`, `accuracy_m`, `photo` (a private file address), `decision`,
`candidates[]`, `note`, `employee`, `entry`, `remarks`.

### `face_queue_resolve` and `face_queue_reject` (POST)

`face_queue_resolve` takes `name`, `employee`, and optionally `work_mode`, `asset`, `remarks`; it records and submits
the attendance for that worker under the same rules as `save_capture` and `submit`. `face_queue_reject` takes `name`
and `reason` (needed).

Who: an approver of the site; never the person who took the capture, and nobody for their own attendance. A capture
already decided is refused.

Both answer the capture as `face_capture` does, with the state `Resolved` or `Rejected`.

## What happened to my request

### `request_status` (GET)

Takes `request_id`. For the signed-in person's own IDs only. Answers `request_id` and `found[]`:

- `what: "call"`: a call carried out with this ID: `method`, `at`, `entry`, `answer` (what the call answered), and
  `state_now` (the entry's state now);
- `what: "record"`: the entry this ID made (`self_check_in`, `save_capture`): `entry`, `at`, `state_now`,
  `revision`, and `notices` (how many notices were written about it; a number, not their text or receivers).

An ID that belongs to someone else and an ID that never arrived both answer an empty `found`.

## Site boundary (P177)

Method path `erpnext_drive_integrations.custom_hr.site_boundary_service.<call>`. A refusal answers HTTP 409 with
`{"ok": false, "code": ..., "message": ...}`; the codes are in `docs/guides/site-boundary.md`.

| Call | Who | Takes | Answers |
|---|---|---|---|
| `issue_token` (POST) | admin | `site`, `user` | `{ok, token, name, expires_at}`; the token is shown once, give it to the person in the app |
| `cancel_token` (POST) | admin | `token` (its `name`) | `{ok}` |
| `start` (POST) | admin, or the invited person | `site`, `token` (the invited person) | `{ok, session, settings: {point_accuracy_m, max_points, min_area_m2, max_area_m2}}` |
| `add_points` (POST) | who started it | `session`, `points`: `[{latitude, longitude, accuracy_m, device_captured_at}]` in walking order | `{ok, count}`; one point too inaccurate refuses the batch (`point_inaccurate`) |
| `close` (POST) | who started it | `session`, `signed`, `signature` | `{ok, site, points, area_m2}`; a signature refusal leaves the session open to retry, a shape refusal closes it as refused |
| `cancel` (POST) | who started it | `session` | `{ok}` |
| `boundary` (GET) | admin, the site's people | `site` | `{ok, points: [[lat, lon], ...], current, history, margin_m}` |

- The app may record points by tap at corners or automatically as the person walks; send them in the order walked,
  in batches. The closing side is implied; sending the first point again at the end is fine.
- **One signature per recording, at close (N16)**, by the key phone's key (one fingerprint, not one per point):
  - `signed` = base64url of UTF-8 JSON `{user, site, session, points: [[seq, latitude, longitude, accuracy_m,
    device_captured_at], ...], closed_at}`, `seq` 1..n in walking order, values exactly as sent to `add_points`;
  - `signature` = ECDSA P-256 / SHA-256, base64url, DER or r‖s, over `unformat-boundary-v1` + "
" + the exact
    bytes of `signed`;
  - the server verifies it against the person's `public_key_spki` (CONTRACT 9) and compares every stored point with
    the signed list: `signature_needed`, `signature_invalid`, `signature_mismatch`, or `signature_unavailable` (no
    enrolled phone key, or the server's key check is not installed yet).
- An invitation is single use: `start` with it uses it up, whether the recording is then accepted or not.

## Not on this page

Moving workers between supervisors (`move`) and the manager's setup calls (`setup_options`, `create_shifts`,
`save_site`, `unassigned`, `enroll`) are in `api.py`. Other ERPNext approvals use Frappe's own
`frappe.model.workflow.get_transitions` and `apply_workflow`; those take no request ID and no revision from us yet.
