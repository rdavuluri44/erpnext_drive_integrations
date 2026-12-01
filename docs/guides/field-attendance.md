# Field attendance: teams, faces, approval

Every decision behind field attendance, from setting up a project to approving a day, in the six-part layout of
the workflow guides ("Every decision written down", owner, 1 December 2026; P162). The steps a person does by hand
are in the SOPs named in part 6; this guide says why each rule is there and where the code keeps it.

## 1. What it is for, and who uses it

Official HR attendance, and so pay, for workers at project sites, recorded by face so that "manual errors or lapses
can be minimized", with "a small allowance ... to avoid workers suffering from a genuine issues" (owner,
1 December 2026). Roles (owner, 1 December 2026; P159); no other roles exist:

| Role | In the system | Does | Never |
|:--|:--|:--|:--|
| Admin | System Manager (the user Administrator approves nothing) | sets up sites, members, settings, the approval screen | approves attendance, confirms faces, confirms a project manager's away check-in |
| HR Head | HR Manager, every project | approves team requests (per the screen), confirms a project manager's away check-in, removes and lifts phones | marks attendance |
| HR Exec | HR User named "HR Exec" on a site's member list, that project only | asks for teams and team changes, registers faces, may mark a few support employees | approves; registers their own face |
| Project manager | the site's Approver member | approves or rejects attendance, decides the face queue, confirms every face registration, reviews exceptions | marks anyone, registers or removes faces, moves workers, at any site |
| Engineer | Verifier member | marks their team (may lead one), checks supervisors' marks where the site asks | checks their own marks |
| Supervisor | Supervisor member, per department | marks their team and their department's other workers (flagged) | marks another department |
| Worker | Employee in an approved team | stands in front of the phone | — |

## 2. Setting it up from scratch

Follow [field project setup](../sop/field-project-setup.md) in order. In short:

1. One **Field Site** per project (one geofence per project for this deployment; owner, 1 December 2026), with its
   shifts, fence and settings (part 5).
2. Its **members**: the project manager, supervisors and engineers (one row per department they mark for), the HR
   Exec. The site refuses one person as project manager and supervisor, engineer or HR Exec (`pm_also_marks`) and
   anyone adding themselves (`self_added`).
3. **Field Approval Settings** (the approval screen) and **Field Face Settings**: check the defaults.
4. Every worker: an **Employee** with their **Department**, then a **first team** asked for by the HR Exec and
   approved, then a **face** registered by the HR Exec and confirmed by the project manager. There is no attendance
   system before this, so the first registration day is day one (owner, 1 December 2026).
5. Every person who marks: a **field attendance phone** ([field phones](../sop/field-phones.md)).
6. Release checks before going live: `service.sites_with_project_managers_who_mark`,
   `service.project_managers_who_mark_anywhere`, `service.teams_outside_departments` (all read-only).

## 3. The workflow

1. **Each shift**, supervisors and engineers mark their team by face, online or offline
   ([team capture](../sop/team-capture.md)); staff check themselves in ([own check-in](../sop/own-check-in.md)).
2. The phone syncs; the **server checks every face again**. Agreed marks are recorded in the marker's name; doubtful
   ones go to the project manager's **face queue**.
3. Where the site asks for it, the **engineer** verifies or flags each supervisor's entry.
4. The **project manager** approves or rejects each entry ([attendance approval](../sop/attendance-approval.md));
   an approval creates the HR attendance. A rejection is final and opens an **attendance exception**
   ([exception review](../sop/attendance-exception-review.md)).
5. **Teams** change only by request and approval ([teams](../sop/field-teams.md)); **faces** are registered and
   re-registered by the HR Exec and confirmed by the project manager; a face goes only when the employee is set to
   Left ([leavers](../sop/leaver-offboarding.md)).

## 4. The rules (logic)

