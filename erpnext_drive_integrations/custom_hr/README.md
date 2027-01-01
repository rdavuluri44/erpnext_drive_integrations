# Custom HR (`custom-hr`)

Our additions to Frappe HR, in the one app `erpnext_drive_integrations`: field sites and their members, worker
assignments and their events, shift allocation, team attendance with photo and location, engineer verification, approval
by the site's approvers (the project manager), checkout, the field team web page, and the functions the mobile app
uses for HR. Frappe HR's own features (leave, expenses, payslips, requests) are used as they are; whatever they lack
is built here. Formerly the field-attendance part (`field/`, module "Cloud Field"; renamed 22 November 2026).

What each call takes and answers, for people building a client: [API.md](API.md).

## Purpose

Attendance for people who work under a supervisor and have no ERP login. Their supervisor or assigned engineer captures
a photo and location inside the site’s fence. The module also provides HR functions that Frappe HR does not offer.

## Contents

- `erpnext_drive_integrations/custom_hr/**` (code, DocTypes, the desk page `field-attendance`, the rename patch)
- `erpnext_drive_integrations/public/custom_hr/**` (the field team web page's script and style)
- `erpnext_drive_integrations/www/field_team.*` (the web page at `/field-team`)
- `erpnext_drive_integrations/www/admin-computer.html` and `admin_computer.py`, `public/custom_hr/admin-computer.*` (the
  admin's page on a computer at `/admin-computer`, P364)
- `tests/test_custom_hr.py`

Open the field team web page at `/field-team` or the Desk page at `field-attendance`.

## Requirements

Modules: `erp-addon-shell`.

ERPNext and Frappe HR (employees, projects, shift types, attendance).

## Reuse

Keep the paths above, leave the `custom_hr` feature on, and migrate to create the DocTypes. The module adds **no
desk app icon**: it declares no `add_to_apps_screen` entry and ships no workspace (tested); its desk page is reached
from the HR "Shift and Attendance" sidebar.

## Configuration

Site config `cloud_features` key `custom_hr` (the former key `field` is still honoured); no other keys. Roles are
created on install: Field Supervisor, Field Attendance Approver (the project manager) and Field Attendance Verifier
(the engineer). The admin is the **System Manager** (and the user Administrator); the role "Field Attendance
Manager" is retired and no longer created (owner, 1 December 2026: the organisation has no such designation), and a
site that still has it gets nothing from it. Permissions are enforced on the server in `custom_hr/permissions.py`, `custom_hr/access.py` and
`custom_hr/guards.py`.

### Field Site settings (each site, in the Desk's Field Site form)

The administrator sets these per site; none needs a release. Each is a tick box with the default given here, which
an existing site also gets at the migrate that adds it.

| Setting (field) | Default | What it does |
|---|---|---|
| Attendance needs approval (`approval_required`) | on | Off (for example head office): an online check-in inside the fence becomes HR attendance at once; offline check-ins, check-ins without a location and corrected ones still go to the approvers |
| Own check-in without a selfie (`self_photo_optional`) | off | On: place and time are enough for a person's own check-in (P122) |
| A worker marked present needs a photograph (`team_photo_required`) | **on** | Off: a supervisor or engineer marking a worker present needs no photograph; the place and time are still taken. `bootstrap` gives it per site (P134) |
| Live-person step required for faces (`face_live_step_required`) | off | On: face identification, captures and enrolment need the app's live step (P95) |
| Face check at own check-in (`own_checkin_face`) | Not required | Required: a person's own check-in selfie must match their own registered face on the server (P155) |
| Poor GPS site (`poor_gps_site`) | off | Owner, 2 December 2026. Off: a person's own check-in, check-out or correction without a location is refused (`location_needed`), a project manager's included. On (a tunnel, a deep basement): it is accepted, a check-in (or correction) then always with the selfie checked against the person's own registered face with the live check, whatever the two settings above say, and it always goes to an approver. `bootstrap` gives it as `check_in_sites[].no_location_allowed` |
| Engineer checks attendance before the project manager (`engineer_verification`) | off | On: Pending Verification before the approval. Smaller projects leave it off. An engineer's own marks, and another team's worker marked by a supervisor of the department (P159), skip it and go to the project manager |

**P134, the native app (30 November 2026):** `bootstrap`, `team`, `entry` and `my_records` answer GET (and POST,
for older apps; `my_attendance` stays GET only); saves stay POST. A site with only a day or only a night shift (or
none) no longer fails `bootstrap` (it asked for the empty shift and failed the whole sign-in); `shifts[]` lists only
the site's shifts and `shift_now` is null without one. An account with no site of its own, no manager role and no
active employee record gets **403** from `bootstrap` (code `no_access`). Details in `API.md`.

### Teams by department, HR's two levels and who approves what (P159; owner, 1 December 2026)

SOPs: [setting up a project](../../docs/sop/field-project-setup.md), [teams](../../docs/sop/field-teams.md),
[who does what](../../docs/sop/field-roles.md).

- **Roles.** The **HR Head** is the role **HR Manager** and works across every project. An **HR Exec** is the role
  **HR User**, named **"HR Exec"** on a project's Field Site member list, and works for that project only. The
  admin is the System Manager. A project manager (Approver) is never also a supervisor, engineer or HR Exec of the
  same site (`pm_also_marks` when the site is saved); an HR Exec may also be a supervisor there (the owner: they
  mark a few support employees), and their marks go to the project manager like anyone's.
- **Teams by department.** A worker belongs to one ERPNext **Department** (the employee record). Each supervisor
  and engineer row of a site names the department they mark for (`department`; one row per department for someone
  who marks for two). They mark their own team as before, and a worker of **another team of one of their
  departments** too: a normal face mark, **never a hand mark** and not counted in any hand-marking limit, flagged
  `other_team_mark` on the entry (the worker's own supervisor stays `responsible_supervisor`). Such an entry skips
  the engineer's check and always waits for the project manager, who sees it flagged as a hand mark is, until the
  worker's team is matched again. **Another department is refused** (`other_department`). A row without a
  department marks only its own team, as before (`not_your_team`).
- **Nobody moves workers.** A worker's first team and every change of team is a **request** (Field Team Request) by
  the project's HR Exec, the HR Head or the admin (`team_request`, and `move` / `enroll`, which now ask instead of
  moving), decided by whom the approval screen names (`team_request_decide`); never by the person who asked. Until
  then nothing changes: the worker stays in the old team, and a new worker with no approved team cannot be marked
  (`no_team`). Teams never cross departments (`other_department`, `no_department`). A move for one shift is gone
  (`shift_moves_off`); a supervisor's own move is refused (`not_allowed`). A new managed worker's first team named
  on the employee record (import or form) is asked for the same way, never assigned directly.
- **Faces.** The HR Exec of the worker's project, the HR Head or the admin registers a face; never a supervisor or
  engineer as such, never a project manager, nobody their own. The project manager of the worker's site alone
  confirms it. A new worker whose first team waits may be registered at that team's site meanwhile. **Nobody
  removes a face by hand** (`face_withdraw` answers `no_manual_removal`): it is removed by itself when the
  employee's status becomes **Left** (Inactive or Suspended keep it). `face_people` shows a face replaced by a
  confirmed re-registration (`face_event: replaced`, with `face_event_at`) and, for 30 days, the workers whose face
  was removed because they left (`removed[]`, code `employment_ended`).
- **Approving attendance is the project manager's alone**, in the code: approving or rejecting entries, the face
  queue's captures, and reviewing a rejection's exception. Not the admin, not HR; only the delegation matrix (P110)
  may later change it. The user Administrator holds none of the roles that decide approvals (`access.holds_role`).
- **After the review of P159 and the owner's further decisions (1 December 2026):**
  - a worker's own team no longer marks them once their department is not one the marker marks for; the employee
    record refuses such a department, and any department change while a team request waits; a team change may carry
    the worker's new department (`department`, written on the record when approved);
  - removing a department row a team still needs is refused when the site is saved; the read-only release check
    `bench --site <site> execute erpnext_drive_integrations.custom_hr.service.teams_outside_departments` lists teams
    outside their departments and workers with no department;
  - the employee form's first team becomes a request only for someone who may ask at that site (`not_allowed`
    otherwise); only the HR Exec of the project, the HR Head or the admin sets a field worker to Left, which ends the
    team (Field Assignment Event), closes waiting requests (state Closed) and tells the project manager and the HR
    Head; a rehire is a new onboarding; an employee with a registered face is deleted only once Left;
  - an **engineer may lead a team** like a supervisor; its marks go straight to the project manager;
  - **nobody adds themselves** to a site's member list (`self_added`); every change of a site's project manager is
    told to the HR Head (bell, Inbox, admin alert inbox);
  - a face registered again after a **face-model change** is used at once only when the server finds it is the same
    person as the confirmed old face (the latest approved face-matched attendance photos, read with the new model,
    against the match line); otherwise it waits for the project manager (kind `model_change`);
  - the **face files** go to supervisors, engineers, HR Execs, the HR Head and the admin only (`needs_face_part`),
    and a phone holds only the faces of its person's sites (`face_phone.phone_scope`; the HR Head and the admin
    every site's); a change of that set makes the next face download full, so faces outside it are dropped;
  - duplicate-face names and a worker's standing are told to the admin, the HR Head and the site's HR Exec (and the
    standing to the worker's project manager and own team), not to every HR User; an HR person's face is registered
    by the HR Head or the admin;
  - `team_request_decide` needs `version`; a repeated request ID answers only the same decision of the same request.

**The approval screen** (Single doctype **Field Approval Settings**, `/app/field-approval-settings`; the System
Manager changes it; version history on; defaults and ranges in one place, `approval_rules.py`, checked on save):

| Setting | Default | Range | What |
|---|---|---|---|
| `team_setup_approver` | Either | Project manager, HR Head, Either | who approves a worker's first team |
| `team_change_approver` | Either | Project manager, HR Head, Either | who approves a change of team |
| `away_check_in_approver` | HR Head | Project manager, HR Head, Either | who confirms a project manager's own check-in or check-out away from the site or without a location |
| `supervisor_review_approver` | Either | Project manager, HR Head, Either | who reviews a supervisor review (many hand marks) |
| `no_location_review_approver` | Either | Project manager, HR Head, Either | who reviews a no-location review (many own check-ins and check-outs without a location; owner, 2 December 2026) |

Fixed in the code, not on the screen: approving attendance and reviewing a rejection's exception, and confirming a
face registration (the project manager). Every item always has an approver (an empty field means the default; a
value written around the form gives way to it), and nobody approves their own request.

### Approve or reject; the engineer's check is a site setting (owner, 30 November and 1 December 2026)

- **A rejection is final.** The project manager approves or **rejects** (`review` / `review_many` with
  `Reject`). A rejected entry makes no HR attendance, cannot be captured, sent or corrected again (an own check-in too),
  and the person who recorded it is told that the day is not counted. **A rejection needs no reason** (owner,
  1 December 2026, replacing the rule of 30 November); remarks stay optional, at most 2,000 characters. **Every
  rejection opens an attendance exception** for HR and the admin (P156, below).
- **There is no sending back to correct (`Return`) anywhere** (owner, 1 December 2026). The Field Site setting
  `return_for_correction` is gone; `review` and `review_many` refuse `Return` with the code `return_off`, the one
  older apps already know. Entries already `Returned` (from before) stay readable and are still corrected and sent
  again: a supervisor's capture through `save_capture` and `submit`, an own check-in through `self_correct`.
- **The engineer's check (`Pending Verification`)** is the Field Site setting **"Engineer checks attendance before
  the project manager"** (`engineer_verification`), **off by default**. Off, a sent entry goes straight to the
  project manager; an engineer's own capture is still marked Verified, as before. **The engineer sends nothing
  back either** (owner, 1 December 2026): `verify` takes `Verify` (a remark optional) or `Flag` (a remark needed);
  either way the entry is Verified and goes on to the project manager, a flagged one marked
  (`verification_flagged`, `verification_remarks`). `Return` is refused with `return_off`. No path sets an entry
  to `Returned` any more.
- `entry` answers `can_reject` (the same as `can_review`) and `can_return`, which is always false now, so an older
  app offers no Return; the field team page shows Approve and Reject, and for the engineer Verify and Flag.

### Attendance exceptions (P156; owner, 1 December 2026)

A rejected attendance is a lapse somewhere: the supervisor, the process or a technical fault. It is reviewed so it
does not repeat (SOP: [attendance exception review](../../docs/sop/attendance-exception-review.md)).

- **Four kinds** (`kind`): **Approved day cancelled** (P24, below), **Rejection** (below), **Supervisor review**: a supervisor who marked many workers by
  hand in a rolling seven days, and since 2 December 2026 **No-location review**: a person whose own check-ins
  without a location reached `no_location_review_count` in a rolling seven days
  (`attendance_exception.no_location_check`, called after every own check-in or correction without a location; at
  most one per person in seven days; reviewed by whom `no_location_review_approver` names, never the person; the
  exception keeps the count as `no_location_check_ins` and the window). When the screen's choice leaves nobody but
  the person it is about (the site's only project manager under review, the item set to "Project manager"), the HR
  Head reviews it (`attendance_exception.screen_reviewers`), for a supervisor review too.
- **Inbox items made before 4.5** (a day waiting for HR as `approval`) are relabelled `hr_confirm` at the migrate for
  the people who confirm it (`custom_hr.patches.hr_confirm_waiting`), so they are not closed and lost. `attendance_exception.open_supervisor_review(supervisor, site, hand_marks,
  team_marks, percent, window_from, window_to)` opens one, with no entry: the supervisor, the site, the window and
  the counts; at most one per supervisor in seven days (it returns the one already open in that time); values that
  cannot be right are refused (`supervisor_review_invalid`). P155's rolling hand-mark review calls it once both
  branches are merged. It is told, reviewed and closed the same way; the supervisor under review never reviews it.
- **A rejected day is not counted.** When HR's investigation finds the worker did work, HR records the attendance
  in its own **Attendance** screen with the reason, and links it on the exception (`attendance_record`, with a
  `correction_reason` of at most 500 characters), in the Desk form or through `attendance_exception_review`. The
  link must be for the rejected entry's employee and date and submitted (`attendance_not_submitted`). Nothing creates attendance
  automatically. P243 (R18): while the owner-only setting `exception_record_day_on_phone` is yes (no by default), HR
  may do the same from the key phone (`attendance_exception_record_day`, a signed decision): a new Attendance
  (Present or Half Day) inserted and submitted as the signed-in person under Frappe HR's own rules, or one already
  recorded (submitted only), linked with the reason; written in the Activity Log; the project manager still reviews
  and closes. Not for a rejected face capture's exception (its worker is only the server's suggestion). Recording attendance by hand for a field worker is otherwise blocked (`guards.validate_attendance`);
  it is allowed to a reviewer for the employee and date of an open rejection exception
  (`attendance_exception.allows_hr_attendance`). P325 (owner, 22 December 2026): the guard accepts any matching
  exception of that worker and day; `record_day` asks about its own exception only. Both refuse a person who captured
  or verified any of that worker's entries of that day, at any site (`own_record`, `hr_attendance_refusal`), also an
  earlier version: when an entry is captured or sent again its verifier is cleared, and the entry's own save keeps them
  as a `Field Attendance Earlier Verifier` (`service.keep_verifier`, `verified_before`; they do not approve the entry
  either); and a person who took a face capture of the worker that day that the project manager rejected
  (`claimed_employee` or `suggested_employee`; owner, 22 December 2026). The guard asks this of who creates the
  Attendance, submits a draft, or changes a draft's employee, date or status; On Leave or a Half Day with a leave type
  is exempt only under an approved leave application for that day (`guards.leave_day`; On Leave: of the whole day). The
  guide's release checks list the drafts the guard lets nobody submit. The other half of a submitted Half Day
  (`half_day_status`) follows the own-mark and payroll rules too, through HRMS's attendance tool
  (`guards.mark_employee_attendance`, in place of HRMS's) and an approved Attendance Request
  (`guards.before_change_attendance`); so does cancelling a submitted day by hand (`guards.before_cancel_attendance`).
- **HR cancels a wrong approved day** (P24; owner, 22 December 2026): `attendance_exception.cancel_day`, called by
  `attendance_day_cancel`, a signed decision on the key phone, until payroll. The site's HR Exec or the HR Head; never a
  project manager, the worker or who marked or checked the worker that day. In one transaction it cancels the HR Attendance
  (`flags.field_service` lets only this act past `guards.before_cancel_attendance`), records a Half Day when the worker
  worked half a day, sets the entry to `Cancelled` and opens a closed exception with the cause and the reason. `Cancelled`
  is never counted and still blocks the shift: `service.capture`, `submit_entry`, `self_checkout`, the automatic
  check-out and `presence.checked_in` treat it so. Any new code that reads an entry's state must know it.
  HR finds the day with `attendance_days_approved` (one date, their own sites, paged) and its worker opens it from the notice
  with `attendance_day_cancelled` (owner, 23 December 2026): both answer `DAY_FIELDS` and the site's name only (the
  shift too: two days of one worker on one date), never the photo or the place. `tell_half_day` puts `half_day` on the rows of
  `my_attendance`, `team` and `entry` once the caller may read them: whether a cancelled day is now a Half Day, is not
  counted, or (`None`) has another HR Attendance that decides it. The list leaves out what the cancel would refuse as changed (its Attendance is no longer as the approval left it) and
  HR's own day. The worker's notice also writes an `inform` record with the reason `exception_rules.DAY_CANCELLED_REASON`, as
  P325's does: the app opens the notice by that word, and `team_tasks/inbox.py` lets only that notice through to a worker, who has
  no read right on the entry (`own_cancelled`); it never carries a Desk link (`notifications/rules.py`, `APP_ONLY`). `entry_access` is unchanged: HR opens an approved entry itself only after the cancel, through its exception.

- **Opened by the server, never by hand.** When the project manager rejects an entry (`review` or `review_many`),
  `service.review_entry` opens one **Field Attendance Exception** for it in the same transaction
  (`attendance_exception.open_for`). One per entry: a repeated Reject answers the one already there, and the entry
  link is unique in the database too. The answer to the Reject carries its name as `exception`.
- **What it holds:** the entry, site, project, employee (and name), attendance date, who marked it (`captured_by`),
  who rejected it and when, the rejection remark (may be empty); then the review: `cause` (Supervisor, Process,
  Technical, Other), `action_taken`, `reviewed_by`, `reviewed_at`, `state` (Open, Under review, Closed) and a
  `revision`. Track changes is on.
- **Who reviews (P159):** a **rejection's** exception is reviewed by the **project manager of the site**, the one
  who rejected included (attendance is theirs alone); a **supervisor review** by whom the approval screen names
  (`supervisor_review_approver`, default either the project manager or the HR Head). Never the person who marked it,
  the worker, or the supervisor under review. The admin and the HR Head see every exception, a project manager and
  an HR Exec their sites' ones (`attendance_exception.has_permission`, `query`); the doctype's permissions add read
  and write for Field Attendance Approver and read for HR User, which the hook narrows. In the Desk form a reviewer
  changes only the review (`desk_review`): what the rejection wrote is fixed. HR (the site's HR Exec or the HR
  Head), never a project manager, records the corrected day's attendance by hand while the exception is open; the
  project manager links it in the review.
- **Closing** needs a cause, and the action taken unless the cause is `Supervisor` (P316: no follow-up); a closed
  exception is final. The first review of an open one puts it Under review.
- **Answered at the rejection** (P316; owner, 20 December 2026): `review` / `review_many` may send a `cause` with
  `Reject`. The exception then opens closed (`Supervisor`) or Under review until the action taken is written
  (`Process`, `Technical`, `Other`).
- **HR told of a day closed as the supervisor's mistake** (P325; owner and MD, 21 December 2026): when a `Supervisor`
  cause closes the exception at the Reject, `tell_hr` tells the people who may record that worked day (the HR
  Heads and the site's HR Execs, checked on this exception and only those `allows_hr_attendance` lets record that day,
  never the one who rejected): bell plus an `inform` record (reason
  `supervisor_mistake`, state `Closed`, the text `exception_rules.HR_CLOSED_TEXT`, which names nobody). Not after
  that day's payroll; once (one exception per entry); a failure is rolled back to its savepoint and logged, never
  failing the rejection. `tell_hr` also tells the HR Heads who may record the day when a rejection's exception opens
  and no HR Exec of the site may (owner, 22 December 2026): the same two channels, the text `HR_HEADS_TEXT`, no reason.
- **What was done, tapped** (P316): for `Technical` and `Process` the review may send one of `action_choices` as
  `action_choice`; it is kept apart from the typed note with who tapped it and when (`action_choice_by`, `_at`).
- **Who is told:** the reviewers (not the project manager who rejected, not the person who marked it) in their bell
  (Notification Log, linked to the exception), as a decision waiting in their Inbox (the notification service,
  reason `verify`, about `attendance`, when the `notifications` feature is on), and in the admin's alert inbox
  (source `custom_hr`, severity warning, linked to `/app/field-attendance-exception/<name>`, resolved when it is
  closed). The texts name no worker, supervisor or project manager.
- **Reminder:** a daily job (`attendance_exception.remind`) reminds the reviewers, and updates the admin's alert, of
  an exception still open the set number of days after the rejection, and again every so many days.
- **The rejected entry:** a reviewer may open an entry that has an exception (`entry`, `entry_photo`, and in the Desk:
  HR Manager reads Field Attendance Entry, narrowed by the permission hook to such entries). **A rejected face
  capture's photo** (P243, R17): `attendance_exception_photo` streams it on the key phone to whoever may review
  the exception, while it is not closed, as `face_queue_photo` does (no-store, nosniff, `queue_photo_per_hour`,
  every view in the Access Log through Frappe's deferred insert).
- **Desk:** the list **Field Attendance Exception** (`/app/field-attendance-exception`), filtered by site, cause
  and state. **Phone app:** `attendance_exceptions`, `attendance_exception_detail`, `attendance_exception_review`,
  `attendance_exception_photo` and `attendance_exception_record_day` (see [API.md](API.md)); each person on an exception comes with a name and the role
  word at the site (`<field>_name`, `<field>_role_word`; NP-11, NM-1), never only a user ID.

**Settings** (Single doctype **Field Attendance Exception Settings**, `/app/field-attendance-exception-settings`;
System Manager changes them, HR Manager reads them; defaults and ranges in one place, `exception_rules.py`, checked
on save; version history on):

| Setting | Default | Range | What |
|---|---|---|---|
| `reminder_days` | 3 | 1 to 14 | days an exception may stay open before the reviewers are reminded, and again every so many days |
| `no_location_review_count` | 3 | 1 to 7 | a person's days with an own check-in or check-out without a location (a day once) in a rolling 7 days that open a no-location review (owner, 2 December 2026): one or two days a week without a fix pass quietly, a third is a pattern |

An empty field means the default; a stored value somehow out of range (written around the form) falls back to the
default. Who reviews is no setting since P159 (see above; the former review-roles setting is gone).

### Engineer verification (where the site's `engineer_verification` is on)

1. Grant the engineer **Field Attendance Verifier**. On the Field Site, add them as an enabled **Verifier** member.
2. On each applicable **Supervisor** member row, set **Attendance Engineer** to that engineer.
3. Keep **Attendance needs approval** enabled and configure a separate project manager as an **Approver** member
   with **Field Attendance Approver**. Workers use Field Worker Assignments and can remain ERP employees without logins.

A supervisor's submission waits in **Pending Verification** until their assigned engineer verifies it, or flags it
with a remark for the project manager (no send-back since 1 December 2026). The engineer can also capture attendance for workers whose effective supervisor for that site,
date and shift is assigned to them. On submit, this capture is marked **Verified** automatically and enters the
project manager's approval queue. Both paths record the verifier, timestamp and method. The project manager's
approval creates the official HR Attendance. The recorder and verifier cannot issue final approval for that entry.

The field team page shows **Verification** for assigned engineers. API consumers use `bootstrap.sites[].verifier`,
the worker-level `team` action flags, `verifications(site)`, and the POST-only `verify(name, decision, remarks)`
with **Verify** or **Flag**. `entry` returns `can_verify`, verification audit fields and the flag. `approvals` includes
verified entries and direct submissions. Sites or teams without an engineer assignment keep their existing flow,
as do self check-ins. An in-progress capture that already requires verification continues to require it if the
engineer assignment changes.

### Self check-in, offline captures and approval (owner decisions of 22 November 2026)

- **Who checks in themselves:** employees with a login who are listed on a Field Site with the member role
  **Staff** (Supervisors and Approvers of a site may also check in there). People recorded by a supervisor (a Field
  Worker Assignment) cannot check in themselves.
- **Self check-in** (`api.self_check_in`): a **selfie** is required; the location must lie inside the site's fence
  and be accurate enough (`radius_m`, `maximum_accuracy_m`); the time is the server's. The entry is a Field
  Attendance Entry with **entry type "Self"**, submitted straight to the site's approvers. One check-in per person
  and shift; a retry with the same request ID returns the same entry.
- **Self check-out** (`api.self_check_out`): inside the fence, no selfie, before the automatic 12-hour check-out.
- **Changed on 2 December 2026 (owner, the developer's 1.10 to 1.12 on #225):** a check-in, check-out or correction
  **without a location** only at a site marked **Poor GPS site** (`poor_gps_site`), else `location_needed`; there
  a check-in or correction without a location always needs the selfie, checked against the person's own registered
  face with the live check; a check-out without a location needs none; check-ins and check-outs without a location,
  counted together over 7 days, open a no-location review (see "Attendance exceptions"). SOP:
  [own check-in](../../docs/sop/own-check-in.md).
- **Changed on 29 November 2026 (P122):** the selfie is a site setting, **"Own check-in without a selfie"** (off by
  default); the **server chooses the shift** from the time (from two hours before a shift starts, that shift;
  `bootstrap` gives `shift_now`); a check-in **without any location** is accepted with the mark `location_missing`
  and always goes to an approver; a location the phone marks as **made up** is refused and the approvers and
  admin (System Manager) get a note; a **returned** own check-in is corrected on the same entry with
  `api.self_correct` (since 1 December 2026 only one returned before: nobody returns an entry any more); every refusal of the own check-in carries a **`code`**. Details in `API.md`.
- **Changed on 30 November 2026 (P136):** a **team mark** (`api.save_capture`, `api.face_capture`) whose phone
  marks the location as made up (`mock_location`) is refused the same way, with the code `mock_location`, and the
  site's approvers and the admin (System Manager) get the note "Team attendance refused: the phone of ... reported a
  made-up location while marking ...". Before, only the own check-in, correction and check-out read the flag.
- **Offline** (self and team captures): the phone sends `offline`, its own clock reading `device_captured_at` and
  `clock_offset_s` (server minus phone, measured at its last connection, for example from `bootstrap`'s
  `server_now`). The server uses the corrected time, accepts it only within the last day and not in the future, and
  marks the entry **"Captured offline"** for the approver. A later development build will add an exact native clock.
  An online own check-in that carries `device_captured_at` (a resend or a first send) keeps it, with `clock_offset_s`
  (not signed), held inside its cue's window: never before the cue was given, `check_in_cue_seconds` before arrival at
  the earliest (OUT-2, 10 December 2026, `service._cue_window`, `domain.kept_online_time`).
- **Approval:** every entry, team or self, is approved by the site's approvers (the project manager); nobody approves
  their own attendance or their own submission. `api.review_many` approves or returns up to 200 entries, each under
  all the rules, and reports per entry what happened. Approval creates the HR Attendance, as before.
- **Sites without approval** (for example head office): each Field Site has the box **"Attendance needs
  approval"**, ticked by default and for every existing site. Where an administrator unticks it, an online entry
  (self or team) becomes HR attendance as soon as it is submitted. Offline entries still go to the site's
  approvers, and so does a clash with HR attendance created elsewhere; so such a site also keeps an approver.
- **Project manager's own check-in** (owner, 25 November 2026): when an **Approver** member of a site checks in
  themselves at that site, online and with no clash, the entry becomes HR attendance at once (remark "Own check-in
  of the site approver"). Offline check-ins and clashes still go to another approver or the admin. **No fence for
  them** (owner, 1 December 2026: they go out on official work): a check-in outside the fence, or without a location,
  is accepted and marked (`outside_fence`, `location_missing`, `hr_confirmation_required`), is never approved
  automatically and does not go to the site's approvers: HR and the admin are told (bell and Inbox, no names) and
  confirm or reject it (`api.hr_confirmations`, `api.hr_confirm`; `hr_confirmed_by`, `hr_confirmed_at`; a rejection
  opens an attendance exception, P156). Inside the fence, as before. The location must still be accurate and real,
  and the check-out keeps the fence. Everyone else's own check-in keeps the fence.
- **Who moves workers** (owner, 1 December 2026: "HR and Admin only"; a project manager approves and never does
  transactional work): `api.move` (`service.transfer`) for HR (HR Manager, HR User) and the admin (System Manager,
  Administrator), who move any worker of the site to another of its supervisors and whose move is reserved; the
  worker's own supervisor keeps moving their own team's workers (ongoing, or for one shift as a temporary assignee),
  never a reserved one. A project manager or an engineer is refused (`not_allowed`). `team` answers `can_transfer`
  accordingly, and HR and the admin may read a site's team for it. There is no move between sites (`enroll`, by the
  admin, assigns a worker without an assignment).
- **One person, one place at a site** (owner, 1 December 2026): the Field Site refuses a site whose enabled members
  make one person both its project manager (Approver) and a supervisor or engineer ("A project manager approves and
  does not mark attendance: the same person cannot be the project manager and a supervisor or engineer of a site.",
  `pm_also_marks`). Sites saved before keep their members until they are next saved;
  `bench --site <site> execute erpnext_drive_integrations.custom_hr.service.sites_with_project_managers_who_mark`
  lists them (read only).
- **One attendance path, the administrator's choice:** HR Settings has **"Block Frappe HR check-ins (use the
  company app)"** (ticked on first install) and **"Roles that may still create check-ins"** (first "System
  Manager"; one role per line, for example for an attendance machine). While ticked:
  - the server refuses any new or changed Employee Checkin from users without a listed role, whatever screen or
    route it comes from (background jobs running as Administrator pass);
  - on install and every migrate, Frappe HR's check-in button ("Allow Employee Checkin from Mobile App") and
    automatic attendance on the Shift Types our sites use are switched off.
  Unticked, this module leaves Frappe HR's check-in settings alone; the administrator manages them.
- **For the mobile app:** `bootstrap` (now also `check_in_sites` with each site's fence and shifts, and
  `server_now`), `self_check_in`, `self_check_out`, `my_attendance`, `save_capture`, `submit`, `approvals`,
  `entry`, `entry_photo`, `review`, `review_many`. Writes are POST only. `entry_photo` returns an entry's photo to
  anyone `entry` allows: the private file URL itself applies ERPNext's Employee user permissions, which would stop a
  project manager from seeing another employee's photo.
- **Version handshake with the mobile apps (P104):** `bootstrap` also returns `contract` and
  `minimum_app_version`, next to `version`.
  - `contract` is a 12-character fingerprint of what the apps depend on: every whitelisted function in
    `custom_hr/api.py`, `custom_hr/face_api.py` and `drive_store/api.py`, since P158 also in `team_tasks/api.py`,
    `team_tasks/inbox.py`, `notifications/api.py` and `mobile_push/api.py`, the functions that shape a phone alert
    (`mobile_push/rules.py`: `message`, `priority`), and the fields of Field Attendance Entry, Field Face Capture and
    Drive Photo. Since P390 it covers every module of ours the app calls (`contract.MODULES`), what the admin's calls and
    the settings part of the start answer give and the lists of checks that run before the app's requests
    (`contract.SHAPES`), and the records whose fields the app reads, with the site and its members (`contract.RECORDS`).
    It is recorded in `contract.py`; a test fails when the code changes and the record does not. An
    app keeps the value it was built against and can tell from a different one that the server has moved on.
    **An installed app that does not know the value** works on and shows one line on This phone ("The company system is
    newer than this app. If something looks wrong, ask for the new version of the app."). Three parts stop until the new
    app is installed and opened: site entry and exit times (and the missed check-in with them), the corner way of a walk,
    and a walk that goes on by itself after a lost answer.
  - `minimum_app_version` is the oldest app version the site accepts, from the site setting
    `mobile_minimum_app_version` (`number.number.number`). An app below it shows "update needed". Without the
    setting, or with a mistyped one, it is `0.0.0` and no app is turned away. The app applies it; the server does
    not refuse calls by version.
  - `mobile_age_codes_from_version` (site config, `number.number.number`, default none; P421): the first app version that knows
    the codes `under_18` and `birth_date_missing`. Only from it on does `team_request` answer them (`age_rules.app_knows`).
  - Whoever changes a mobile-facing function renews the fingerprint in the same change and says in the pull
    request whether older apps still work. If they do not, the release raises `mobile_minimum_app_version`.
- **What the server tells the app about itself (P158, `handshake.py`):** `bootstrap` answers
  - `version`, the deployed release: `0.2.0+<commit>`, from the site config `release_commit` or from
    `release.json`, which `tools/render_runtime.py` writes into the build folder from the tested commit
    (`asset_version`); plain `0.2.0` when neither names a commit;
  - `server_now_utc` (ISO 8601 with its offset) and `time_zone` (System Settings), also in every phone answer's
    `phone_state`;
  - `data_epoch`, the restore marker, also in `phone_state`: 0 until the first restore, then raised after every
    restore and test refresh, to at least the restore's time in seconds, so it never repeats a value a phone saw.
    `tools/restore_test_data.py` raises it after loading the data; after any other restore of the database run
    `bench --site <site> execute erpnext_drive_integrations.custom_hr.handshake.raise_data_epoch` (bench commits
    it). A phone that sees a new value asks `request_status` again for every save it still holds.
  - The app sends its version in the header `X-App-Version`; it is kept on the request log row (`App Request`
    `app_version`) and on the Field Attendance Entry it saves (`app_version`, read-only, the last save from the
    app).
  - None of these is a setting: they come from the deployment and the clock.
- **Who uses the app, and what `sites[]` says (P158):** HR (HR Manager, HR User), the Field Attendance Manager and the
  System Manager may use the app without an Employee record of their own (no own check-in sites then). In
  `sites[]`, `supervisor`, `approver` and `verifier` say what the person really is at the site, also for a manager;
  a site a manager sees only as manager is `managed: true`. The flags are hints for the app's screens: every call
  checks the person's rights on the server again, and a manager may act at every site as before. An engineer counts
  as the engineer at a site only when at least one enabled supervisor there is assigned to them
  (`access.engineer_at`); the same rule decides whether an engineer's phone gets the face part
  (`face_phone.needs_face_part`).
- **Indexes (P158):** Field Attendance Entry has three composite indexes, made at migrate by its controller's
  `on_doctype_update`: (`employee`, `attendance_date`, `shift`), (`captured_by`, `modified`), (`site`, `state`), for the
  lookups the app's screens make on every visit.
- **Request IDs and revisions (P103):** every save answers with the request ID the app sent. `submit`,
  `self_check_out`, `verify`, `review` and `review_many` are carried out once per ID (`request_log.py`, the read-only
  record `App Request`, kept `request_keep_days`, default 90); `request_status` tells a person what happened to their own ID. `verify`,
  `review` and `review_many` take the revision the person saw and refuse a decision on an entry that changed
  since. All of it is optional for the caller: the web page and older apps work as before. Since P158 every refusal
  of `review`, `verify` and `review_many` carries a code (`changed`, `not_ready`, `own_record`, …; per entry of
  `review_many` as `rule`). Details: `API.md`. A site gets the new record with `bench migrate`.
- **Late saves (owner, 6 December 2026, "go with recommendation 1 to 5", item 3):** the phone may keep a write it
  could not send (no signal) and send it later with `made_at` (its own clock) and `clock_offset_s`. `late_save.py`
  corrects the time and refuses one older than `late_save_max_days` (default 5, 1 to 30; `too_old_to_save`) or in
  the future (`time_future`); the corrected time is kept on the `App Request` row as `made_on_phone_at`, beside its
  arrival. Taken by `self_correct`, the team tasks' `add` and `act`, and leave from the phone (`leave_apply`,
  `leave_cancel`; P145); never by a decision (online only). Details: `API.md`, "A late save".
- **Every save happens once (P157; owner, 1 December 2026, "like how Razorpay works"):** every write the phone app
  makes goes through the same log: attendance (`save_capture` and `face_capture` by their `capture_id`,
  `self_check_in`, `self_correct`, `self_check_out`, `submit`, `verify`, `review`, `review_many`, `hr_confirm`,
  `attendance_exception_review`), faces (`face_enrol`, `face_registration_decide`, `face_queue_resolve`,
  `face_queue_reject`, `face_sync`, `face_reregistration_request`, `face_phone_register`, `face_phone_revoke`,
  `face_phone_lift`, `face_unblock`), Tasks (`add`, `act`), the Inbox's `read`, `register_device`,
  `unregister_device` and `upload_photo` (by its `client_id`). The ID is the argument or, without it, the
  `X-Request-ID` header. A SHA-256 of what was sent is kept beside the first answer (never the content itself); a
  repeat answers the first answer with `repeated: true`, and the same ID with other content is refused with
  `request_id_mismatch`. IDs are kept `request_keep_days` (default 90, at least 90). `request_status` answers
  `received`, `state` (`done`, `in_progress` or `not_received`) and `keep_days` for every ID; a row without its answer
  older than 10 minutes was abandoned and answers `not_received` (the resend removes it; RS-1, 10 December 2026). Team moves and face
  removal are not included: they are being rebuilt (P159). After the independent review (owner, 1 December 2026:
  there is no older phone app): a write from the phone app (`X-App-Version`) without its ID is refused
  `request_id_needed`, while the web pages work as before; a header and an argument that differ are refused
  (`request_id_mismatch`); `face_identify` is kept once per `attempt_id` and a pick needs one (`attempt_id_needed`);
  a repeat reads the phone's state, limits, clock and restore marker again; rate limits count new calls only; a
  payload that is no object is refused `payload_invalid`; a row whose answer never came is abandoned after 10
  minutes; no call that keeps its ID commits inside the request (the refused phone's record is written by a
  background job, `face_phone.record_refused`, which writes only when the record is unchanged since the call read it
  and never over a revoked one). Field Face Phone has a unique index on (`user`, `device_id`), added at migrate when
  no duplicates exist (the patch `face_phone_duplicates` reports them first). A pick is kept under
  `<attempt_id>:pick`; `save_capture` does not read `X-Request-ID`.

**Upgrading a site from the former name:** `bench migrate` runs `custom_hr/patches/rename_module.py` before the
DocTypes are synced; it renames "Cloud Field" to "Custom HR". When Frappe has already registered
the new module for this app, the patch merges the old module's links into that record. Records and
tables are not touched. The scheduled checkout job moves to its new name during the same migrate.

### Work from home with the leave application (P174, part of P172; owner, 2 December 2026)

`work_from_home.py` (on a site) and `wfh_rules.py` (the rules, without Frappe). The calls, fields and refusal codes are
in [`API.md`](API.md), "Work from home" and `self_check_in`.

- **Asked and decided on Frappe HR's own Leave Application**, which gets a "Work from home" part at migrate (custom
  fields: the tick, the first and last day within the leave, "Approve the leave only" for the approver, and the
  server's state, decided by and at). Frappe HR's Attendance Request "Work From Home" is not used for it: Frappe HR
  skips every day of approved leave there.
- **The approver on record decides:** the Employee's Leave Approver, else their department's leave approvers, never
  the person (any account of theirs). The state is written only by the server: Requested on a draft, Approved only
  when that approver submits the leave as Approved without "leave only", Refused otherwise, Cancelled with the leave.
  HR approving the leave with work from home still asked is refused (`wfh_approver_only`).
- **Never for supervisors** (`wfh_not_for_supervisors`): on the leave application, on Frappe HR's Attendance Request
  "Work From Home", and at check-in.
- **On an approved day** the own check-in is taken away from the site: located, recorded, not fenced, the selfie
  checked against the registered face, marked `work_from_home` on the entry; its check-out is not fenced either. Its
  approval links Frappe HR's "On Leave" attendance of that day (Frappe HR allows one attendance a date); the day stays
  leave, an open point for the owner and HR.
- **A supervisor** here also means an engineer who leads a team of their own; an approver on record that the person
  set themselves (Frappe's version log of their Employee record or department) does not count.
  `bootstrap` says `check_in_sites[].work_from_home_today`.
- **A supervisor's work on a day of approved leave** is flagged on each entry they record (`leave_day_flagged`) and
  the project managers of the site are told once that day; a leave approved after the entries exist flags them at its
  submit, and a cancelled leave takes its flags back.
- **A returned work-from-home entry** is corrected by the same rule as its check-in (`self_correct`), while the day is
  still approved (defensive: nobody returns entries since 1 December 2026). A work-from-home entry whose day is no
  longer approved cannot be approved (`wfh_not_approved`; rejected, the day is put right in its attendance
  exception).
- **Every own-face check** (a site that requires it, a check-in or correction without a location, a work-from-home
  check-in) refuses a photograph without a live reading (`not_live`), never passes it.
- Document events in `hooks.py` (Leave Application `validate`, `before_submit`, `on_submit`, `on_cancel`; Attendance Request
  `validate`; Field Attendance Entry `before_insert`, `after_insert`); the custom fields are made by `setup.install`.
  Register entry: `docs/upstream-customizations.md`, HRMS-7.
- No settings: the decision names none and each rule is the owner's.

### Leave from the phone, and paging (P145, P237; S-A on #225, 13 December 2026)

- **The person's own leave** (`leave.py`; calls `leave_apply`, `leave_cancel`, `my_leave`): Frappe HR's own Leave
  Application, as the signed-in person, so their permissions and Frappe HR's rules decide on every save. The employee
  is always the caller's own active Employee record; another person's request is refused (`not_yours`), and a leave approver sent must be one on record
  (`leave_approver_invalid`). A request is
  kept once per `request_id` (P157) and may be a late save (`made_at`). Withdrawing sets an Open draft's status to
  `Cancelled`; an approved or submitted leave is cancelled by the leave approver or HR (`leave_decided`). The admin's
  `leave_apply` ("no") switches new requests off (`leave_apply_off`).
- **Paging:** `my_attendance` takes `month` (`YYYY-MM`: that month's check-ins); `team` takes `offset` and answers
  `next_offset` (500 workers a page, ordered by name, then Employee ID). Both are additive: older callers get the
  same answer as before.
- What Frappe HR's roles must allow on the site (the Employee role creates, reads and writes its own Leave
  Application through the Employee user permission) is checked on the test site; details in `API.md`, "The person's
  own leave".

### Face attendance for field teams (P95, in progress)

The supervisor photographs each worker without choosing them first; the server recognises the face among the
workers deployed on the site's project (owner and MD, 29 November 2026; until then the workers that supervisor may
record on that site and shift), and shows the supervisor only workers they may record. Decided by the owner on 26
November 2026 (P95).

- **Always on, no switch** (owner, 1 December 2026, after the legal opinion): face attendance runs on every site of
  every deployment. The server-wide switch (site config `custom_hr_face` -> `enabled`, owner, 27 November 2026) is
  removed and no longer read, and the refusal `face_off` is no longer sent. A company-wide failure is handled by a
  code fix and a new release. The only face setting an admin switches is each site's **Face check at own check-in**
  (`own_checkin_face`, default Not required). Without a face engine (`custom_hr_face` -> `engine`), face checks
  answer `engine_off` and captures wait for the project manager. The trial page `/face-trial` exists only on the test
  deployment.
- **Enrolment** (`api.face_enrol(employee, photos, consent)`, POST): HR, a manager (`access.is_manager`), or the
  worker's own team (owner, 27 November 2026: the responsible supervisor on the worker's
  Field Worker Assignment, or the engineer assigned to that supervisor on the site's member list) enrols the worker
  from several angles (at least 3) after checking their identity document. Another team's supervisor or engineer is
  refused. The project manager registers no face (the MD and the owner, 1 December 2026), and nobody registers
  their own face, HR and the admin included (the MD, 1 December 2026: HR registers staff faces at the office;
  `not_allowed`, "You cannot register your own face. HR registers it."). Removing a face
  (`api.face_withdraw`) is for HR and the admin only (below). The consent (`accepted`, `agreement_version`,
  `language` the worker read: English by default, or the translation they chose; `identity_checked`) is stored as a
  **Biometric Consent** record, with who recorded it. Only encrypted templates are kept, in **Field Face Enrolment** (site encryption key; the templates field
  is readable by no role and keeps no version history). The photographs are not stored. **A first registration
  waits for the project manager's approval too** (owner, 1 December 2026; until then it was used at once):
  `pending_kind` `first`, only the project manager of the worker's site decides, never the person who registered
  it, and until then nothing of it is matched and the worker counts as not registered. **A second registration**
  (the worker already has a face enrolled with the current model, or HR uses the look-alike override) is kept apart
  (`pending_templates`, encrypted the same way) and is **not used for matching** until the project manager of the
  worker's site, other than the person who registered it, confirms it (`api.face_registrations_pending`, which names who registered and who asked
  with `registered_by_name`, `requested_by_name` and their role words;
  `api.face_registration_decide`; owner, 30 November 2026; since 1 December 2026 the project manager only, for every
  kind: an HR manager no longer confirms second registrations or look-alikes). A worker without a site has no
  project manager, so nobody confirms until they are assigned to one (`worker_has_no_site`). A confirmed
  registration replaces the earlier face by itself: a re-registration needs no removal. Meanwhile the
  earlier templates (if any) stay in use, and team attendance of that worker is marked
  `face_registration_unconfirmed` and always goes to the project manager. Enrolling again after a model change is
  not a second registration.
- **Agreement** (`api.face_agreement`, GET): the current version and the text per language for the registration
  screen, from site config `custom_hr_face` -> `agreement` (`{"version": "...", "texts": {"English": "..."}}`; the
  text names the company, so it lives in the deployment profile). Without it the version is the draft's
  (`face.AGREEMENT_VERSION`) and no text is given.
- **How the worker was chosen:** `save_capture` takes optional `chosen_by` (`matched`, `picked`, `by_hand`) and
  `score`, kept read-only on the entry and shown in `entry` and `approvals`; the face capture queue fills them
  itself. `bootstrap`'s `sites[]` carry `face_on` and `shift_now`. A photograph that looks
  like a photo of a photo or a screen is refused, and so is a face already enrolled as another employee (one
  person, one employee; owner and MD, 29 November 2026; `same_face` line 0.55). Only HR and the Field Attendance
  Manager are told which employee; anyone else gets a message without a name, so nobody can test photographs
  against the company.
- **Identification** (`api.face_identify(site, photo)`, POST; `shift` is accepted and not needed): for a supervisor
  or assigned engineer of the site. The photograph is compared with every active employee deployed on any site of
  the site's project (owner and MD, 29 November 2026: no shift muster), but the answer names only workers the
  caller may record (assigned to this site in their own team or the team they verify); a face that looks like
  someone else's worker comes back `uncertain` with a note to send a team capture. Returns `decision` (`match`,
  `uncertain` or `none`), the `employee` for a match, up to three `candidates` with scores, a `note` when the
  live-face check or another team stopped the decision, `deployed`, and how many of those workers are not enrolled
  or need re-enrolment (templates of another model); on a trial site (`test_crowd` or `hr_may_capture`) also `live`,
  the chance of a live face, which is not shown elsewhere so nobody can tune a photograph of a screen against it. A
  match needs the threshold and a clear margin over the next worker, so look-alikes are never decided alone; a face
  not surely live is never matched alone.
- **Trial helpers** (`api.face_sites()`, `api.face_people(site)`, GET): the sites a person may use for faces (HR
  and the admin: all), and the workers deployed on a site's project with where each face stands
  (`enrolled`, `enrol again`, `not enrolled`). HR and the manager see everyone; others only the workers they may
  enrol (their own team, or the site's workers for its approvers). The page **`/face-trial`**
  uses them to enrol a face and to show whom the server recognises (it records no attendance), until the mobile
  app has these screens; remove it then.
- **Deleting a face and leavers** (`api.face_withdraw(employee, reason, remarks)`, POST; and automatically when an
  employee is no longer Active or is deleted): since P135 (owner, 30 November 2026) face attendance is part of the
  employment contract, so there is **no withdrawal by the worker**: a face is deleted only for `employment_ended` or
  `wrong_face`. The templates are deleted permanently (not kept in Deleted Documents); the registration record stays
  as evidence, marked Ended with the reason code, who and when; HR and the project manager are told. A wrong face is
  kept encrypted as a **Blocked Face** and refused under every name; registering the worker again after either
  reason needs HR's identity check and the project manager's approval. **Only HR (HR Manager, HR User) and the admin
  (System Manager, or Administrator) remove a face**, for either reason (owner, 1 December 2026: "face will be
  removed only on certain conditions, not at will ... HR and Admin only can do that. Project Manager as an approving
  authority can never do transactional operations such as enrolling and removing"): a supervisor, engineer or
  project manager is refused (`not_allowed`, "Only HR or the admin can remove a face. Tell HR."). "Employment ended"
  only for an employee who is no longer Active or whose relieving date has come (`employment_not_ended`
  otherwise). An HR manager can lift a
  blocked face with a reason (`face_unblock`; the templates are removed, the record and its history stay, HR and
  the project manager are told).
- **Face model** (since 29 November 2026; `custom_hr/face_auraface.py`): YuNet finds the face and its five points,
  AuraFace v1 says who it is (512 numbers), MiniFASNet V2 and V1SE say whether it is a live face. It replaces
  SFace, which the phone trial showed taking synthetic strangers for the testers (`docs/face-trial.md`). The ERP
  add-on image fetches the models with checksums into `/opt/face-models` (`deployment/face-models.json`,
  `tools/fetch_face_models.py`, register BUILD-11); OpenCV is already in the image. The engine stays **off** until a
  site names it in site config `custom_hr_face` -> `engine`:
  `erpnext_drive_integrations.custom_hr.face_auraface.AuraFaceEngine`. A photograph must hold exactly one clear face
  (detection confidence 0.8, at least 80 pixels); otherwise it is refused and retaken. Thresholds can be set in
  `custom_hr_face` -> `thresholds` (`match` 0.40, `margin` 0.05, `floor` 0.25, `candidates` 3, `minimum_angles` 3,
  `same_person` 0.30, `live_ok` 0.80, `live_floor` 0.30, `same_face` 0.55), within fixed bounds. Engine check (29 November 2026,
  OpenCV 5.0.0, synthetic photos only): the same photo smaller 0.95, the same synthetic person in another pose 0.66,
  another synthetic person 0.16. SFace templates enrolled before no longer match: those workers enrol again.
  Before production: the legal opinion (P95), including the unnamed training data of AuraFace and MiniFASNet.
- **Test site only** (site config `custom_hr_face`): `hr_may_capture: true` lets HR try identification by face
  (`face_identify`, the `/face-trial` page; it records nothing, and team captures stay with supervisors and
  engineers, because HR is not in the capture rules);
  `test_crowd: true` adds 3,336 synthetic strangers (ControlFace10K by HuMInGameLab, CC BY 4.0, numbers only,
  `custom_hr/test_crowd/`, made by `tools/make_face_test_crowd.py`) to every search and reports the closest one
  (`crowd` in the answer). Both work only on the test deployment (`CLOUD_DEPLOYMENT_TIER=test`, set by the
  deployment from its profile): on production they are ignored, whatever the site config says.
- **Test site only, for the load test** (site config `custom_hr_face_test_stand_in_until`, a time at most 8 hours
  ahead; P144, owner, 1 December 2026, decision 12): a stand-in for the phone hardware check, for made-up accounts of
  the seed's domain only (`@attendance-qa.example.net`; P220: Frappe 16.63.1 refuses a new User on `.invalid`, and the
  runtime render rewrites `example.com`), on a marked test copy only (tier `test` and `cloud_test_copy`). A made-up phone gets
  made-up workers only and loses its face part when the time passes, at the daily sweep or with
  `load_test.remove_keys`. A production profile that sets it is refused, every deploy removes it, and the drift check
  reports it ([load test](../../docs/sop/load-test.md)). `load_test.make_accounts` makes up to 200 accounts on ten
  made-up sites (owner, 24 December 2026), refuses while mail is not muted or a notice rule of the site watches
  what it makes, and `remove_keys` closes accounts, workers, teams and sites again.
- **Personal data** (owner, 27 December 2026): no administrator sees any; `personal_rules.py` has the one list of types and fields, `personal_people.py` who sees whose record, `personal_templates.py` and `personal_calls.py` what
  text with template code may read, `personal_window.py`
  the single record and the window ([guide](../../docs/guides/owner-and-administrators.md)).
- **Full rights in the sign-in service** (owner, 27 December 2026): only for a while and only after the owner said yes; `full_rights.py`, its calls in
  `full_rights_api.py` ([guide](../../docs/guides/full-rights.md)).
- **Pay records** (decisions 13 and 26): payslips and every other pay record (`pay_privacy.PAY_DOCTYPES`) are listed,
  opened, shared and assigned only for the person they are for and the HR Head (HR Manager), never by HR
  User or a manager through "reports to". The Employee record's pay fields are at permission level 1 (HR Head); a person reads their own with `pay_privacy.my_pay_details`. The hooks are in `pay_hooks.py`, loaded
  whatever features a site runs.
- **Since 30 November 2026** (follow-ups to #185): a failed live-face reading (no number) at enrolment is refused like
  a print; the engine's failure in identification leaves its Error Log row (written after the rolled-back request; on a
  site whose deferred inserts stay queued, as on the test site (P66), the row may appear late or not at all);
  `/face-trial` exists only on the test deployment (since 1 December 2026; before, where face attendance was switched on).
- **Since 30 November 2026 (P125):**
  - **Live-person step.** Before a face is sent, the phone app asks for a random blink or head turn (1 to 3 of
    `blink`, `turn_left`, `turn_right`) and checks it on the phone (MediaPipe); no video is sent or kept. The app
    reports it as the optional argument `live_step` = `{"challenge": [...], "passed": true|false}` to
    `face_identify`, `face_enrol` and in the `face_capture` payload; anything else is refused as invalid. A Field
    Site with **Live-person step required for faces** (`face_live_step_required`, off by default so older apps keep
    working) refuses a face sent without a passed step, before the photograph is read. Field Face Capture and
    Biometric Consent record `live_step_passed` (read-only). The server cannot see the step itself: it records what
    the app reports, so the step adds to the live-face check, it does not replace it.
  - **Rate limits per person** (`frappe.rate_limiter.rate_limit`, register FRAPPE-30): `face_identify` and
    `face_capture` 120 calls an hour, `face_enrol` 40 an hour (owner: up to 30 workers per supervisor, 30 people per enrolment session).
    Since P135 these are settings (`identify_per_hour`, `capture_per_hour`, `enrol_per_hour`), read at every call,
    and a refusal carries the code `limit_reached`.
  - **Genuine look-alikes (twins).** When enrolment finds the face already enrolled as another employee, HR or the
    admin (who are told whom) may enrol anyway with `override_reason` (10 to 300 characters),
    after checking both identity documents ([SOP](../../docs/sop/field-face-enrolment-and-consent.md), step 6). The
    Biometric Consent records `look_alike_of`, `look_alike_reason`, `look_alike_override_by` and
    `look_alike_override_at`. Anyone else still gets the refusal without a name, with or without a reason.
    Identification still never decides between two look-alikes alone (the margin rule).
- **Capture without choosing the worker, and the project manager's queue** (`custom_hr/face_queue.py`):
  - `api.face_capture(payload)` (POST; `site`, `shift`, `capture_id`, `photo`, `latitude`, `longitude`, `accuracy_m`,
    `gps_captured_at`, and for offline captures `offline`, `device_captured_at`, `clock_offset_s`): for a supervisor
    or assigned engineer. The place and time are validated once, on arrival, under the same rules as a normal
    capture. A confident match is recorded and submitted at once **in the supervisor's name** and goes to
    Approvals as usual. Anything else waits as **Needs review**: an uncertain match, nobody recognised, no clear
    face, face recognition off, or a rule that needs a person (for example a machine allocation). A retry with the
    same `capture_id` returns the same capture.
  - **Face queue** screen on the field team page (approvers only) and `api.face_queue_pending(site)`,
    `api.face_queue_resolve(name, employee, work_mode, asset, remarks)`, `api.face_queue_reject(name, reason)`:
    the project manager **approves the worker the server suggests** (`suggested_employee`, the server's own face
    match; `can_approve` in the list) **or rejects the capture** with a reason (owner, 1 December 2026: never another
    worker by name, `not_suggested`; a capture without a suggestion can only be rejected, `no_suggestion`; while the setting
    `face_approve_on_phone` is no, a face capture can only be rejected (approvals happen only on the key phone):
    every approval, from any device, is refused `approve_off` before any phone request is opened). An
    approved capture is recorded as the server's match (`matched`) for a worker the capturing supervisor may record
    on that shift; a rejection opens an attendance exception for HR and the admin (P156; it names the capture,
    `face_capture`) and tells the supervisor to mark the worker again, under the hand-marking rules. An approver
    cannot decide their own capture or record themselves. `api.face_queue_mine(site)` shows a supervisor what became of their captures of
    the last three days.
  - **Photographs:** private; only the site's approvers and the capturing supervisor can read a queued capture.
    The queue's copy is deleted as soon as the capture is recorded (the attendance entry keeps its own). A rejected
    capture keeps its photograph for 30 days (owner, 26 November 2026), then only the record and the reason remain.
  - The workers used for matching are those deployed on the site's project at the time of upload; a match the
    capturing person may not record waits as Needs review with the reason.
- **Not yet built:** the capture and enrolment screens in the mobile app (take the photograph, call
  `face_identify` when online or `face_capture` when offline), and the live-person step on the phone (the server
  part is built, P125).

### On-phone (offline) face attendance (P135)

The MD's decisions, confirmed by the owner on 30 November 2026: most sites have no signal, so the phone recognises
the worker itself, with the same model, photo preparation and match line as the server, and the server checks every
face again when the phone syncs. Calls in `custom_hr/face_api.py`; what each takes and answers, the encryption format
and the refusal codes: [API.md](API.md), "On-phone (offline) face attendance".

- **Field attendance phones** (`face_phone.py`, record **Field Face Phone**): only the people who register faces or
  take field attendance get the face part: the supervisors and engineers of an enabled site (an engineer leading a
  team too), HR Execs, the HR Head and the admin (P159). **A project manager never gets it**, at any site (G1), nor
  does an HR User who is no project's HR Exec; and a phone holds only the faces of its person's sites. The phone proves itself by Android hardware key attestation (`attestation.py`,
  checked against a one-time challenge kept 10 minutes and used once): a locked bootloader, verified boot, our app's
  package and signing certificate, and Google's revocation list. The key must be able to open what the server seals
  to it (EC P-256 for key agreement, or RSA with OAEP and SHA-256). A refused phone is recorded, and gets no face data.
  The face part is taken away when the role ends (at the next contact, and a daily sweep), or by the HR Head or
  the admin (`face_phone_revoke`, a lost phone); the phone then wipes. A removal applies to the person and to the
  attested key, not only to one install ID: neither registers again until the HR Head or the admin lifts it with a
  reason (`face_phone_lift`, kept in the version history). Google's revocation list is used only when it is no older than
  `attestation_list_max_days`; past that, or with none, no phone is registered (`attestation_list_stale`) and the
  admin is alerted. The daily sweep checks every active phone's chain against the current list and removes a revoked
  one.
- **The face download** (`face_download`): the face numbers of every registered, active worker, sealed to that phone's
  attested key (`face_crypto.py`: AES-256-GCM with a key sealed by ECDH P-256 and HKDF-SHA256, or RSA-OAEP), with a
  version number (**Field Face Change**, kept 180 days) and only the changes since the phone's version, deletions
  first, in pages of 200. Templates leave the server only this way.
- **Sync and re-check** (`face_sync.py`): the phone sends its offline captures and failed checks; the server checks
  every capture again, in the background (P158 point 6(b): the sync answers at once with `Checking`; one drain job
  per site on the `short` queue, without the scheduler, decides each capture with the face settings in force when it
  arrived; after `recheck_tries` the capture goes to the project manager as `server_check_failed` and the admin is
  alerted; `face_capture_states` tells the app the outcome; a lost check is queued again every five minutes and at
  the person's next sync; run `bench migrate` before the new code serves). "Agrees" is recorded and submitted in the
  supervisor's name; "disagrees", a picked name the
  table sends on, a worker marked by hand and a capture older than a day go to the project manager's face queue
  (**Field Face Capture**, with what the phone said and why). A sync, a capture and an attempt each count once
  (request ID, capture ID, attempt ID). A `phone_not_attested` whose hardware verdict no phone can turn around
  (`device_unlocked`, `boot_state`, `root_of_trust_missing`, `security_level`, `revoked`; `face_phone.FINAL_CODES`) carries `marks_final: true` (TM-W1, 10 December 2026), so the
  supervisor is told early; no other refusal does. Only workers of the person's own team (or the team they verify) are counted
  or answered (`not_your_worker` otherwise). A time that is no time refuses that one capture (`capture_invalid`). The
  phone's offline failed checks (no photo) count towards "mark by hand" only, never towards re-registration, and must
  lie after the phone's last complete sync. A capture whose phone marked the location as made up is refused
  (`mock_location`), stored and counted nowhere, and the approvers get the team path's note (P136), once per capture.
- **Picked names** (the SOP's table): every picked name counts as a failed attempt (owner, 1 December 2026); a match
  is accepted; "resembles" (from the floor to the match line) is accepted
  and counted as a failed attempt; below the floor it goes to the project manager; another worker recognised and a
  different name picked goes to the project manager and HR. Online, `face_identify` with the picked `employee` applies
  the same table. After `picks_before_block` picks, picking that worker is blocked until re-registration.
- **Failed attempts and re-registration** (`face_attempts.py`, record **Field Face Attempt**): re-registration opens
  after `reregistration_attempts` failed attempts within `reregistration_days`, the last at least
  `reregistration_min_hours` after the first, tries within `attempt_window_minutes` being one. Only failures the
  server checked count (a pick it re-checked, online or synced). A recognition that was recorded clears the count (the
  moment never moves back). The worker's supervisor or engineer asks by hand with a reason
  (`face_reregistration_request`, record **Field Face Reregistration**); the worker is registered again with a
  connection; at least one photo of a failed attempt the server checked is needed (`reregistration_needs_photo`) and
  the new face must match those photos; the project manager approves it (`face_registration_decide`), never the
  person who asked or registered; the old face stays in use until then. Registering again while it waits replaces it
  as the same re-registration, with the same checks. `failed_checks_mark_by_hand` failed checks **in a row** mean
  "mark by hand" (P155: of a capture session, see below; the worker's own count in a row, since their last recorded
  recognition, last hand mark or last confirmed registration, with no time window, only informs), and the project
  manager is told. `hand_marks_before_reregistration` marks by hand within the rolling `face_count_window_days`
  (7 by default) open re-registration too.
- **Self-update:** a capture the server confirms as a strong, live match (above the match line plus the margin, a
  live-face reading at or above `live_ok`, and above the match line against the registration's own templates) is
  added as a self-update template, up to `adaptive_templates`, the oldest replaced first. The registration's templates
  are never replaced or removed by it; a picked name never changes a face; a confirmed re-registration removes the old
  face's self-update templates. Matching uses both.
- **Supervisor review** (P155; it replaces the older picks watch and its `supervisor_watch_percent`, owner 1 December
  2026: "one supervisor review, not two"): see "Field attendance fully by face" below. A value a site stored for the
  old setting is no field any more and is never read.
- **Codes on every face refusal** (`face_offline.CODES`), as attendance has.
- **Field attendance fully by face (P155; owner, 1 December 2026: "my objective is to fully automate field
  attendance so manual errors or lapses can be minimized. at the same time a small allowance is given to supervisor
  to avoid workers suffering from a genuine issues").** At every site
  (owner, 1 December 2026: team attendance is always by face, at every site, from day one; the per-site switch
  "Face attendance at this site" that P155 first added is removed, and so is the server-wide switch), every team mark of a present worker (online
  `save_capture` and the phone's `face_sync`):
  - is refused for a worker with no registered face (`face_not_registered`): register first; hand marking is only
    for registered workers;
  - must say how the worker was chosen (`face_needed` otherwise); online, `matched` must name (`attempt_id`) the
    `face_identify` the server itself matched to this worker, by the same person at the same site, within
    `attempt_window_minutes`, unused by another mark (`match_not_confirmed` otherwise): the server's word, never
    the app's;
  - by hand, **or by a picked name** (owner, 1 December 2026), only when its **capture session** has
    `failed_checks_mark_by_hand` failed face checks in a row (`mark_by_hand_not_open` otherwise); a hand mark needs a
    photograph. A session is one supervisor capturing one person at one site, until they move on or a face is
    recognised (the developer's review, settled by the coordinator, 1 December 2026: before the pick the phone does
    not know who is in front of it). The mark sends the session's attempt IDs (`session_attempts`); the server counts
    those that are recorded failed checks, each once, by the same person at the same site, of no worker yet or of
    this worker, unused by another mark, within `attempt_window_minutes` before the mark. Online, a `face_identify`
    with an `attempt_id` that recognises nobody the person records is such a check (no worker yet); offline, the
    phone's synced attempts are. A mark that uses them makes them the worker's and that mark's. Each mark by hand or
    by a picked name is a `hand` row of **Field Face Attempt**, counted towards re-registration and the supervisor
    review. A worker counts as registered only with a confirmed registration (one still waiting for the project
    manager does not). The pick block and the SOP's pick table work as before. The hourly limit of face checks never opens
    marking by hand: it only means wait;
  - from a phone, is refused when it was taken more than `days_without_sync_stop` days after the phone's previous
    complete sync (`phone_sync_too_old`): a phone that has not synced for that long marks nobody.

  A mark by hand **always** waits for the project manager's approval, at every site, even one that approves
  automatically; one by a picked name too. Its photo is compared afterwards on the server with
  the worker's registered face (a background job): below the match line, or with no clear face, the entry is marked
  **Hand-mark photo does not look like the worker** (`hand_photo_mismatch`, `hand_photo_check`) and the site's project
  managers are told, with no face data; without the face engine it is recorded as "Not checked". The **supervisor
  review**: when a supervisor's marks by hand (and by a picked name) in a rolling 7 days reach
  `hand_mark_review_percent` of their team marks in those days, HR, the project manager and the admin (the alert
  inbox) are told, at most once in 7 days per supervisor, with no names and no face data; it acts in one function,
  `face_sync.supervisor_review_due(supervisor, site, hand_marks, team_marks, percent, window_from, window_to)`. A
  recognition ends only the run of failed checks; it never clears the pick block nor the 7-day hand-mark counts.
- **A project manager anywhere is one everywhere (G1; owner, 1 December 2026):** an enabled project manager
  (approver) of any enabled site marks nobody, registers no face (whatever other roles they hold), asks for no
  re-registration and gets no face files, at any site (`access.project_manager_anywhere`, `refuse_project_manager`,
  code `not_allowed`); `bootstrap` says `supervisor` and `verifier` false everywhere for them. Release check:
  `service.project_managers_who_mark_anywhere`.
- **Marks of someone removed since (G4; owner, 1 December 2026):** offline captures a supervisor or engineer took
  before being removed from the site (or before becoming a project manager) are accepted: their phone's last sync
  sends them, and they wait in the project manager's face queue (`supervisor_removed`), with who made them; nothing of
  them counts, and an approved one is recorded in that person's name, marked `captured_by_removed`
  (`face_sync.removed_from`, `removal_bound`, `_removed_capture`).
- **A project manager's own check-out away from the site (Q5; owner, 1 December 2026):** accepted like their check-in,
  marked `checkout_outside_fence` (or no location) and `hr_confirmation_required`; HR or the admin confirm it with
  `hr_confirm`, also on a day already approved (`service.confirm_checkout`: a rejection keeps the day and opens an
  attendance exception).
- **Own check-in by face (P155):** where the site's **Face check at own check-in** (`own_checkin_face`) is Required,
  a selfie is always needed and `self_check_in` checks it against the
  person's own registered face on the server: `face_not_registered` without one, `own_face_not_matched` below the
  match line, `not_live`, `no_clear_face` or `engine_off` as for every face check. The entry keeps the score.
- **The add-on files and the voice file** (`face_addon_manifest`, `face_addon_file`): read-only, from the site's
  private folder `sites/<site>/private/face-addon/` (a deployment mounts the files there read-only, or places them
  there; nothing is in this repository and Frappe's backups of private files do not include them). **The files are
  pinned from their publishers**, not from a laptop: `deployment/face-models.json` lists each one with an
  exact-revision publisher URL, its size, SHA-256 and licence (the files marked `phone` in `sources`, and
  `phone_sources`), and `python3 tools/fetch_face_addon.py --output sites/<site>/private/face-addon --local <our
  copy>` fetches them, refuses any file whose checksum differs, and writes the folder's `manifest.json` from the pins
  (`{"files": [{"name", "kind": "face" | "voice" | "notice", "version", "sha256", "size", "required", "licence"}]}`).
  The files built by us have no publisher: `strangers.bin` (from ControlFace10K) and `ict468.bin` (from ICT FaceKit)
  come from our own copy (`--local`), and the two live-check files `MiniFASNetV2_float32.tflite` and
  `MiniFASNetV1SE_float32.tflite` (built by us from the pinned ONNX files, owner 1 December 2026) from this
  repository (`deployment/face-models/minifasnet-litert/`, their `repository_copy`); all are checked against the
  same checksums. The pinned ONNX MiniFASNet files are the server's only since 2 December 2026 (owner, decision 18:
  ship our own build; no `phone` flag): the phone gets the two `_float32.tflite` files. Our copy store
  (`tools/upstream_copies.py`) keeps every publisher's files too. The server lists only the files that exist and match
  their listed SHA-256, and serves them after its own check (by nginx's X-Accel-Redirect where the proxy offers it,
  else Frappe streams the file): the face part's files to people whose role needs them, the voice files and the
  licence notices to anyone signed in. Checked on 1 December 2026: every publisher file equals the copy the
  developer tested on the phone (their note on #200).
- **The phone's alignment points:** the phone aligns faces on MediaPipe's points, the server on YuNet's; for the same
  face the two templates differ (cosine median 0.950 on the 3,336 ControlFace10K people), enough to make a re-check
  near the line disagree. So the phone sends, with each synced capture, each online check and each registration
  photo, the five points it aligned on; the server still finds the face with YuNet and lines it up on the phone's
  points only when all five lie inside that face's box (of a sane size) in an upright face shape, else on its own,
  and records which it used (`alignment`). The decision is always the server's own reading.
- **Registration from the phone:** the phone sends the images (its five straight-on frames, with `straight_on` and
  their points) and the live step's result; the server computes the templates itself (the same line-up, AuraFace,
  unit length; with `straight_on` one template, the unit-length mean of the frames, as the phone makes it) and runs
  its own live-face check. Numbers computed by a phone are never stored. `face_people` gives each worker's
  `face_state` for the phone (`registered`, `waiting`, `none`), scoped to what the person may see.
- **The margin over strangers:** a match needs the margin over the next worker **and** over the 3,336 synthetic
  strangers (`custom_hr/test_crowd/`, numbers only) on every site, as the phone measures it with `strangers.bin`
  (the same people). The strangers are never offered or named; on a test site with `test_crowd` they also compete as
  before.
- **Private site config** `custom_hr_face` -> `attestation`: `package` (the app's package name), `signing_cert_sha256`
  (a list of the release signing certificates' SHA-256, hex), optional `minimum_security` (`TrustedEnvironment`,
  default, or `StrongBox`), `minimum_patch_level` (`YYYYMM`), `status_url` (default Google's revocation list). Without
  `package` and a digest, phones are refused with `attestation_not_configured`. The revocation list is fetched daily
  into `sites/<site>/private/attestation-status.json`; when the fetch fails the last good copy is used and the failure
  is in the Error Log.

### Face attendance settings (Field Face Settings, P135)

Every limit of face attendance is an admin setting in the Single doctype **Field Face Settings** (`/app/field-face-settings`),
with a default and an allowed range checked when it is saved (`face_settings.py`). The **security numbers** (marked
"owner") can be changed only by the owner: named in the private site config `custom_hr_owners` on the server as
`{"user", "sub"}` (the ERP user and their sign-in subject; set there, never from the Desk) and signed in through the
sign-in service as that subject in the same session (the user Administrator only while the site is installed or
migrated); HR managers and the admin change the others. A security number written around the page (one that differs
from the newest settings version) is not used, a save is compared with that version, and the hourly check tells the
admin.
Every change is kept in the version history (who, what, when). On install and every migrate the values in force are
written into empty fields; until then, for `match_line` and `match_margin`, the older site config `custom_hr_face` ->
`thresholds` (`match`, `margin`) is read, except that `match` 0.40, the server's old default, gives way to the new
0.45 (the owner's decision; the phone searches every registered worker); any other value a site chose is kept. The other thresholds (`floor`, `candidates`, `minimum_angles`,
`same_person`, `live_ok`, `live_floor`, `same_face`) stay in that site config, as before.

| Setting | Default | Range | What |
|---|---|---|---|
| `match_line` (owner) | 0.45 | 0.38 to 0.70 | the score a face needs, on the phone and on the server |
| `match_margin` (owner) | 0.05 | 0.02 to 0.20 | how far the best worker must lead the next one |
| `resembles_floor` (owner) | 0.30 | 0.20 to 0.40, below the match line | a picked name from here up to the line is accepted and counted as a failed attempt |
| `adaptive_templates` (owner) | 3 | 0 to 10 | self-update templates per worker; 0 switches the self-update off |
| `report_close_margin` (owner) | 0.05 | 0.01 to 0.20 | P355: the face check report shows a failed check as "Close" when its best score lies within this much under the match line, else "Far"; the score itself is never shown. Not in `settings`. |
| `reregistration_attempts` | 3 | 2 to 10 | failed attempts that open re-registration |
| `reregistration_days` | 7 | 1 to 30 | the days they are counted over |
| `reregistration_min_hours` | 1 | 0 to 48 | hours between the first and the last attempt |
| `attempt_window_minutes` | 10 | 1 to 120 | tries within these minutes are one attempt |
| `picks_before_block` | 5 | 1 to 20 | picked names before picking that worker is blocked |
| `failed_checks_mark_by_hand` | 5 | 1 to 5 | failed face checks **in a row of one capture session** before "mark by hand" (and a picked name); P155 |
| `hand_marks_before_reregistration` | 3 | 3 to 5 | marks by hand (or by a picked name) of one worker within `face_count_window_days` that open re-registration; P155 |
| `face_count_window_days` | 7 | 7 to 30 | **Owner only.** The rolling days hand marks are counted over (re-registration, on the phone too, and the supervisor review); P310 |
| `hand_mark_review_percent` | 10 | 5 to 15 | a supervisor's marks by hand (and by a picked name) within `face_count_window_days`, % of their team marks, that put them on review; P155 |
| `days_without_sync_stop` (owner) | 2 | 1 to 3 | days without a sync before the phone marks nobody, by face or by hand; the server refuses what it marked later (P155) |
| `days_without_contact_wipe` (owner) | 7 | 1 to 30, not fewer than the above | days without server contact before the phone hides and locks its face data (no wipe for days alone; owner, 6 December 2026) |
| `attestation_list_max_days` (owner) | 3 | 1 to 14 | days Google's revocation list may be old before no phone is registered and the admin is alerted |
| `identify_per_hour` | 120 | 10 to 600 | face checks an hour per person |
| `capture_per_hour` | 120 | 10 to 600 | offline captures an hour per person (face capture and sync) |
| `queue_photo_per_hour` | 120 | 10 to 600 | a waiting capture's photos the project manager opens an hour (`face_queue_photo`; P217, S10) |
| `enrol_per_hour` | 40 | 5 to 200 | registrations an hour per person |
| `request_keep_days` | 90 | 90 to 365 | days a request ID and its first answer are kept: a resend within them answers the first answer and does nothing twice (P157) |
| `recheck_tries` | 3 | 1 to 5 | tries of the server's background re-check of a synced capture; then it waits for the project manager (only to reject) and the admin is alerted (P158 6(b)) |
| `recheck_stale_minutes` | 5 | 2 to 30 | minutes before a re-check still waiting is queued again; also the wait after each failed try, times the tries so far (P158 6(b)) |

The match line is 0.45 for phone and server, the owner's decision of 1 December 2026 ("use 0.45 for both"): the phone
trial's line, where different people reached at most 0.44, and the phone searches every registered worker rather than
one project. Its known cost: re-scoring the server's trial (`docs/face-trial.md`), 0.45 would have dropped about a
quarter of one tester's recognitions. The phone takes the line, the floor, the margin and the live-face numbers from
the server in every answer (`limits`), never from its own built-in values.

### Phone app settings (Phone App Settings, P141)

The phone app reads every operational number and choice from `bootstrap`'s `settings` (one flat object) and keeps a
default of its own only for a key the server leaves out (`app_settings.py`; the keys are the developer's table on #212,
A3, minus `field_app_roles`: one app). They are set in the Single doctype **Phone App Settings**
(`/app/phone-app-settings`) by the admin (System Manager); HR managers can read them. Each has its default in one
place in the code and its range checked when it is saved; the **security settings** (marked "owner") can be changed
only by the owner (`custom_hr_owners`, as on Field Face Settings; the owner also needs the System Manager role to edit
the fields). The face numbers above come in the same `settings` object under their own names, so the phone has one
list.

- **Written around the page** (a script, a direct database write): a stored value out of range falls back to its
  default, key by key; a security setting that differs from the newest settings version is not used (the version's
  value is), and a save of the page is compared with that version and says so when refused. The hourly
  `app_settings.check_settings` (also run after a migrate) tells the admin once, as a critical alert for a held security
  value with a notice and a mail to the owners named on the server, and closes the alert when all is well; it also
  reports server scripts switched on (`server_script_enabled`).
- **Enforced where:** `auto_check_out_hours` and `location_max_age_minutes` by the server too (the stricter of the
  setting in force at the capture and now); `late_save_max_days` by the server, as it stands when the late save
  arrives (`late_save.py`); `trace_visible_to` by the server (a task's trail is answered only to the
  people it names); `key_unused_days` by the app until the server's device keys (P82) are built; `chat_one_to_one`
  and `mail_save_attachments` are the app's display choices, which no server of ours enforces.
- `latest_app_version` reaches the app as `bootstrap`'s own field only while the download page really offers it.
- **A setting that comes with an update** gets its default stored after the migrate (`settings_fill.py`), so its box is
  never empty and the page can be saved. A box that holds anything stays as it is; no settings version is written for it.

- **Modules by role:** the table "Modules by role" gives a role its own list of modules; a person holding listed
  roles sees all their rows' modules together, and the company-wide `modules` when none of their roles is listed.
- **Every change is a numbered settings version** (Phone App Settings Version, written by the server, never edited):
  every save of this page or of Field Face Settings that changes a value records the whole list as it now applies,
  with the time and who saved it. `bootstrap` and `phone_state` answer the number (`settings_version`). A capture is
  judged by the settings in force when it was taken (the location's age), and an automatic check-out is fixed at the
  check-in from the setting then in force; an older number a phone sends never chooses the rule (G7 on #225).
- **Who downloads the face files is not a setting** (G1, owner, 1 December 2026: a project manager never gets them;
  a setting could hand them back). `face_phone.needs_face_part` decides.

| Setting | Default | Range | What |
|---|---|---|---|
| `modules` | cockpit, tasks, inbox, chat, mail, hr | cockpit, tasks, inbox, chat, mail, hr, drive | Modules shown in the app: for everyone; a role in the table below may get its own list. |
| `lock_away_minutes` (owner) | 3 | 1 to 30 | Minutes away before the app locks: the app asks for the screen lock again. |
| `lock_misses` (owner) | 5 | 3 to 10 | Wrong unlocks before the app signs out: on the phone. |
| `offline_lock_hours` (owner) | 12 | 1 to 24 | Hours offline before the app locks: until the phone reaches the server again. |
| `remind_hours` | 2 | 1 to 24 | Hours between reminders of waiting items: in the app. |
| `language` | en | en | Language: more later. |
| `attendance_unapproved_shown_as` | waiting | waiting, present | An unapproved attendance is shown as: to the person. |
| `own_request_fingerprint` | no | yes or no | Fingerprint before sending one's own requests. |
| `leave_apply` | yes | yes or no | Leave applications in the app. |
| `payslips` | yes | yes or no | Payslips in the app. |
| `tasks_small_step_fingerprint` | no | yes or no | Fingerprint for a small task step. |
| `tasks_count` | overdue, today, to_confirm | overdue, today, to_confirm | What the Tasks number counts. |
| `tasks_soon_days` | 7 | 1 to 30 | Days that count as "due soon" and "this week" for tasks: the server's task numbers and groups and the app's lists; also the due date the app suggests for a new task. |
| `chat_one_to_one` | no | yes or no | One-to-one chats: a display choice the app applies; no server of ours enforces it. |
| `chat_announcement_posters` | HR User | roles that exist | Roles that post announcements: a role that does not exist on the site is left out. |
| `chat_pin_announcements` | yes | yes or no | Pin announcements. |
| `chat_pinned_rooms` |  | room addresses | Pinned rooms: room addresses, one per line. |
| `chat_own_site_first` | yes | yes or no | The person's own site's room first. |
| `chat_archive_hours` | 72 | 1 to 720 | Hours before a quiet room is archived in the app. |
| `chat_keep_days` | 7 | 1 to 30 | Days of chat kept on the phone. |
| `chat_make_task` | managers | nobody, managers | Who may make a task from a message. |
| `chat_calls_outside` | no | yes or no | Calls with people on other Matrix servers: Yes opens the call server to the internet. Changing it changes nothing by itself: the operator deploys it on the chat server ([calls in chat](../../docs/sop/chat-calls.md)). |
| `mail_save_attachments` | no | yes or no | Attachments may be saved to the phone: a display choice the app applies; no server of ours enforces it. |
| `mail_company_domains` |  | domain names | The company's mail domains: one per line; left out when empty, so the app uses its own default. |
| `auto_check_out_hours` | 12 | 1 to 24 | Hours after a check-in before the automatic check-out: the server checks out at this time; fixed for each entry at its check-in. |
| `location_max_age_minutes` | 5 | 1 to 30 | Minutes a location may be old at a capture: the server refuses an older one. |
| `late_save_max_days` | 5 | 1 to 30 | Days a late paper may still be entered on a computer (P417, [guide](../../docs/guides/day-closing.md)) or sent from the phone, also tasks and site times, counted from when it was made: the server refuses an older one (`too_old_to_save`); decisions have their own, shorter limits (owner, 6 December 2026; 5 instead of 7 since 30 December 2026). Also the longest life of the phone's send-only token (BG-1b, "Sending while the phone is locked" below). |
| `exception_record_day_on_phone` | no | yes or no | **Owner only.** P243 (R18): yes: HR (the site's HR Exec or the HR Head) may record or link an exception's worked day on the key phone (`attendance_exception_record_day`). No: refused with `record_day_off`; HR records the day in its Attendance screen and the project manager links it, as before. OWNER-AGENT: off until the owner turns it on. |
| `hr_attendance_on_phone` | no | yes or no | **Owner only.** Q4 (owner's answer on #383, 15 December 2026): yes: HR may mark and correct an office employee's day on the key phone (`hr_attendance_mark`, `hr_attendance_correct`; Work From Home only on an approved work-from-home day). No: both refused with `hr_attendance_off` and the app offers neither; HR marks days in its Attendance screen. |
| `attendance_closing` | yes | yes or no | P416 (29 December 2026): yes: the people without attendance are listed the next morning and HR and the project managers of the site are told. no: nothing new is listed and nobody is told; the lists there stay readable, and the days while it was off are never made up. |
| `attendance_closing_hours` | 2 | 0 to 12 | P416 (29 December 2026): Hours after a site's last shift ends until its list is made (a site without a shift: after midnight), never before the morning hour below. |
| `attendance_closing_from_hour` | 9 | 5 to 11 | P416 (owner, 30 December 2026): Hour of the next morning from which the list is made; later where a night shift ended too late for that. Whole hours. |
| `attendance_closing_head_hour` | 12 | 12 to 23 | P416 (29 December 2026; noon instead of 20 since 31 December 2026): Hour of the next day at which the HR Head is told what is still open, and of a late mark nobody has seen. |
| `attendance_closing_on_phone` | no | yes or no | **Owner only.** P416 (29 December 2026): yes: HR may enter a missing day on the key phone too. no: refused with `computer_only`, and the phone shows the list only; HR enters the day on the computer. |
| `attendance_closing_hr_until` | payroll | payroll or limit | P417 (1 January 2027; the default is a proposal, not decided): payroll: HR may enter a missing day until payroll is done. limit: only within `late_save_max_days`, else `too_old_to_enter`. |
| `day_closing` | yes | yes or no | P417 (1 January 2027): the unfinished papers of yesterday are listed every morning (`day_closing/`). Who sees them is chosen in Unfinished Paper Type; until then nobody does. no: nothing new is listed and nobody is told. |
| `closing_next_working_day` | no | yes or no | P417 (1 January 2027): no: a day is settled by noon of the next day (owner, 30 December 2026). yes: that noon waits for the next working day, by the company's holiday list, for attendance and papers. |
| `fence_times` | no | yes or no | **Owner only.** P288 (owner, 17 December 2026): yes only after the face and attendance agreement with the entry and exit line (version 6) is set: the key phones of people who check themselves in then record only when they enter or leave their own site's fence, in their shift (`fence_times.py`); no: nothing is recorded or taken (`fence_times_off`). |
| `fence_shift_margin_minutes` | 30 | 0 to 180 | P288: minutes before and after a shift in which site entry and exit times are recorded; outside, the phone records nothing and the server takes nothing (`outside_shift`). |
| `fence_keep_days` | 45 | 1 to 90 | P288: days site entry and exit times are kept, then deleted by the daily job; a missed check-in can be claimed only within these days. |
| `own_face_hint` | no | yes or no | **Owner only.** P349 (the owner and the MD, 19 and 21 December 2026): yes offers the "Looks like you" hint at one's own check-in. A person who agrees on their phone keeps a sealed copy of their own confirmed face there (no-backup folder) and downloads the face model once; `own_face` answers only the phone app's own sign-in, about the caller only; the server's check stays final (`own_face.py`). |
| `leave_allocation_second_approver_days` | 0 | 0 to 366 | **Owner only.** Q5 (the owner's agent on #383, 15 December 2026): 0 is off (an allocation made on the phone is submitted at once). Above 0 it is compared with the employee's counted total: every day given (every positive leave ledger entry, a Leave Adjustment's too) of any kind in every 12 months that touch the allocation, plus earned leave still to come, plus the new days. Only an assignment's own approved submit links an allocation to it. A Leave Policy Assignment is judged as a whole at its submit (its annual amounts plus the counted days): above it, one HR manager saves it and another submits it. Only a draft's owner changes its days, kind, period or employee. The rule is applied everywhere, on the phone and on the Desk; 0 turns it off. An allocation made on the phone that takes the total above it stays a draft (`pending_second`) until another HR Manager approves it with their own signed decision (`hr_leave_allocation_decide`); its maker never approves it, under any account, on the Desk either (`raised_by_you`); only an HR Manager who is not the employee approves it. Every allocation made on the phone while it is above 0 carries the mark `custom_waits_second_approver` (kept through cancel and amend). Any allocation submitted on the Desk (a Leave Policy Assignment's included) that takes the total above it needs the second approver too, and is on the phone's waiting list as a draft; the scheduler, migrations and Administrator are exempt. A top-up of any allocation ("Allocate leaves" by the Desk or the REST route, an update after submit, a Leave Adjustment) that takes the total above it is refused for everyone: larger amounts go through cancel and amend. A waiting draft's days are changed only by its owner. A Compensatory Leave Request is not refused. Before migrate the phone refuses to give days and the ledger refuses entries above it (`second_approver_not_ready`). |
| `hr_link_trusted_users` | (empty) | user accounts | **Owner only.** #391 (owner, 17 December 2026, option (b); named accounts, never roles): an Employee record's link to a user counts for HR's requests only when the server stamped it (Employee validate, `hr_writes.stamp_link`) for the Administrator or one of these accounts, enabled, and not the person themselves; else `link_untrusted`. Every change is a settings version. An account on the list is neither renamed nor deleted, by anyone, until the owner takes it off (`hr_writes.trusted_rename`). Not sent to the phone. |
| `hr_link_stamp_since` | (empty) | a real date and time, YYYY-MM-DD HH:MM:SS (an impossible one is refused) | **Owner only.** #391: set once by the migrate that installs the link stamp (`hr_writes.install`; a later migrate never moves it); after that only the owner changes it, and leaves it as installed (a later time puts more records on their history reading). Staff records made before it keep their old link reading (history, else maker) until linked again; `hr_requests.release_report` lists them. Not sent to the phone. |
| `face_approve_on_phone` | no | yes or no | MDD-3 (10 December 2026): yes: the project manager may approve a face capture on the key phone. **No: a face capture can only be rejected (approvals happen only on the key phone)**; the app offers only the rejection, and `face_queue_resolve` refuses every approval from any device, a computer included, with `approve_off`, before any phone request is opened. A rejection always works. |
| `send_wake_after_minutes` | 30 | 15 to 240 | Minutes a key phone may be silent before it is woken to send: with a live send-only token; once per silence (BG-S9; the job runs every 15 minutes). |
| `photo_max_side_px` (owner) | 1280 | 640 to 1920 | Longest side of a photo, in pixels: sent from the phone. |
| `key_unused_days` (owner) | 7 | 1 to 90 | Days a phone key may stay unused: then the phone signs in again; the app applies it, and the server too when its device keys (P82) are built. |
| `trace_visible_to` | admin | admin, all | Who sees an item's trail in the app: the server answers a task's trail only to these people. |
| `date_format` | dd-MMM-yy | dd-MMM-yy, d MMM yyyy, dd-MM-yyyy, dd/MM/yyyy, yyyy-MM-dd | How the app writes dates: "22-Dec-26" by default. |
| `time_format` | 24h | 24h, 12h | How the app writes times: 24h: 18:04; 12h: 6:04 pm. |
| `latest_app_version` | empty | up to 40 letters, digits, . + - | The current app release: shown on the download page, and to the app (bootstrap's latest_app_version) only while its file is there and matches; empty: no release offered yet. Not in `settings`. |
| `latest_app_sha256` (owner) | empty | 64 hexadecimal characters | SHA-256 of the current release file: the download page serves the file only when it matches; empty: no release offered. Not in `settings`. |
| `app_download_per_hour` | 300 | 30 to 3000 | Downloads of the release an hour from one address: a whole site behind one connection downloads at once on its first day. Not in `settings`. |
| `check_in_grace_minutes` | 60 | 15 to 240 | P172: minutes after the shift start before work needs a check-in: after it, a person without a check-in today cannot submit, verify, approve or pay. |
| `presence_day_start_hour` | 9 | 0 to 23 | P172: the hour the day starts for a person without a shift (no Shift Assignment, no default shift, no check-in site's day shift). Not in `settings`. |
| `check_in_cue_seconds` (owner) | 30 | 10 to 120 | P172: seconds a check-in step (the server's random cue: blink, turn left or right) stays valid, once; the person does it in about a second. |
| `check_in_offline_allowed` (owner) | yes | yes or no | P172: a check-in without signal, signed by the phone's key with the app's own step, matched by the server when it arrives; one it cannot match goes to an approver. |
| `same_network_rule` | no | yes or no | P172: a second device works only on the phone's network (a phone hotspot counts); outside it the second device is signed out. |
| `same_network_check_minutes` | 15 | 15 to 30 | P172: minutes between the phone's network checks (its heartbeat); one missed beat is allowed. |
| `second_device_idle_minutes` (owner) | 30 | 15 to 60 | P172: minutes without use before a second device (laptop, desktop, thin client, tablet) is signed out. Not in `settings`. |
| `second_device_max_hours` (owner) | 4 | 1 to 4 | P172: hours from its sign-in before a second device is signed out in any case. Not in `settings`. |
| `phone_request_keep_hours` | 24 | 1 to 72 | P183: hours an approval started on a computer waits on the phone before its request is closed (the item still waits in the Inbox). Not in `settings`. |
| `apple_pay_limit` | 25000 | 0 to 1000000 | P172 AP1 (owner, 2 December 2026): the largest payment (rupees, the company's currency) an Apple sign-in may approve or pay; above it, or when the amount is not one number (a payroll, a payment order), the key phone is needed. Not in `settings`. |
| `apple_signin_approvals` (owner) | yes | yes or no | P172 (owner, 2 December 2026): members of the Apple exception group verify, approve and pay from their Apple sign-in until the iPhone app exists; each is recorded as `apple-signin`. An Apple Passwords key syncs to the person's iPad and Mac: the server cannot tell them apart. Not in `settings`. |
| `decision_signature` (owner) | yes | yes or no | P217 (S10; MDD-2): every verify, approve and pay from the app carries the phone key's signature over that very request (`X-Signed-Decision`, `presence.require_signed_decision`). `no` is the owner's exception (owner, 14 December 2026, until the app that signs ships; it replaced "only on a test site"): allowed on any site, by the owner only, and while it is `no` the admin alert inbox shows a standing notice (`decision-signature-off`). A `no` written around the page is not obeyed. Not in `settings`. |
| `decision_signature_seconds` (owner) | 120 | 30 to 600 | P217: seconds from the fingerprint to the request's arrival, after the phone's measured clock difference; older is refused `signature_expired`, unless it is a resend within `decision_resend_hours`. In `settings` (b95). |
| `decision_resend_hours` (owner) | 24 | 1 to 72 | MD, 11 December 2026: the app resends a signed decision by itself after a lost answer or no signal, with no second fingerprint; the same request ID with the same signed body is accepted this long after the fingerprint, once (a carried-out one gets its first answer; another request ID is `signature_mismatch`). Older than `decision_signature_seconds`, it must name the revision of what it decides, still current (`stale_decision`). In `settings` (b95): the app reads its resend window from here. |
| `decision_resend_hours_attendance` (owner) | 24 | 0 to 24 | P311 (owner and MD, 20 December 2026; the upper limit fixed in code): how long after the fingerprint a signed decision on attendance may still arrive, sent again by the app by itself after a lost answer or no signal (as `decision_resend_hours`, which stays for a call of no kind). 0: only with signal (within `decision_signature_seconds`). The kind comes from the call and the document type (`presence_rules.decision_kind`); every pay is a payment; a document of no kind takes the fewest hours of any kind. In `settings` and in `bootstrap`'s `decision_windows`. |
| `decision_resend_hours_team_marks` (owner) | 24 | 0 to 24 | P311 (owner and MD, 20 December 2026; the upper limit fixed in code): how long after the fingerprint a signed decision on team marks may still arrive, sent again by the app by itself after a lost answer or no signal (as `decision_resend_hours`, which stays for a call of no kind). 0: only with signal (within `decision_signature_seconds`). The kind comes from the call and the document type (`presence_rules.decision_kind`); every pay is a payment; a document of no kind takes the fewest hours of any kind. In `settings` and in `bootstrap`'s `decision_windows`. |
| `decision_resend_hours_leave` (owner) | 24 | 0 to 24 | P311 (owner and MD, 20 December 2026; the upper limit fixed in code): how long after the fingerprint a signed decision on leave may still arrive, sent again by the app by itself after a lost answer or no signal (as `decision_resend_hours`, which stays for a call of no kind). 0: only with signal (within `decision_signature_seconds`). The kind comes from the call and the document type (`presence_rules.decision_kind`); every pay is a payment; a document of no kind takes the fewest hours of any kind. In `settings` and in `bootstrap`'s `decision_windows`. |
| `decision_resend_hours_tasks` (owner) | 24 | 0 to 24 | P311 (owner and MD, 20 December 2026; the upper limit fixed in code): how long after the fingerprint a signed decision on tasks may still arrive, sent again by the app by itself after a lost answer or no signal (as `decision_resend_hours`, which stays for a call of no kind). 0: only with signal (within `decision_signature_seconds`). The kind comes from the call and the document type (`presence_rules.decision_kind`); every pay is a payment; a document of no kind takes the fewest hours of any kind. In `settings` and in `bootstrap`'s `decision_windows`. |
| `decision_resend_hours_machinery_hours` (owner) | 24 | 0 to 24 | P311 (owner and MD, 20 December 2026; the upper limit fixed in code): how long after the fingerprint a signed decision on machinery hours may still arrive, sent again by the app by itself after a lost answer or no signal (as `decision_resend_hours`, which stays for a call of no kind). 0: only with signal (within `decision_signature_seconds`). The kind comes from the call and the document type (`presence_rules.decision_kind`); every pay is a payment; a document of no kind takes the fewest hours of any kind. In `settings` and in `bootstrap`'s `decision_windows`. |
| `decision_resend_hours_petty_cash` (owner) | 4 | 0 to 24 | P311 (owner and MD, 20 December 2026; the upper limit fixed in code): how long after the fingerprint a signed decision on petty cash may still arrive, sent again by the app by itself after a lost answer or no signal (as `decision_resend_hours`, which stays for a call of no kind). 0: only with signal (within `decision_signature_seconds`). The kind comes from the call and the document type (`presence_rules.decision_kind`); every pay is a payment; a document of no kind takes the fewest hours of any kind. In `settings` and in `bootstrap`'s `decision_windows`. |
| `decision_resend_hours_purchases` (owner) | 4 | 0 to 24 | P311 (owner and MD, 20 December 2026; the upper limit fixed in code): how long after the fingerprint a signed decision on purchases may still arrive, sent again by the app by itself after a lost answer or no signal (as `decision_resend_hours`, which stays for a call of no kind). 0: only with signal (within `decision_signature_seconds`). The kind comes from the call and the document type (`presence_rules.decision_kind`); every pay is a payment; a document of no kind takes the fewest hours of any kind. In `settings` and in `bootstrap`'s `decision_windows`. |
| `decision_resend_hours_expenses` (owner) | 4 | 0 to 24 | P311 (owner and MD, 20 December 2026; the upper limit fixed in code): how long after the fingerprint a signed decision on expenses may still arrive, sent again by the app by itself after a lost answer or no signal (as `decision_resend_hours`, which stays for a call of no kind). 0: only with signal (within `decision_signature_seconds`). The kind comes from the call and the document type (`presence_rules.decision_kind`); every pay is a payment; a document of no kind takes the fewest hours of any kind. In `settings` and in `bootstrap`'s `decision_windows`. |
| `decision_resend_hours_store_issues` (owner) | 4 | 0 to 24 | P311 (owner and MD, 20 December 2026; the upper limit fixed in code): how long after the fingerprint a signed decision on store issues may still arrive, sent again by the app by itself after a lost answer or no signal (as `decision_resend_hours`, which stays for a call of no kind). 0: only with signal (within `decision_signature_seconds`). The kind comes from the call and the document type (`presence_rules.decision_kind`); every pay is a payment; a document of no kind takes the fewest hours of any kind. In `settings` and in `bootstrap`'s `decision_windows`. |
| `decision_resend_hours_payments` (owner) | 0 | 0 to 4 | P311 (owner and MD, 20 December 2026; the upper limit fixed in code): how long after the fingerprint a signed decision on payments (bank transfers and payouts) may still arrive, sent again by the app by itself after a lost answer or no signal (as `decision_resend_hours`, which stays for a call of no kind). 0: only with signal (within `decision_signature_seconds`). The kind comes from the call and the document type (`presence_rules.decision_kind`); every pay is a payment; a document of no kind takes the fewest hours of any kind. In `settings` and in `bootstrap`'s `decision_windows`. |
| `send_key_idle_days` (owner) | 3 | 1 to 30 | P311: the send-only token (sending while the phone is locked) is refused `send_token_invalid` after this many days without opening the app with the fingerprint (the time the phone app's sign-in already keeps); it is not ended, and the app asks for a new one at the next opening. In `settings`. |
| `pay_resend_after_rollback` (owner) | no | yes or no | Third review: a pay whose RazorpayX payout may have gone out before the server failed is sent again by the app only when yes, and only while RazorpayX keys a payout by the Payment Entry's name (`presence.payout_key_is_entry_name`, PAYMENT-3); no: the person pays again. A pay carried out whose answer was lost gets its first answer either way (`request_log`). Not in `settings`. |
| `decision_web_view_unsigned` (owner) | no | yes or no | P217, O3 (the owner, 11 December 2026: keep no): a web page on the key phone (a cookie session, not the app's token) cannot sign. `no`: only the app's own screens verify, approve and pay; signed approvals are on in production only when no decision is made from a web view, so every decision screen is native before production. `yes`: a web page on the key phone still may, unsigned. An Apple-exception sign-in follows `apple_signin_approvals` instead (O2). Not in `settings`. |
| `late_signature_kinds` (owner) | correction, check_out, tasks | correction, check_out, tasks | P217 (S10), BG-S11: the saves kept on the phone that may go out on the signature the phone key made when they were saved (with the send-only token while the phone is locked, and a correction without its own check-in signature). One left out is refused `late_signature_off` and waits for the open app; with the open app's session and its own signature, late fields are ignored as before (BG-S12). Empty means all three. |
| `phone_admin_roles` (owner) | Employee, Field Supervisor, Field Attendance Approver, Field Attendance Verifier, HR User | roles that exist | Needs 8 on #225 (P242; HR Manager not in the default, owner 14 December 2026): the roles the admin may give or take on the key phone (`admin_role_set`). System Manager is given and taken by the owner alone, whatever the list says (P398); Administrator, Guest, All and Desk User never. Not sent to the phone (`admin_users` answers `assignable`). |
| `face_report_roles` (owner) | HR Manager | HR Manager | P355: the roles that may open the face check report (Desk report **Face Check Results**); no administrator since 27 December 2026 (the owner's own account keeps it), no other role can be added; the server refuses everyone else (`not_allowed`). Not sent to the phone. |
| `signout_on_unauthorized_client` | no | yes or no | MDD-3 (10 December 2026): yes: a sign-in renewal answered `unauthorized_client` ends the sign-in on the phone, as an expired one does; the app applies it. |
| `private_network` (owner) | no | yes or no | P241 (#225 B71): yes: the app on the key phone asks for a join key (`pn_join`, `private_network/phone.py`) and sends its own requests through the private network; it also needs the phones' values in the site config (`cloud_private_network.phones`) and the narrow key service (`cloud_thinclient_approval`); built ahead and merged off; the owner decides the switch-on date. No: exactly as before. |
| `private_network_roles` | empty | roles that exist | P241: roles whose key phones may join; empty: every person with the app on their key phone. Not in `settings`. |
| `private_network_key_minutes` (owner) | 10 | 1 to 60 | P241: minutes a phone's single-use join key stays valid. Not in `settings`. |
| `private_network_joins_per_day` | 6 | 1 to 48 | P241: join keys a person may get in a day; more is refused `too_many_joins`. Not in `settings`. |
| `thinclient_waiting_minutes` | 30 | 5 to 120 | P234 (owner, 13 December 2026): how long a waiting thin client stays on the admin's page "Thin clients waiting", from its first message; after it the entry has expired (`entry_expired`), and the person restarts the thin client for a new code. The admin. Not in `settings`. |
| `thinclient_tpm_self_approve` | yes | yes or no | P366 (owner, 23 December 2026: "steps 3 and 4 on from day 1"): a thin client whose TPM the admin approved once approves itself after an update, a reinstall, an expired or moved stick or a Secure Boot update, when its TPM proof and start log pass (`private_network/tpm.py`); no: every one waits for the admin, its code ending in the TPM's six characters. The owner. Not in `settings`. |
| `thinclient_tpm_renew` | yes | yes or no | P366 step 4: a proven thin client renews its private-network key at every start, so the person always meets the sign-in screen; no: the key runs out after its days. The owner. Not in `settings`. |
| `support_help_minutes` (owner) | 60 | 5 to 60 | P198, P347 (owner, 26 December 2026): minutes a helper may see a screen; then the view ends and the person may ask again (`support_help/`). Not in `settings`. |
| `support_help_answer_seconds` (owner) | 30 | 10 to 120 | P198, P347 (owner, 26 December 2026): seconds a person has to allow or decline; no answer shows nothing (`support_help/`). Not in `settings`. |
| `support_help_wait_minutes` (owner) | 10 | 1 to 60 | P198, P347 (owner, 26 December 2026): minutes before the person hears that nobody answered (`support_help/`). Not in `settings`. |
| `support_help_admin_minutes` (owner) | 10 | 1 to 60 | Owner, 27 December 2026: minutes before a request for help with work that nobody took also goes to the administrators (`support_help/`). Not in `settings`. |
| `support_help_keep_days` (owner) | 365 | 30 to 3650 | P198, P347 (owner, 26 December 2026): days the record of a request is kept; it holds no picture and no page name (`support_help/`). Not in `settings`. |
| `thinclient_ticket_proof` (owner) | off | off, watch, on | P394: whether a thin client must prove itself (TPM, or without one the key of its approval) before a session's ticket is given (`thinclient_sessions/ticket_proof.py`). Watch: the session's row says what was proven, nobody is refused. On: refused `tc_not_proven`. On only once every thin client runs an image that can. Not in `settings`. |
| `thinclient_key_days` (owner) | 7 | 1 to 30 | P394: how long the signing key of a start that proved its TPM is good; every start and every later proof brings it anew. Not in `settings`. |
| `browser_signin_block` (owner) | no | yes or no | P198 (owner, 27 December 2026): yes: **everybody** signs in on a computer only in our Windows client or on a thin client, and on a phone or tablet only with our phone app; also in Drive, mail and chat, through the sign-in service; a pass of at most 24 hours is the only other way (`portal/browser_block.py`, [guide](../../docs/guides/sign-in.md)). The owner must have signed in through a computer of ours first (`no_windows_client`). Not in `settings`. |
| `browser_apple_phone` (owner) | yes | yes or no | P198 (owner, 27 December 2026): while the switch above is on, members of the Apple group keep the browser on an iPhone or iPad, with their Apple passkey, until the iPhone app is out; no: it ends at once, open sessions too. Not in `settings`. |
| `browser_apple_mac` (owner) | yes | yes or no | The same on a Mac, until the Apple client is out. Not in `settings`. |
| `computer_sign_in` (owner) | no | yes or no | P422: Sign in on a computer with two characters from the phone app; the sign-in service must confirm its rules for it first; no: the QR code as before. |
| `computer_unlock` (owner) | no | yes or no | P422: The same way unlocks a thin client; only while the sign-in with two characters is on; Windows PCs keep Windows' own lock. Not in `settings`. |
| `computer_sign_in_wait_seconds` (owner) | 30 | 10 to 45 | P422: Seconds the phone waits for a computer; from the fingerprint until a computer hears the phone. Not in `settings`. |
| `computer_sign_in_finish_seconds` (owner) | 30 | 10 to 60 | P422: Seconds from the typed code to the end of the sign-in; afterwards it counts as not signed in. Not in `settings`. |
| `computer_sign_in_starts` (owner) | 5 | 2 to 20 | P422: Starts of a person in 10 minutes; one more is refused until the time is over. Not in `settings`. |
| `computer_sign_in_forgive_minutes` (owner) | 2 | 1 to 5 | P422: Minutes in which a sign-in forgives a wrong code; by the same person on the same computer. Not in `settings`. |
| `computer_sign_in_wrong_pc` (owner) | 4 | 2 to 20 | P422: Wrong codes on a computer in 30 days until the phone is asked first; forgiven ones don't count; nobody is stopped. Not in `settings`. |
| `computer_sign_in_wrong_person` (owner) | 2 | 1 to 10 | P422: Wrong codes for a person in 30 days until the phone is asked first; forgiven ones don't count; nobody is stopped. Not in `settings`. |
| `computer_sign_in_answer_seconds` (owner) | 20 | 10 to 30 | P422: Seconds to answer that question on the phone; no answer: not signed in. Not in `settings`. |
| `computer_sign_in_silent_seconds` (owner) | 5 | 3 to 10 | P422: Seconds without a sign of the phone until a code opens nothing; the app's page was left, or it has no network. Not in `settings`. |
| `computer_sign_in_signal` (owner) | -75 | -90 to -50 | P422: Weakest Bluetooth signal a computer takes, in dBm; closer to zero: the phone must be nearer. Not in `settings`. |
| `computer_sign_in_keep_days` (owner) | 90 | 30 to 365 | P422: Days the list of these sign-ins is kept; who, which computer, when, wrong codes, how it ended. Not in `settings`. |
| `outside_days` (owner) | 30 | 1 to 90 | Days an outside reader may read, when nothing else is chosen: an auditor or inspector who reads chosen projects; longer than the most needs a new request. Not in `settings`. |
| `outside_days_most` (owner) | 90 | 1 to 90 | Most days one access for outside readers may last: a request for more is refused; a longer time needs a new yes. Not in `settings`. |
| `outside_session_hours` (owner) | 8 | 1 to 8 | Hours until an outside reader must sign in again: counted from the sign-in, also while they work. Not in `settings`. |
| `outside_idle_minutes` (owner) | 15 | 5 to 60 | Minutes without use until an outside reader on a thin client or in ERP Desktop must sign in again. Not in `settings`. |
| `outside_report_rows` (owner) | 1000 | 50 to 5000 | Most rows an outside reader sees in one report: a longer report is refused as a whole, never cut off. Not in `settings`. |
| `screen_copies_blocked` (owner) | yes | yes or no | P198 (owner, 27 December 2026): yes: in our Windows client other programs get no picture of the window (`thinclient_sessions/desktop_client_api.py`, [guide](../../docs/guides/desktop-client.md)). A change is a settings version and the owner is told by notification and mail. Not in `settings`. |
| `phone_key_only` (owner) | no | yes or no | P198 (owner, 27 December 2026): yes: a sign-in of the phone app without its own key counts as a computer. Look first at how many have none (`portal/browser_block.py` `phones_without_key`, [guide](../../docs/guides/sign-in.md)). Not in `settings`. |
| `signin_person_check` (owner) | on | off, watch, on | P198 (owner, 27 December 2026): compares each session with the person the sign-in service let in (`portal/same_person.py`). On: a session of somebody else ends and the person signs in again; watch: only reported to the administrators, for a test site until its first clean run. Set below on, the owner and the administrators are told. Not in `settings`. |
| `areas_by_top_person` (owner) | no | yes or no | Owner, 27 December 2026: yes: the level "Top management" opens no tasks and rooms by itself; the head, the project manager and the HR Head let people in on the phone (`team_tasks/areas.py`, [guide](../../docs/guides/team-tasks-and-inbox.md)). Not before the owner's phone app has the screen. A sealed record counts, not this field; each change is a line of the Monday report. Not in `settings`. |
| `mailbox_approval` (owner) | watch | off, watch, on | Owner, 26 December 2026 (no administrator opens somebody's mail): on: a mailbox typed in the sign-in service or on the mail server opens only when the HR Head approved it for that person (since 27 December 2026; before: the owner); watch: it opens and the HR Head is told; off: nobody is told of it. The sign-in service gets it signed ([guide](../../docs/guides/content-privacy.md)). Not in `settings`. |
| `mailbox_emergency_hours` (owner) | 24 | 1 to 72 | Owner, 27 December 2026: how long an emergency opens somebody's personal mailbox (`mailbox_access.py`, [guide](../../docs/guides/content-privacy.md)); then it closes by itself, and a longer time needs a new decision with a reason. Not in `settings`. |
| `mailbox_left_days` (owner) | 90 | 14 to 365 | Owner, 27 December 2026: how long the mailbox of somebody who has left stays open for a reader (`mailbox_left.py`, [guide](../../docs/guides/content-privacy.md)). The HR Head is reminded a week before and may extend it with a reason. Not in `settings`. |
| `mailbox_opened_message` | at_once | at_once, over | Owner, 27 December 2026 ("b or c keep it admin configurable item"; it starts as "at once", decided later that day): when a person hears that their mailbox was opened in an emergency (`mailbox_message.py`, [guide](../../docs/guides/content-privacy.md)): when it opens (and again only if it ended earlier), or when it is over. The administrator. Not in `settings`. |
| `mailbox_hold_days` (owner) | 14 | 1 to 90 | Owner, 27 December 2026: only the owner holds that message back, for an investigation; the same number for the message about one personal record (`personal_told.py`); after so many days the owner is asked again. Not in `settings`. |
| `api_key_accounts` (owner) | (empty) | user accounts, one a line | P198: the programs' accounts that may have an API key (`api_keys.py`), made or renewed only by the owner or on the server's command line (`api_key_owner_only`; each new one is told to the owner, `api_key_made`). A key signs in with no passkey and no gate, so a person's, an administrator's and the owner's account can never have one (`api_key_person`); any other account that is not named here is refused too (`api_key_not_named`), when a key is made and when one is used, also an old one, and the owner is told. An account put on the list must be enabled (`user_unknown`). Not in `settings`. |
| `boundary_corner_points` | yes | yes or no | P302 (owner and MD, 19 December 2026): yes: a site's edge (or a new zone) may be recorded by tapping its corners, with a typed distance and direction for a corner nobody can reach. No: the app offers only the walk along the edge and `site_boundary_service.start` with `way=corners` is refused `corner_points_off`. The admin. |
| `boundary_corner_offset_max_m` | 50 | 5 to 100 | P302: the longest typed distance from where one stands to a corner nobody can reach; longer is refused `offset_too_far`. 50 m because the phone compass is good to a few degrees (5 degrees at 50 m is about 4 m sideways). The admin. |
| `boundary_corner_offset_manual_max_m` | 15 | 5 to 30 | P302 (the owner's agent, 19 December 2026): the longest typed distance with a direction picked by hand (eight directions, about 22 degrees either way, so about 6 m sideways at 15 m); a longer one needs the compass, else `offset_too_far`. The admin. |
| `boundary_corner_min_stood` | 3 | 3 to 20 | P302 (the owner's agent and us, #430, 20 December 2026): the fewest corners stood on (tapped "This is a corner") in a corner walk; typed corners do not count; fewer are refused at finish (`too_few_stood`). The admin. |
| `drawn_max_area_m2` | 200000 | 10000 to 500000000 | P298 (owner and MD, 22 December 2026): the largest zone drawn on the map, in m² (20 hectares); a larger drawing is refused `area_too_large`. Never above the site config's `max_area_m2`, which walked zones and circles keep. The admin. Not in `settings`: the phone gets it in `drawn_zones`. A limit that cannot be used switches off drawing only (`drawn_zones` null, `drawing_off`), logged once in 30 days, again after a correction. |
| `test_reports_per_hour` | 6 | 1 to 60 | P331 (owner and the MD, 21 December 2026): reports one phone may send in an hour, refused ones counted too; more wait on the phone (`report_rate_limited`, 429), so a crash loop cannot fill the disk. The kind `error` (P388) is counted apart, by the same number. The admin. Not in `settings`. |
| `test_reports_per_day` | 20 | 1 to 100 | P331: reports one phone may send in a day; more wait on the phone (`report_rate_limited`, 429). The kind `error` (P388) is counted apart, by the same number. The admin. Not in `settings`. |
| `test_reports_kept_per_phone` | 5 | 1 to 10 | P331: reports kept per phone (per person); the oldest is deleted when a new one arrives. The kind `error` (P388) has as many for itself, so a phone can have twice this number. The admin. Not in `settings`. |
| `test_report_store_mb` | 1024 | 100 to 4096 | P331: the largest store of reports on the site; a report that would pass it waits on the phone (`report_store_full`, 429). The admin. Not in `settings`. |
| `phone_report_screens` | yes | yes or no | P331 (the owner's agent, 21 December 2026): no: reports carry only the log, stored screens are deleted and none is served (`screens_off`); the log part is untouched. The owner only; every change is in the version history and a settings version. Not in `settings`. |
| `speed_record` | yes | yes or no | P336, step 1 (owner and the MD, 22 December 2026): phones record the times, sizes and counts of the app's own calls and send them once a day; no: nothing is recorded or taken (`speed_off`), and what a phone has kept is deleted at its next start. The owner only. The phone is told the word that holds for its own person. |
| `speed_record_people_off` | (empty) | user accounts | P336: people whose phones record no speed (their phone is told `speed_record` no); a name newly put on the list must be an enabled account (`user_unknown`). The owner only. Not in `settings`: the list never goes to a phone. |
| `computer_change_minutes` (owner) | 5 | 2 to 10 | P364 (the owner's agent, 22 December 2026): minutes in which a settings change started on the admin's computer can be confirmed on the key phone; after that the QR code is dead (`change_gone`) and a new one is needed. Not in `settings`. |
| `computer_change_keep_days` | 30 | 7 to 90 | P364 (a setting on the owner's agent's word, 22 December 2026; the limits 7 and 90 are the developer's choice): days a change started on a computer that nobody confirmed (run out, cancelled or replaced) is kept, then deleted by the daily job. Saved ones and those stopped with "Not me" stay as the record. The admin. Not in `settings`. |
| `personal_case_minutes` (owner) | 60 | 5 to 60 | Owner, 27 December 2026: minutes one personal record stays open for an administrator; after the HR Head approved it; then it closes by itself (`personal_window.py`). Not in `settings`. |
| `personal_window_days` (owner) | 7 | 1 to 14 | Owner, 27 December 2026: days a window for setting up or migration lasts; unless the owner chooses another number when opening it (`personal_window.py`). Not in `settings`. |
| `personal_window_most_days` (owner) | 14 | 1 to 14 | Owner, 27 December 2026: most days a window for setting up or migration may last; it is never made longer; the owner opens a new one (`personal_window.py`). Not in `settings`. |
| `full_rights_minutes` (owner) | 30 | 10 to 60 | Owner, 27 December 2026: minutes of full rights in the sign-in service after the owner approved them; they end by themselves; the administrator asks again (`full_rights.py`). Not in `settings`. |
| `windows_update_alert_days` | 7 | 3 to 30 | P198 (owner, 24 December 2026: 7 days, a setting of the administrators; the limits 3 and 30 are the developer's choice: below 3 a weekend would raise it, above 30 half of an approval's 60 days are gone): days a Windows PC in use may go without a good update check before the administrators get an alert (`desktop_updates/pcs.py`). Not in `settings`. |
| `update_approval_remind_days` | 15 | 7 to 30 | P198 (the page is the owner's, 26 December 2026; the number and its limits are the developer's choice: 15 days before the 60 end is day 45, when the release procedure approves again; below 7 a holiday is enough to miss it): days before an update's approval ends from which `/admin-updates` asks for it again (`desktop_updates/service.py`). The administrators. Not in `settings`. |
| `problem_remind_minutes` | 60 | 10 to 1440 | Owner, 27 December 2026 (60 minutes, a setting; the limits are the developer's choice: below 10 it comes before anybody looked, above a day it is no reminder): a numbered problem nobody took is told to the administrators again, once (`admin_alerts/problems.py`). Not in `settings`. |
| `fault_keep_days` | 30 | 7 to 90 | The brief for this work, 28 December 2026 (30 days, a setting; the limits are the developer's choice): how long the log of a PC's fault is kept (`fault_logs/service.py`). Not in `settings`. |
| `fault_serious_pcs` | 3 | 2 to 50 | Developer's choice, 28 December 2026: so many PCs with the same fault within an hour (a failed update: a day) are serious, and the administrators get a mail at once. Not in `settings`. |
| `fault_serious_times` | 3 | 2 to 50 | The same, 28 December 2026: so many times one PC's screen may freeze in a day before it is serious. Not in `settings`. |
| `unsaved_form_days` | 7 | 1 to 30 | Owner, 31 December 2026 (7 days; the setting and its limits come from the brief for this work): how long the private copy of an unsaved form is kept (`form_copy/service.py`). The administrators. Not in `settings`. |
| `unsaved_form_person_mb` | 10 | 1 to 100 | Developer's choice, 31 December 2026: so many MB of copies of unsaved forms are kept for one person, so nobody's typing fills the database; the oldest go first, never the newest. The administrators. Not in `settings`. |
| `error_reports_per_hour` | 6 | 1 to 60 | P107, 1 January 2027 (the design of this work): reports a person may send in an hour; one more is refused and waits on the device (`error_reports/service.py`). The administrators. Not in `settings`. |
| `error_reports_per_day` | 20 | 1 to 200 | P107, 1 January 2027 (the design of this work): reports a person may send in a day; one more is refused and waits on the device (`error_reports/service.py`). The administrators. Not in `settings`. |
| `error_report_parts_days` | 14 | 1 to 30 | P107, 1 January 2027 (14 days as for the phone reports): days the picture and the log are kept; the case itself stays longer (`error_reports/service.py`). The administrators. Not in `settings`. |
| `error_report_store_mb` | 1024 | 128 to 10240 | P107, 1 January 2027 (the developer's choice, so nobody fills the disk): MB of all pictures and logs together; when it is full, a case comes without them (`error_reports/service.py`). The administrators. Not in `settings`. |
| `windows_client_name` | ERP Desktop | up to 60 characters, no `<` or `>` | P198 (owner, 26 December 2026: the name on the page comes from a setting): the shown name of the Windows client on `/admin-updates`; give it the same value as `name` in its `config.json`. The administrators. Not in `settings`. |

**The person's mailboxes** (M3, `mail_reach.py`): mailboxes are shared in the present setup (owner, 26 November 2026),
so `bootstrap`'s `mailboxes` are the mailboxes the person reaches on the mail server: the account they sign in as (the
private site config `cloud_mail_logins`, else their own address) and every group account it belongs to, read through
the mail alerts' account-listing login (`cloud_mail_alerts`, P149) and kept for ten minutes. Without it, nobody is
shown a mailbox. Nothing is set by hand in the ERP: access is given on the mail server only.

**The person's chat name** (CH-T2, 10 December 2026): `bootstrap`'s `chat_name` is the User's `custom_chat_name` (made
by the chat module), or null when they have none; the app opens Chat only with one, and null takes chat off the phone. On a
site without the field (no chat) `chat_name` is left out, which changes nothing on the phone (P392).

**The download page** (P143): `/app-download` and `/app-download/app.apk` open without signing in (`app_release.py`);
the release is the file `app-<latest_app_version>.apk` in the site's private folder `app-release/`, offered only
while it matches `latest_app_sha256`. Publishing a release: `docs/sop/app-release.md`.

### Sending while the phone is locked: the send-only token (BG-1b; owner, 6 December 2026)

`send_token.py`. The key phone's app, in its normal signed-in session, asks once for a send-only token
(`send_token_issue`) and keeps it without a fingerprint, so entries finished while offline go out when the network
returns, with the phone locked or the app closed. A request carrying it in the header `X-Unformat-Send-Token`, and no
other sign-in, runs as the person (an `auth_hooks` entry in `presence_hooks.py`, before the presence check) and is
accepted only by `self_check_in` and `self_check_out` (offline only), `face_sync`, `self_correct`, `team_tasks.add`
(only a task for the person themselves), `team_tasks.act` (only `start`, `wait` and `done` on the person's own task),
`phone_heartbeat`, `request_status` (only for those calls) and `send_token_revoke`; everything else, and every verify,
approve and pay, is refused `send_only`. Each late save sent with it (`self_correct`, `self_check_out`, task `add`
and `act`) carries the phone key's signature from when it was saved (`late_signed`, `late_signature`, a prefix per
call, bound to its request ID, its time and its content; BG-S6), checked as the offline check-in's signature. A key phone silent for `send_wake_after_minutes` (default 30) with a live token gets one content-free,
high-priority `send_wake` per silence (BG-S9, `send_token.wake_job`, every 15 minutes; tried again while Google takes
it for none of their phones), so it sends what it holds as
soon as it can. The DocType **Phone Send Token** keeps
only digests (the token, the phone sign-in's browser, the phone key), the person, when it was issued, used and ends,
and why it ended. Its life is `late_save_max_days` at most (no setting of its own) and never past the phone sign-in's
maximum age. It ends at a new one, the app's `send_token_revoke`, the phone app's sign-out (its sign-in is checked at
every use), a disabled user or an Employee no longer Active, a suspended key, the end of every session (a suspension,
an away-today incident, `person_block`), the kill switch, a new phone key, and expiry (an hourly job marks expired
ones). Each issue and end is in the Activity Log (subject `send-token`). The calls: `API.md`, "Sending while the
phone is locked"; the rules: `docs/guides/device-and-presence.md`.

### Phone hardware check (attestation) (P135, in progress)

`custom_hr/attestation.py` checks, on the server, that a phone asking for face data is a genuine Android phone,
locked and running an unmodified system, with our app signed by our key. The app makes a key pair in the phone's
secure hardware (TEE or StrongBox) with a one-time challenge from the server and sends the key's certificate chain;
`verify(chain_der, challenge=, package=, signing_cert_sha256=, now=, revoked=, minimum_security=,
minimum_patch_level=)` returns a `Verdict` (`ok`, a stable `code`, and the device details), and on success the key's
`public_key_der`, which the caller encrypts to. It checks the chain's order, signatures and dates, that it ends at a
pinned Google hardware attestation root (`GOOGLE_ROOTS`, matched by public key, with the source and fetch date in
the code), the revocation list, that only the key's own certificate carries the key description, the challenge
(constant-time), the security level (TrustedEnvironment or StrongBox; Software fails), a locked bootloader and
Verified boot (both from the hardware-enforced list), the app's package and signing certificate digest, and
optionally the OS patch level (YYYYMM). Every failure code is listed at the top of the module.
`revocation_serials(status_json)` reads Google's status list (https://android.googleapis.com/attestation/status);
fetching it, keeping the challenge one-time and choosing the package, digests and minimum levels are the caller's.
Pure Python on `cryptography` (already a Frappe dependency); no Frappe imports. Attestation versions 3 (Keymaster
4, Android 9) to 400 (KeyMint 4); older versions are refused. Not yet wired into the face functions.

### The owner and the administrators (P398; owner, 25 December 2026)

- **The owner** is a sealed record the system keeps itself (`ownership.py`, record **Owner Record**, one encrypted text
  no role has a right on, with a copy in the sign-in registry): the ERP user and the verified sign-in subject. An
  administrator names the owner once, the owner confirms on their own key phone with a master password, and only the
  owner passes it on. The site config `custom_hr_owners` counts while the record names nobody; afterwards it is the
  server's last resort (`bench --site <site> execute erpnext_drive_integrations.custom_hr.ownership.take_from_server`).
- **An administrator** is a person with System Manager (`administrators.py`). Only the owner adds or removes one, on the
  phone; administrators are equal and may step down; the owner becomes the administrator when the last one who can act
  goes. Every other way inside Frappe is refused on the server (`owner_hooks.py`, always registered).
- **The emergency pause:** one administrator stops another at once (never the owner); only the owner lifts it. A paused
  account is refused at every request, whatever it is signed in with.
- **Heads of departments, the HR Head and administrators** (`installed.py`, 27 December 2026) are installed by the owner, before the handover by the first
  administrator; the new owner confirms the list once; an administrator is never the HR Head. No settings.
- **Getting ownership back** (`owner_recovery.py`, kept for now only): on a new phone after the owner's own live face
  check, by the old phone, the master password, a code to a recovery email outside our own domains, or 3 of 4 of the
  other administrators; the last three after 24 hours (the password too since 26 December 2026) in which the old phone or any administrator stops it. What the old
  phone accepted is stopped by the owner alone. Nobody refuses or undoes the owner's re-key, and
  the day's numbers per person (requests, face checks) do not hold for it, so nobody uses them up. The last ten stops
  are kept with who made them and shown to the owner and the administrators. It never changes who the owner is.
- **The server itself** is a bench command only. No flag makes a request or a background job count as one, also not the
  one Frappe's setup wizard sets; the wizard runs on a new site only. An OAuth client that asks nobody, and any change
  of one, are made on the server; nobody sees another person's token, and no query of the System Console or a report
  reads the tables of sessions and tokens. The owner's employee record and saved face are not renamed or merged.
- **Setting up a new site, in this order:** (1) install the site and the apps; (2) run Frappe's setup wizard as the
  built-in Administrator, which makes the first administrator and, once, signs in as that account; (3) only then
  `operations/bootstrap.py configure`, which turns `cloud_sso_enforced` on and makes the profile's administrator; (4) that
  person signs in with their key phone and names the owner. After step 3 the wizard is refused in the browser: with
  single sign-on enforced no sign-in without the sign-in service is accepted, and a site with an administrator is in use.
- **Backups never leave by the web:** every name under `/backups` answers `server_only`: the database (it holds usable
  sessions and tokens), the site config and, since 26 December 2026, the archives of files (all private files at once), for everybody, also from a mailed
  link; so do the host's backup links of Frappe's Cloud Settings. `bench backup`, Frappe's nightly backup and our own job
  (`integrations/backup/backup.py`, a dump from the database container) are untouched. Insights' own database connections
  refuse a query on the tables of sessions, tokens and passwords (`InsightsSource`), and no record type is called
  `Sessions`, which would list that table. A copy Insights imported into its data store earlier stays until it is deleted.
- **Fixed in the code, no setting** (security floors): master password 16 to 200 characters with a capital, a small
  letter, a number and a sign, not a common one (zxcvbn, which Frappe brings) and without the person's or company's
  name; 5 tries, then 1 hour; code 8 digits, 15 minutes, 5 tries, 5 a day; 24 hours; vote 3 of 4 rounded up; face check
  not older than 60 minutes; a naming ends after 7 days.
- **A record that cannot be read** (damaged, or sealed with another key) is never "no record yet": every call of an
  administrator and every step about ownership answers `owner_record_unreadable`, nobody is the owner, and only the
  server repairs it: name the owner in the site config, then `take_from_server`. Everybody else works on. A damaged row
  beside a good copy (or the other way round) goes on with the good one and raises an alert. A site that never had a
  record works as before.
- **After a refresh of the test site** the restored record is production's, sealed with production's key. The
  refresh's quarantine step drops it (`after_test_refresh`): the owner is the one of the test site's own config, else
  nobody until one is named; the administrators are the restored holders of the role; pauses, the master password and
  the recovery email of production, and the test site's own from before, are gone.
- **After a repair on the server** (a restored database, roles changed by SQL):
  `bench --site <site> execute erpnext_drive_integrations.custom_hr.ownership.accept_on_server` takes the administrators
  as they are.

### Site boundary (P177)

A site may carry a walked boundary (see `site_boundary.py`, the guide `docs/guides/site-boundary.md`). Adding
points with `seq` is safe to repeat, and `start` names the person's own open recording so a stopped walk resumes
(NP-1, NP-2; `site_boundary_service.py`, API.md "Site boundary"). Nothing stays stuck: an idle recording ends by
itself, the admin and the HR Head cancel anyone's, and an invitation is used up only by an accepted recording. Settings in
the site config `custom_hr_boundary`, each with its default and allowed range (a value outside it is refused):

| Setting | Default | Range | Meaning |
|---|---|---|---|
| `point_accuracy_m` | 20 | 3–50 | a walked point less accurate than this is refused |
| `margin_m` | 25 | 0–200 | metres outside the edge still counted as inside |
| `min_area_m2` | 100 | 10–1,000,000 | smaller is refused |
| `max_area_m2` | 50,000,000 | 10,000–500,000,000 | larger is refused |
| `max_points` | 500 | 3–2000 | points per boundary |
| `token_hours` | 24 | 1–72 | how long an invitation lasts |
| `lock_hours` | 24 | 0–168 | after a change, only the admin may change it again within this time |
| `idle_hours` | 24 | 6–168 | an open recording with no new point this long ends by itself (NP-2) |
| `tries_per_invitation` | 5 | 1–20 | recordings one invitation may start; the next start is refused (`too_many_tries`) |
| `max_zones` | 20 | 1–100 | zones of one site, proposed and approved (P215) |

**Zones (P215, `site_zones.py`).** A site may have several zones (walked polygons or circles); a check-in inside any
approved zone is inside, and the walked boundary counts as one. Three settings per site, on the Field Site (the admin
changes them in the site form or from the phone with `zone_settings`):

| Setting | Default | Values | Meaning |
|---|---|---|---|
| `zone_approver` | `project_manager` | `project_manager`, `admin` | who approves a new zone outline; the admin may always decide, and a zone proposed by someone who may approve it is approved at once when the proposal meets the key-phone rule (key phone, reason, guard; P172), else it waits. Deciding, retiring and `zone_settings` follow the same rule (`phone_only`, `reason_needed`), recorded in the Activity Log |
| `outside_zones` | `refuse` for a site saved before P215 (no value), `review` for a new site | `review`, `refuse` | an own check-in, a correction or a team mark outside every zone: kept and marked for the approver's review (approved one by one, never in a batch), or refused `outside_fence`; the admin switches an existing site (the owner to confirm) |
| `zone_max_distance_km` | 30 | 1–200 | how far a new zone's centre may lie from the site's point (`zone_too_far`) |
| `drawn_needs_site_confirm` (P298) | on (`1`; also for a site saved before P298) | `1`, `0` | a zone drawn on the map counts for attendance only once confirmed on site (a corner walk, or a check-in inside it by its drawer or a project manager); off: it counts once approved |

**Site map (P298).** One PMTiles map file per site for drawing a zone on the map (`site_map.py`; API.md "Site map"),
made by `tools/site_map/make_site_map.py` (README there) and sent with an upload token. Site config
`custom_hr_site_map`: `upload_token_sha256` (no default: without it nothing can be uploaded; only the token's SHA-256
is kept, never the token) and `max_mb` (default 25, 1–256, the largest file taken; 25 is Frappe's own limit too: API.md "Site map"). Tests: `tests/test_site_map.py`,
`tests/test_site_map_maker.py` (offline, no network).

### Site entry and exit times for a missed check-in (P288; owner, 17 December 2026)

The key phone of a person who checks themselves in records only when it enters or leaves the fence of one of the
person's own sites, inside the shift and `fence_shift_margin_minutes`, while the owner's `fence_times` is yes
(`fence_times.py`, rules in `fence_rules.py`; doctype **Field Fence Event**: person, site, entered or left, time,
accuracy, arrival, request ID; no position). Kept `fence_keep_days` (default 45, at most 90), then deleted daily
(`fence_times.purge`). The person claims a missed check-in with `fence_claim` (a draft Attendance Request with a
reason); HR and the person's approver read that day's times with `fence_day` while it waits. Only the System Manager
reads the doctype on the Desk. Calls: API.md "Site entry and exit times"; guide `docs/guides/fence-times.md`.

## Tests

- `tests/test_app_passwords.py` (offline: `app_passwords.py`, the alert for a new app password and the daily check; guide `docs/guides/app-passwords.md`)
- `tests/test_content_guard.py` (offline: `content_guard.py`, who may open which mailbox; guide `docs/guides/content-privacy.md`, with its calls and settings)
- `tests/test_installed.py` (offline, P398: who installs whom, the owner's list, the two roles, the heads).
- `tests/test_owner_and_administrators.py`, `tests/test_owner_recovery.py` (offline, P398: the sealed record, naming and
  passing on, administrators, the pause, two people at the same moment, every way round, getting ownership back)
- `tests/test_custom_hr_fence_times.py` (offline: P288 fence times: kept only from the key phone, own site, in the shift; once per request ID; deleted after the keep days; who reads a day; the missed check-in claim)
- `tests/test_site_boundary_walk.py` (offline: the boundary walk's `seq` on `add_points` and `start`'s open session)
- `tests/test_send_token.py` (offline: the send-only token: who may have one, what it is accepted by, what ends it,
  never kept in plain text)
- `tests/test_custom_hr.py` (offline)
- `tests/test_custom_hr_face.py` (offline: face matching rules, consent, engine slot, stored records)
- `tests/test_custom_hr_face_queue.py` (offline: who the queue acts for, who decides, photographs, the web screen)
- `tests/test_custom_hr_face_switch.py` (offline: there is no face switch any more; every face call is mapped; the trial page is the test deployment's only)
- `tests/test_custom_hr_face_enrolers.py` (offline: who may enrol or remove a face: removing is HR's and the admin's
  only; nobody registers their own face)
- `tests/test_custom_hr_roles_and_moves.py` (offline: who moves workers, the face queue's suggestion, a project
  manager's own check-in away from the site, the admin role, one person per place at a site)
- `tests/test_own_check_in.py` (offline: the person's own check-in)
- `tests/test_work_from_home.py` (offline, P174: the leave application's work-from-home rules, who decides, never a
  supervisor, the away check-in, a supervisor's leave-day flag; the services run for real on a faked Frappe)
- `tests/test_native_bootstrap.py` (offline, `bootstrap` run for real on a fake Frappe: one-shift sites, 403 for an
  account without access, `team_photo_required`, GET for the reading calls; P134)
- `tests/test_custom_hr_exception.py` (offline, P156: Return refused, a rejection without a reason, one exception
  per rejected entry and none on a repeat, alert texts without names, review roles, closing rules, the settings'
  ranges, reminders; the services run for real on a faked Frappe)
- `tests/test_app_screens.py` (offline: Approve and Reject only, the engineer's site setting, `chosen_by`, the second registration, the
  agreement, `bootstrap`'s per-site fields)
- `tests/test_mobile_contract.py` (offline: the version handshake; fails when a mobile-facing function or field
  changes without the fingerprint)
- `tests/test_request_ids.py` (offline: a save sent twice is carried out once; an ID shows nobody what someone else
  did; a decision is made on the revision the person saw)
- `erpnext_drive_integrations/custom_hr/face_queue_integration_tests.py` (needs a live test site; rollback only)
- `tests/test_custom_hr_face_engine.py` (model pins and fetch; the live engine part runs in the ERP image)
- `tests/test_attestation.py` (offline: synthetic chains under a test root reach every failure code; a real chain
  from Google's sample library, `tests/attestation/`, Apache-2.0, checks the pinned roots and the reader)
- `tests/test_custom_hr_face_offline.py` (offline, P135: the settings and their ranges, failed attempts and
  re-registration, the picked-name table, the re-check of synced captures, the self-update, the supervisor review,
  deletion for two reasons, refusal codes, the download format with RSA and EC keys, key purposes)
- `tests/test_custom_hr_face_sync_mock.py` (offline, P135 with P136: a synced capture with a made-up location is
  refused, noted once and counted nowhere; the sync runs for real on a faked Frappe)
- `tests/test_custom_hr_face_review.py` (offline, P135: one test or more per point of the independent review of
  #218, each failing without its fix; the services run for real on a faked Frappe)
- `tests/test_custom_hr_face_addon.py` (offline, P135: the phone's alignment points, one match line in every answer,
  the add-on pinned from its publishers and the fetch tool)
- `tests/test_custom_hr_face_rules.py` (offline, P155: field attendance fully by face; the services run for real on a
  faked Frappe: the settings, the site switches, the team-mark rules online and synced, the picked name as part of
  the allowance, the phone without a sync, the hand-mark photo check, the approval, the supervisor review, the own
  check-in face)
- `erpnext_drive_integrations/custom_hr/test_checkout.py`
- `erpnext_drive_integrations/custom_hr/integration_tests.py` (needs a live test site)
- `erpnext_drive_integrations/custom_hr/real_database_integration_tests.py` (needs a marked test site; two approvers
  at the same moment, a supervisor's mark sent twice, a blocked person end to end, a call the database undid, HR's suspension while a pause
  is lifted: this last one also runs in `.github/workflows/new-site.yml`). It commits
  made-up rows and deletes them at its end, also after a failure; what a killed run left goes at the start of the next one.
  One run at a time; no notice, mail or push of the run leaves it:
  `bench --site <site> execute erpnext_drive_integrations.custom_hr.real_database_integration_tests.run --kwargs '{"site": "<site>"}'`

The four live runs refuse any site that is not a marked test copy (`CLOUD_DEPLOYMENT_TIER=test` and `cloud_test_copy`).

Run all suites offline with `python tools/run_unit_tests.py` in the matching ERP Python environment.

## Licenses

- ERPNext — GPL-3.0 — https://github.com/frappe/erpnext
- Frappe HR — GPL-3.0 — https://github.com/frappe/hrms
- OpenCV — Apache-2.0 — https://github.com/opencv/opencv
- OpenCV Zoo YuNet model (MIT) — https://github.com/opencv/opencv_zoo
- AuraFace v1 recognition model (Apache-2.0) — https://huggingface.co/fal/AuraFace-v1
- MiniFASNet V2 and V1SE (Silent-Face weights, Apache-2.0) as ONNX — https://github.com/yakhyo/face-anti-spoofing
  (licence files copied with the models into `/opt/face-models`)
- ControlFace10K synthetic faces (CC BY 4.0, by HuMInGameLab), as numbers in the test crowd —
  https://huggingface.co/datasets/HuMInGameLab/ControlFace10K (also strangers.bin in the phone add-on, built by us)
- The phone add-on, served to field attendance phones (pinned in deployment/face-models.json, not in this repository):
  MediaPipe Face Landmarker (Apache-2.0) — https://github.com/google-ai-edge/mediapipe; Kokoro-82M as ONNX (Apache-2.0)
  — https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX; misaki (Apache-2.0) — https://github.com/hexgrad/misaki;
  ICT FaceKit (MIT), the source of ict468.bin — https://github.com/USC-ICT/ICT-FaceKit
- Android key attestation sample library (Apache-2.0), one certificate chain as a test fixture —
  https://github.com/google/android-key-attestation

Upstream licenses are as published by each project; verify them at the pinned version before redistributing (LICENSES.md). This module's own code: AGPL-3.0-or-later (`LICENSE`; owner, 19 November 2026).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).