**Who does what**
- **The approving authority never transacts**, across the whole organisation (owner, 1 December 2026: "Project
  Manager as an approving authority can never do transactional operations such as enrolling and removing").
- **A project manager anywhere is one everywhere** (owner, 1 December 2026, G1): marks nobody, registers no face, gets
  no face files, at any site (`not_allowed`).
- **Attendance is the project manager's alone, in the code** (owner, 1 December 2026: "PM runs the project and HR Head
  is not"); only the delegation matrix (P110) may change it.
- **Nobody approves their own request or entry; nobody registers their own face** (owner and management,
  1 December 2026).
- **Two levels of HR** (owner, 1 December 2026): HR Head (HR Manager, every project) and HR Exec (HR User, one
  project). ~~"Field Attendance Manager"~~ retired the same day: "dont make up your own things"; its rights went to
  the admin.

**Teams**
- **Teams by department** (owner, 1 December 2026). A supervisor or engineer marks their own team and, flagged, another
  team's worker of their department; never another department (`other_department`). Such a mark is a face mark, not a
  hand mark ("its not even a real hand mark").
- **Nobody moves workers; a team is a request** by the HR Exec, approved per the screen, never by the requester
  (owner, 1 December 2026). ~~HR or the admin move workers directly~~ (the same morning), ~~the supervisor's own
  "move for this shift"~~: both replaced.
- **An engineer may lead a team** (owner, 1 December 2026); its marks go straight to the project manager.
- **A department follows the team** (review of P159, 1 December 2026): a department change goes with a team change.

**Marking by face**
- **Face attendance is always on** (owner, 1 December 2026, after the legal opinion: "Face is always on, and a
  company-wide failure is handled by a code fix and a new release"). ~~The server-wide switch~~ (27 November 2026) and
  ~~the per-site switch "Face attendance at this site"~~ (1 December 2026, morning) are gone. The only face setting an
  admin switches is **Face check at own check-in**.
- **No mark without a confirmed face** (owner, 1 December 2026): hand marking is only for registered workers.
- **Hand marking only after N failed checks in a row of one capture session** (owner, 1 December 2026; "in a row" per
  session settled the same day), with a photo compared afterwards, always approved by the project manager; a picked
  name counts as a hand mark; every pick counts as a failed attempt, a match included (owner, 1 December 2026).
- **The weekly watch** (owner, 1 December 2026): 3 hand marks of a worker in a rolling 7 days open re-registration;
  10 % of a supervisor's marks by hand put them on review (an exception, P156). "A week" is a rolling 7 days.
- **The hourly limit never opens hand marking** (owner, 1 December 2026).
- **A phone not synced for 2 days marks nobody** (owner, 1 December 2026; default 2 "a site without signal needs a
  day of slack", range 1 to 3; ~~3, 1 to 14~~).
- **Offline, the phone recognises and the server checks again** (management, confirmed by the owner, 30 November
  2026: "most sites have no signal"); one match line, **0.45**, for phone and server (owner, 1 December 2026: "use
  0.45 for both"); captures older than a day are never recorded alone.
- **A mark by face is the server's word** (1 December 2026): an online "matched" mark must name the server's own
  match (`match_not_confirmed`).
- **A made-up location is refused** for team marks as for one's own check-in (owner, 30 November 2026; P136).
- **Marks of someone removed since** reach the project manager, marked (owner, 1 December 2026, G4).
- **The face engine:** AuraFace with MiniFASNet (owner and management, 29 November 2026; ~~SFace~~, 26 November),
  accepted with a recorded exception to "actively maintained" (owner, 30 November 2026), to be reviewed before real
  production use or by 28 February 2027. Live-person step on the phone, a site setting (owner, 30 November 2026).

**Faces**
- **Registered by the HR Exec, confirmed by the project manager only** (owner, 1 December 2026: "Registering or
  re-registering a face => HR Exec => pm ONLY"), every kind, the first included (P156: a worker starts work only
  after the confirmation). ~~The worker's own supervisor or engineer registers~~ (27 November 2026), ~~an HR manager
  confirms second registrations~~ (30 November 2026): replaced.
- **No face is removed by hand** (owner, 1 December 2026: "It happens only upon resignation or termination"): it goes
  by itself when the employee is set to Left; re-registration replaces the old face. ~~Removal for "wrong face" by HR
  or the admin~~ (the same morning): replaced. No withdrawal by the worker: face attendance is part of the
  employment contract (management, 30 November 2026).
- **Templates encrypted on the server, readable by no role** (owner, 26 November 2026); a phone holds only its own
  sites' faces, sealed to its attested key (owner, 1 December 2026).
- **One person, one employee**: a face that matches another employee is refused; a genuine look-alike is registered
  with a reason (owner, 30 November 2026).
- **After a face-model upgrade**, a re-registration is used at once only when the server confirms the same person
  (owner, 1 December 2026).

**Approval and exceptions**
- **A rejection is final** (owner, 30 November 2026), **needs no reason** (owner, 1 December 2026; ~~a reason on every
  reject~~), and **opens an attendance exception** (owner, 1 December 2026; P156).
- **No sending back** anywhere (owner, 1 December 2026; ~~the site setting `return_for_correction`~~); the engineer
  verifies or flags (`Flag` with a remark), never returns.
- **The engineer's check is a site setting**, off by default (owner, 30 November 2026); nobody checks their own marks.
- **The face queue**: the project manager approves only the server's suggestion or rejects (owner, 1 December 2026).
- **A rejected day is not counted**; HR records a corrected day in HR's own screen while the exception is open
  (owner, 1 December 2026).
- **The approval screen** (owner, 1 December 2026): team setup, team change, a project manager's away check-in, the
  supervisor review; project manager, HR Head or either; never "none", never one's own, every change logged
  ("PERFECT").

**Own check-in**
- **One attendance path; every attendance approved** (owner, 22 November 2026); a site may need no approval (head
  office).
- **The server picks the shift; a selfie per site; no location accepted and marked; a made-up location refused**
  (owner, 29 November 2026). ~~The fingerprint instead of the selfie~~ (26 November 2026) waits for P82.
- **A project manager's own check-in** inside the fence needs no approval (owner, 25 November 2026); outside the
  fence, or without a location, it is accepted and the HR Head confirms it (owner, 1 December 2026), the check-out too.

- **The live-check model files are built by us** (owner, 1 December 2026, decision 14): our own rebuild of
  MiniFASNet V2 and V1SE, with our checksums, listed in the phone add-on as "built by us"; a rebuild follows
  `docs/sop/face-model-files-built-by-us.md`. The build tools' advisories are accepted for that offline build only
  (decision 18).
- **The server's re-check of a synced capture runs in the background** (P158 6(b)): the capture waits as `Checking`
  and is decided by the rules in force when it was taken; after the set tries it goes to the project manager, who
  can only reject it (`server_check_failed`), and the admin is alerted.

## 5. In the code

- **Module:** `erpnext_drive_integrations/custom_hr/` (`api.py`, `service.py`, `domain.py`, `access.py`,
  `approval_rules.py`, `teams.py`, `face_service.py`, `face_offline.py`, `face_sync.py`, `face_queue.py`,
  `face_phone.py`, `attendance_exception.py`, `exception_rules.py`, `face_settings.py`, `guards.py`). Every call, its
  answer and its codes: `custom_hr/API.md`; the module's settings: `custom_hr/README.md`.
- **Records:** Field Site (and Member), Field Worker Assignment, Field Team Request, Field Assignment Event, Field
  Attendance Entry, Field Face Enrolment, Biometric Consent, Field Face Capture, Field Face Attempt, Field Face Phone,
  Field Face Change, Field Face Reregistration, Blocked Face, Field Attendance Exception, App Request.
- **Calls:** own attendance `self_check_in`, `self_correct`, `self_check_out`, `my_attendance`; team `team`,
  `save_capture`, `submit`, `my_records`, `entry`, `entry_photo`; engineer `verifications`, `verify`; project manager
  `approvals`, `review`, `review_many`; HR `hr_confirmations`, `hr_confirm`; teams `team_request`, `team_requests`,
  `team_request_decide`, `approval_settings`; exceptions `attendance_exceptions`, `attendance_exception_detail`,
  `attendance_exception_review`; faces `face_enrol`, `face_identify`, `face_people`, `face_registrations_pending`,
  `face_registration_decide`, `face_agreement`, `face_capture`, `face_queue_pending`, `face_queue_resolve`,
  `face_queue_reject`; phones in [the phone app guide](phone-app.md).
- **Refusal codes** (the full tables are API.md's "How a call refuses" and "Face refusal codes"): `not_allowed`,
  `own_record`, `own_request`, `no_team`, `other_department`, `already_marked`, `shift_moves_off`, `pm_also_marks`,
  `self_added`, `face_not_registered`, `face_needed`, `mark_by_hand_not_open`, `match_not_confirmed`,
  `phone_sync_too_old`, `own_face_not_matched`, `no_suggestion`, `not_suggested`, `worker_has_no_site`,
  `no_manual_removal`, `return_off`, `mock_location`, `outside_fence`, `location_inaccurate`, `location_old`,
  `already_checked_in`, `rejected_final`, `changed`, `version_needed`, `request_id_used`, `in_progress`, `engine_off`,
  `limit_reached`.

**Settings** (each with its default and range, checked on save, changes logged):

| Where | Setting | Default | Range |
|:--|:--|:--|:--|
| Field Site | Attendance needs approval | on | on, off |
| Field Site | Own check-in without a selfie | off | on, off |
| Field Site | A worker marked present needs a photograph | on | on, off |
| Field Site | Live-person step required for faces | off | on, off |
| Field Site | Face check at own check-in | Not required | Not required, Required |
| Field Site | Engineer checks attendance before the project manager | off | on, off |
| Field Approval Settings | team setup / team change / away check-in / supervisor review approver | Either / Either / HR Head / Either | Project manager, HR Head, Either |
| Field Attendance Exception Settings | `reminder_days` | 3 | 1 to 14 |
| Field Face Settings | `match_line` (owner) | 0.45 | 0.38 to 0.70 |
| Field Face Settings | `match_margin` (owner) | 0.05 | 0.02 to 0.20 |
| Field Face Settings | `resembles_floor` (owner) | 0.30 | 0.20 to 0.40, below the line |
| Field Face Settings | `adaptive_templates` (owner) | 3 | 0 to 10 |
| Field Face Settings | `reregistration_attempts`, `_days`, `_min_hours` | 3, 7, 1 | 2 to 10, 1 to 30, 0 to 48 |
| Field Face Settings | `attempt_window_minutes` | 10 | 1 to 120 |
| Field Face Settings | `picks_before_block` | 5 | 1 to 20 |
| Field Face Settings | `failed_checks_mark_by_hand` | 5 | 1 to 5 |
| Field Face Settings | `hand_marks_before_reregistration` | 3 | 3 to 5 |
| Field Face Settings | `hand_mark_review_percent` | 10 | 5 to 15 |
| Field Face Settings | `days_without_sync_stop` (owner) | 2 | 1 to 3 |
| Field Face Settings | `days_without_contact_wipe` (owner) | 7 | 1 to 30, not fewer than the above |
| Field Face Settings | `attestation_list_max_days` (owner) | 3 | 1 to 14 |
| Field Face Settings | `identify_per_hour`, `capture_per_hour`, `enrol_per_hour` | 120, 120, 40 | 10 to 600, 10 to 600, 5 to 200 |

## 6. SOPs and related guides

- SOPs: [field project setup](../sop/field-project-setup.md), [field roles](../sop/field-roles.md),
  [teams](../sop/field-teams.md), [team capture](../sop/team-capture.md), [own check-in](../sop/own-check-in.md),
  [attendance approval](../sop/attendance-approval.md), [exception review](../sop/attendance-exception-review.md),
  [face registration and consent](../sop/field-face-enrolment-and-consent.md) (the developer's, being rewritten on
  #212), [face attendance agreement](../sop/face-attendance-agreement.md),
  [onboarding](../sop/onboarding-identity-and-biometrics.md), [leavers](../sop/leaver-offboarding.md),
  [field phones](../sop/field-phones.md).
- Guide: [the phone app](phone-app.md).
- Work items: P95, P122, P125, P135, P136, P155, P156, P157, P158, P159, P110 (delegation, waiting for the owner's
  matrix).
