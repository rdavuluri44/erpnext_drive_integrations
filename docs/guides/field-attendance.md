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
| HR Head | HR Manager, every project | approves team requests (per the screen), confirms a project manager's away check-in, removes and lifts phones; P290's one narrow exception to "only the project manager confirms faces" (P159): confirms or rejects the first face of a site's **only** project manager, checked in, on the key phone, signed | marks attendance; confirms any other face |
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
7. **Once, only for the first deploy that brings the 22 December 2026 change** (P325 follow-up; a new site skips
   this): before that deploy, on the version still running, settle the draft Attendance records that nobody can submit
   after it. The two read-only queries below, for `bench --site <site> mariadb`, list them:
   - The day was worked: HR **submits** the draft, never one who marked or verified that worker that day (the version
     still running does not check who submits, so HR checks it).
   - The day is already paid (`payroll_done`: a submitted salary slip covers it): the submit is refused. HR discards
     the draft, and the pay is put right in the next payroll.
   - The worker was on leave (an **On Leave** draft without an approved leave application): HR discards the draft; the
     leave is applied for and approved in Frappe HR, which makes the day's attendance itself.
   - Any other draft: HR discards it (Frappe's **Discard**; a linked draft cannot be deleted).

   Then both lists are empty. On a version without `closed_at_reject` (before P316) leave out the last `OR (...)` of
   the second query.

   ```sql
   -- drafts linked to a closed problem
   SELECT a.name, a.employee, a.attendance_date, e.name AS problem
   FROM `tabField Attendance Exception` e JOIN `tabAttendance` a ON a.name = e.attendance_record
   WHERE e.state = 'Closed' AND a.docstatus = 0;

   -- drafts of field workers with no problem HR may still record (Frappe HR's own leave days left out)
   SELECT a.name, a.employee, a.attendance_date
   FROM `tabAttendance` a JOIN `tabEmployee` w ON w.name = a.employee
   WHERE a.docstatus = 0 AND IFNULL(a.custom_field_entry, '') = ''
     AND (w.custom_field_attendance_required = 1
          OR EXISTS (SELECT 1 FROM `tabField Worker Assignment` t WHERE t.employee = a.employee))
     AND NOT (IFNULL(a.leave_type, '') <> '' AND a.status IN ('On Leave', 'Half Day')
          AND EXISTS (SELECT 1 FROM `tabLeave Application` l WHERE l.employee = a.employee AND l.docstatus = 1
                      AND l.status = 'Approved' AND a.attendance_date BETWEEN l.from_date AND l.to_date
                      AND (a.status = 'Half Day' OR IFNULL(l.half_day, 0) = 0 OR l.half_day_date IS NULL
                           OR l.half_day_date <> a.attendance_date)))
     AND NOT EXISTS (SELECT 1 FROM `tabField Attendance Exception` e WHERE e.kind = 'Rejection'
          AND e.employee = a.employee AND e.attendance_date = a.attendance_date
          AND (e.state <> 'Closed' OR (e.closed_at_reject = 1 AND e.cause = 'Supervisor')));
   ```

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

### Nobody under 18 (P421)

Decided by the owner on 31 December 2026: nobody under 18 is registered, gets a face or is approved. SOP: [nobody under 18](../sop/nobody-under-18.md).

| Where | Under 18 (`under_18`) | No date of birth (`birth_date_missing`) |
|:--|:--|:--|
| The employee record: a new one in any status, an import, a changed date of birth, back to Active from any other status | refused | refused |
| A face: adding, adding again, asking for a new one; confirming one that waits | refused | refused |
| Approval: the phone sign-up (identity check, approval, the first administrator's way on the server), the first team, joining a site's member list | refused | refused |

- **18 is reached on the 18th birthday;** who was born on 29 February is 18 on 1 March. The server's day in the site's time zone counts, the day of the action,
  never the phone's day or the joining date. 18 is fixed in the code; no setting lowers it.
- **The date is read from the record at each step,** never from the request. Rejecting stays possible everywhere.
- **People already on record:** nothing is switched off. Their record can still be saved for other things, and set to Left. Their attendance goes on, so neither
  code ever answers a check-in, a check-out or a mark (a test holds that). Moving to another supervisor of the same site and a new phone for somebody who had one go on too.
- **The list** of people on record (every status but Left) who are under 18 or have no date of birth is made once a day, without the date. The **HR Head** sees the
  names. An administrator never does, because administrators do not see personnel records (owner, 27 December 2026); while there is no HR Head they get the
  number only. Nobody is alerted. There is a call, no page yet.
- **A first team for several people:** the whole selection is refused, and the message names everybody it is about whose record the asker may open, and counts the rest. The others
  are not let through by themselves, because the answer has no place for a refused person and the phone would show all as asked for.
- **The phone's request for a first team** is refused when it is made only if the app knows the two codes: the app repeats a request after a code it does not know. Until
  the site config `mobile_age_codes_from_version` names the first version that does, the request is taken and refused at the decision.
- **We keep nothing about a refusal:** no note, no count, and the phone's request list says `http_417` instead of the code. Frappe's own Data Import does keep the
  file the person uploaded, and for a refused row its number and our sentence; the sentence has no name and no date. Delete the import afterwards.
- **Not covered:** somebody without an active employee record has no date of birth here. Their phone sign-up, or their place on a site's member list, is not refused for
  their age, and nothing is logged about it. So are vendors' people and outside readers, and job applicants until they become employees. A wrong date typed on purpose is
  found only by the look at the document.

### The daily attendance closing (P416)

Owner, 29 December 2026: "build a daily attendance closure routine", so that no worker stays without attendance.

1. **At 9:00 the next morning** (setting) the server lists everybody who should have worked the day before and has no
   attendance, day and night shift together, one row per person. Where the site's last shift ended less than two hours before (setting), the
   list waits until those are over: a night shift that ends at 8:30 is listed at 10:30. A night shift counts for the day it began. Approved leave, holidays, weekly days off and people
   who had not joined or had left are not listed. A mark that waits for a decision is listed apart, as waiting.
2. **HR of the site and its project managers get one notice** with the site, the day and the numbers, no names. Without an HR Exec at
   the site it goes to the HR Head.
3. **HR enters each day** by noon, on the page **Missing attendance** in the Desk: Present, Half Day, Absent or On Leave, with a reason
   ([the daily attendance closing](../sop/daily-attendance-closing.md)). On Leave asks for a leave, which the leave approver decides.
4. **At noon of the next day** (setting) the HR Head is told, once per site and day, what is still open. A list that was only made at noon or later is
   told of at noon of the day after it was made. HR may still enter the day after that, until payroll is done.
5. **A mark that arrives after HR entered the day** (a phone without signal) is kept with its photo, place and time and changes nothing. It
   stays on the list as a late mark until HR has seen it; HR leaves the day or enters it again. The HR Head is told of one
   nobody has seen by the same hour of the next day.

### The face check report (P355)

The HR Head opens **Face Check Results** (no administrator since 27 December 2026) in the Desk (`/app/query-report/Face Check Results`) to see how
the online face checks went, by day and site or one failed check at a time:

1. Pick **Show** (Counts or Failed checks), the days and, if wanted, one site.
2. **Counts** gives, per day and site, all face checks, the matched ones and each reason a check failed: No one close
   enough, Not sure who it is, Not a live face, Photo of a photo, Looks like a worker from another team.
3. **Failed checks** gives each failed check: the time, the site, the worker only when a later mark named one
   (otherwise "Not known"), the reason, and how close it came: "Close" (just under the match line), "Far", or "No face
   came close" (empty for a photo of a photo: nobody was compared). The score number is never shown in this report; a close
   call is judged by the words. Field Face Attempt's own list, report view and API still show `score` to the HR Head,
   and since 27 December 2026 to no administrator; the HR Head has no export right on it. The owner decided on 21 December 2026 to keep
   them readable until the staff-trial review. At most 92 days at a time: a fixed safety limit in code, not a setting, so
   a run stays short.
4. Anyone else is refused by the server ("You are not allowed to see this report."). Every view is written in the
   Access Log (who, which view and
   filters, when). Frappe queues that row rather than writing it at once, so a view is refused only when the queueing
   itself fails; a row can be lost if the server stops before the queue is written.
5. **There is no export.** Inside a web request the report runs only through Frappe's on-screen run, whoever asks
   (the admin too, whom Frappe would otherwise let export any report). Every other path gets "This report opens on
   screen only.": Export, "Export in background", the PDF Frappe makes on the server, and Auto Email Report's
   "Download" and "Send Now". Print opens on screen and its PDF button is refused too; only the browser's own print
   (or save as PDF) of the screen cannot be stopped.
6. The report is never a prepared (background) report: its record keeps `prepared_report` off and
   `disable_prepared_report_automation` on. Each run reads every check of the period; the site column has no index.
   That is fine at today's numbers; a database count and an index come if the rows grow large.
7. There is no phone screen for it yet.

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
- **The weekly watch** (owner, 1 December 2026): 3 hand marks of a worker in the counting days (`face_count_window_days`, owner only; default 7, a rolling window) open
  re-registration; 10 % of a supervisor's marks by hand put them on review (an exception, P156). "A week" is those
  counting days (P310), never a calendar week.
- **The hourly limit never opens hand marking** (owner, 1 December 2026).
- **A phone not synced for 2 days marks nobody** (owner, 1 December 2026; default 2 "a site without signal needs a
  day of slack", range 1 to 3; ~~3, 1 to 14~~).
- **Offline, the phone recognises and the server checks again** (management, confirmed by the owner, 30 November
  2026: "most sites have no signal"); one match line, **0.45**, for phone and server (owner, 1 December 2026: "use
  0.45 for both"); captures older than a day are never recorded alone.
- **A mark by face is the server's word** (1 December 2026): an online "matched" mark must name the server's own
  match (`match_not_confirmed`).
- **Each online check's row keeps its score and why it failed** (owner, 21 December 2026, P354): a match keeps the
  matched worker's score; a failed check keeps one of five reasons (`none`, `uncertain`, `not_live`, `photo_of_photo`,
  `other_team`) and the engine's best score before the team filter, with no worker named. Server only: the phone's
  answer gains neither.
- **A made-up location is refused** for team marks as for one's own check-in (owner, 30 November 2026; P136).
- **Marks of someone removed since** reach the project manager, marked (owner, 1 December 2026, G4).
- **The supervisor is told early when a phone's marks can never go** (TM-W1, 10 December 2026, the MD's yes): when
  the phone failed the hardware check in a way no phone can turn around (unlocked, modified, no hardware key, or a
  revoked key), the answer says `marks_final`, and the app tells the supervisor at once to mark those people another way (by hand
  on another phone, or by the project manager), instead of waiting.
- **The face engine:** AuraFace with MiniFASNet (owner and management, 29 November 2026; ~~SFace~~, 26 November),
  accepted with a recorded exception to "actively maintained" (owner, 30 November 2026), to be reviewed before real
  production use or by 28 February 2027. Live-person step on the phone, a site setting (owner, 30 November 2026).

**Faces**
- **Registered by the HR Exec, confirmed by the project manager only** (owner, 1 December 2026: "Registering or
  re-registering a face => HR Exec => pm ONLY"), every kind, the first included (P156: a worker starts work only
  after the confirmation). Kept on 2 December 2026 (5.8): no engineer registers at a remote site; the HR Exec
  registers the worker there once they arrive, and the worker starts after the confirmation.
- **Staff faces are registered the same way** (P285, owner's go, 16 December 2026; face check-in for everyone, K6/D3,
  2 December 2026): the people list (`face_people`) shows the registrars (the HR Exec of the project, the HR Head, the
  admin) the project's staff members too (enabled Supervisor, Verifier, HR Exec and Approver members of its enabled
  sites, with an active Employee), marked `staff`, never the person asking. A staff member's face belongs to the site
  where they serve (the first by name when several): its HR Exec registers it and its project manager confirms it,
  as for a worker. An HR person's face is still registered by the HR Head or the admin; nobody registers their own.
  Code: `face_service.staff_of`, `staff_site` (used by `worker_site` when the person has no team), `staff_entry`,
  `registrar_gap` (shared by `require_registrar` and the list's `may_enrol`). Found on the test site on 16 December
  2026: before, no supervisor or engineer could ever be registered.
- **Who asks for a re-registration** (owner, 2 December 2026, 5.9): the worker's own team (supervisor, assigned
  engineer, an engineer who leads the team) and, flagged for the project manager, a supervisor or engineer of another
  team of the worker's department at the site; never across departments. The team screen offers the request only on
  the rows where the server takes it from that person (`may_ask_reregistration`, S3 on #225, the same rule). ~~The worker's own supervisor or engineer registers~~ (27 November 2026), ~~an HR manager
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
- **A rejection is final** (owner, 30 November 2026; a rejected entry is neither captured nor sent again,
  `rejected_final`), **needs no reason** (owner, 1 December 2026; ~~a reason on every
  reject~~), and **opens an attendance exception** (owner, 1 December 2026; P156).
- **Why, at the rejection** (P316; owner and MD, 20 December 2026): with Reject the project manager may send the
  exception's cause (`cause`: `Supervisor`, `Process`, `Technical` or `Other`; not needed). `Supervisor` needs no
  follow-up: the exception opens **Closed** at once and nobody reviews it; the HR Heads and the site's HR Execs, who
  may still record that worked day, get one silent notice "A rejected day was closed as the supervisor's mistake. If
  the worker worked that day, record it before payroll." (P325; owner and MD, 21 December 2026): bell, Inbox "For my
  information" (web and app), and the 4-hour notice mail unless it was read in the bell or the Inbox; none after
  that day's payroll, and a failure to tell never fails the rejection. **Two sites, one day** (P325; owner, 22 December 2026): when a worker has problems at two
  sites on the same day, each site's HR Exec is told of, and records, the day of their own site's problem:
  `record_day` checks that one exception, and the Desk's Attendance form accepts any matching problem of that worker
  and day. **Nobody records a day they marked** (review of #484, 22 December 2026): a person who captured or verified
  any of that worker's entries of that day, at any site, also an earlier version that was captured or sent again
  since (`Field Attendance Earlier Verifier`, 22 December 2026), or who took a face capture of that worker that day
  that the project manager rejected (owner, 22 December 2026), is refused (`own_record`) on the phone and in the Desk,
  whichever problem they use, and gets no notice when a day is closed at Reject (an open problem of their site is still
  shown to them); an HR Head, or another HR Exec of the site, who did none of these records it. **When no HR Exec of
  the site may record the day**, the HR Heads get one silent notice as the problem opens (owner, 22 December 2026): "A
  day was rejected, and no HR Exec of the site may record it. If the worker worked that day, record it before
  payroll." In the
  Desk this holds for whoever creates the Attendance, submits a draft, or changes a draft's employee, date or status
  (22 December 2026). A leave day is left to Frappe HR and not asked, only while an approved leave application covers
  that day: **On Leave** (the whole day) or a **Half Day**, with a leave type. Without one, or once it is cancelled, the
  day is asked, and checked for payroll, like any other (owner, 22 December 2026). A Half Day of leave made or submitted
  by hand is still asked the two rules below, because its other half is worked. The **other
  half of a submitted Half Day** (Frappe HR's **Employee Attendance Tool**, or an approved **Attendance Request**, also
  one that turns the Half Day into a full day) follows
  the same two rules: not by who captured or verified the worker that day, and not once payroll for the day is done. In
  the tool one refused person refuses the whole list, by name, and nobody is marked (22 December 2026). **Cancelling** a
  submitted day by hand follows them too, one day at a time in the list's bulk cancel; cancelling the leave or the
  attendance request that made the day goes on as before. A day made by an approved field entry is cancelled only on the
  approved day itself (P24, next point). A problem links only a **submitted** Attendance
  (`attendance_not_submitted`): nobody can submit a draft once its problem is closed by a review. The other three open it **Under review** until
  the action taken is written; for `Technical` and `Process` a tapped choice (`action_choice`) may stand for it. A
  `cause` with Approve is refused with `cause_not_for_approve`, an unknown one with `cause_unknown`; nothing is
  decided, and in a batch (`review_many`, the app's **Reject all**) the whole batch is refused before any entry.
- **HR cancels a wrong approved day** (P24; owner, 22 December 2026): the site's HR Exec or the HR Head, never a project
  manager, the worker or who marked or checked the worker that day, until payroll for the day is done. HR says what is right
  (**The worker was not there**, or **The worker worked half a day**), why it happened and writes a reason, and confirms on
  the key phone. In one step the HR attendance is cancelled (a new **Half Day** recorded for half a day), the entry becomes
  **Cancelled** with its approval, photo and times kept, and a problem of kind **Approved day cancelled** is kept, already
  closed. In the app HR finds the day under **People in HR**, **Approved days**, by site and date: the list shows the worker, the site,
  the date, the shift and the state only (owner, 23 December 2026). A worker may have two approved days on one date, one for each shift, so the
  day itself and the fingerprint question say the shift too. The worker's notice in **Inbox** opens that one day and its shift (**Open the day**), without the photo
  and the place. My attendance and My team say whether the day is not counted or is now a Half Day. The worker cannot be marked again from the site
  for that shift, and an older problem of the same entry no longer
  lets HR record that day. The worker, who marked the day and who approved it are told. The site's HR Exec and the HR
  Head can then open the entry with its photo and place, as after a rejection. A person's own check-in of **today** is
  cancelled only after their shift: without it they have not checked in, and cannot approve anything for the rest of the day.
  Frappe HR's own Cancel, also in a list and with Cancel All, stays refused for such a day. Not for a day of work from home
  (cancel the leave) nor one approved as Absent. After payroll the pay is put right in the next payroll. **Payroll:** a
  cancelled day has no attendance, like a rejected one: Frappe HR leaves it out of the pay only while **Payroll Settings**
  says payroll is based on **Attendance** and unmarked attendance counts as **Absent**.
- **No sending back** anywhere (owner, 1 December 2026; ~~the site setting `return_for_correction`~~); the engineer
  verifies or flags (`Flag` with a remark), never returns.
- **The engineer's check is a site setting**, off by default (owner, 30 November 2026); nobody checks their own marks.
- **The face queue**: the project manager approves only the server's suggestion or rejects (owner, 1 December 2026).
  Approvals follow the admin setting `face_approve_on_phone` (no by default). **While it is no, a face capture can
  only be rejected (approvals happen only on the key phone):** the app shows only the rejection, and the server
  refuses every approval, from any device, a computer and a QR sign-in included, with `approve_off`, before any phone
  request is opened. A rejection always works (MDD-3, MDD-3b, 10 December 2026, until the project manager may see the
  capture's photo, NP-9, P217).
  Since 11 December 2026 (P217, S10, O10 and O11) the photo is opened on the key phone only (`face_queue_photo`, a
  direct stream, never cached or given as a file address), each view written on the capture and in the Access Log, and
  the approval is refused `photo_not_seen` until the project manager opened it. The web page no longer shows it. The
  photo is not a file in the ERP's file list: it is kept apart under a random name and deleted with the capture.
- **A rejected day is not counted**; HR records a corrected day in HR's own screen while the exception is open
  (owner, 1 December 2026). From the key phone too, only while the owner's setting `exception_record_day_on_phone` is
  yes (no by default; P243). A rejected face capture's photo opens on the exception page for its reviewer while
  the exception is open.
- **The approval screen** (owner, 1 December 2026): team setup, team change, a project manager's away check-in, the
  supervisor review, and (2 December 2026) the no-location review; project manager, HR Head or either; never "none", never one's own, every change logged
  ("PERFECT").

**Own check-in**
- **One attendance path; every attendance approved** (owner, 22 November 2026); a site may need no approval (head
  office).
- **The server picks the shift; a selfie per site; a made-up location refused** (owner, 29 November 2026).
  ~~The fingerprint instead of the selfie~~ (26 November 2026) waits for P82. ~~No location accepted and marked
  everywhere~~ (29 November 2026): replaced on 2 December 2026, below.
- **Without a location only at a "Poor GPS site"** (owner, 2 December 2026, the developer's 1.10 to 1.12 on #225):
  the admin marks such a site (default off); anywhere else a check-in, check-out or correction without a location is
  refused (`location_needed`), a project manager's included (the owner confirmed it the same day). There a check-in
  without a location always needs the selfie (a check-out none, but it counts towards the review), checked against the person's own registered face with the live check; it always goes to an approver; and a
  person's days with an own check-in or check-out without a location (a day once) in a rolling 7 days, at the admin's number (default 3), open a
  **no-location review** for whom the approval screen names. Why: anyone can switch location off, so the fence must
  not rest on the phone having one.
- **A correction made without signal may be sent later, within an age limit; decisions stay online only** (owner,
  6 December 2026: "go with recommendation 1 to 5", item 3, on the developer's OUT-1 on #225; decision "Late saves
  from the phone"). The phone keeps the correction of a returned own check-in (`self_correct`) and sends it later
  with the time it was made (`made_at`, its own clock, and `clock_offset_s`); the server takes it up to
  `late_save_max_days` after it was made (admin setting "Days a late paper may still be entered or sent from the phone", 5 by default, 1 to 30) and refuses it after that
  (`too_old_to_save`): the person corrects it again. Its location must be fresh at the time it was made, not at its
  arrival. Approving, rejecting, verifying and paying are never kept for later. Why: a person in the field often has
  no signal; the write should not be lost, and its real time is kept beside its arrival. Replaces: a correction had
  to be sent at once.
- **An online check-in keeps the time it was taken** (OUT-2, 10 December 2026, the MD's yes): every online check-in
  that sends the time it was taken (a resend after a lost answer, or a first send) keeps it, with the phone's clock
  difference (not signed); the server takes that time only within the check-in step's window: never before the step
  was given, never more than `check_in_cue_seconds` before arrival, never after its arrival. Why:
  the person checked in when they did; a lost answer should not move the time. Limit: past the step's window the
  check-in is still refused (`cue_expired`) and the person checks in again.
- **The automatic check-out** (P141; P332 follow-up, 22 December 2026): a present entry left open is checked out at the
  time fixed at its check-in (`auto_check_out_hours`, default 12). A job looks every minute and closes each due entry on
  its own; one that fails is logged and tried again at the next run, and the others are still closed.
- **A project manager's own check-in** inside the fence needs no approval (owner, 25 November 2026); outside the
  fence, or without a location (at a Poor GPS site only), it is accepted and the HR Head confirms it (owner,
  1 December 2026), the check-out too. A check-out inside the fence after a confirmed away check-in waits for nobody
  (4.6). Each day that waits for HR is one Inbox item (`hr_confirm`, 4.5); the migrate of 2 December 2026 made the
  missing ones for days recorded before (S4), so none waits only in HR's list.
- **Work from home, with the leave application** (owner, 2 December 2026, P172; built as P174): the person ticks
  "Work from home" on Frappe HR's Leave Application for days within the leave; their leave approver on record
  (the Employee's, else the department's; never the person) approves both or the leave only when submitting it.
  HR approving the leave with work from home still asked is refused (`wfh_approver_only`). On those days the own
  check-in is taken away from the site: a real location recorded and never fenced, the selfie checked against the
  registered face, marked `work_from_home`; the check-out is not fenced either. **Never for supervisors**
  (`wfh_not_for_supervisors`: on the leave, on Frappe HR's Attendance Request "Work From Home", at check-in), because
  their work needs them on the project; **a supervisor's work on a day of approved leave is flagged**
  (`leave_day_flagged` on each entry they record that day, and at the leave's approval on entries recorded before it;
  a cancelled leave takes them back, each with a note on the entry) and the project manager is told. A returned
  work-from-home entry is corrected by the same rule as its check-in; one whose day is no longer approved cannot be
  approved (`wfh_not_approved`; rejected, the day is put right in its attendance exception). Every own-face check (a site that requires it, without a location, from home)
  refuses a photograph without a live reading. No delegation is needed
  for it. An approver the person set themselves does not count. **Changed by #391 (P283, 17 December 2026; the owner's rule that the approver on record decides):** who is a
  person's leave approver on record is now read as Frappe HR's `get_approvers` reads it, and only the person's own
  hand is skipped. (1) A leave approver the person set themselves in their own field is skipped, and their
  department's leave approver rows then count (before: nobody, so HR decided). (2) An HR person's own leave goes to
  their department's leave approver rows (before: HR write on Departments made it nobody, so HR decided). (3) The rows
  are dropped (HR decides) only when the person had a hand in them: added, changed or removed a row, disabled or
  moved their department or one above it, disabled a listed approver, or put themselves in the department. (4)
  Departments above count, disabled departments and users do not. One who shaped who approves never decides
  (`work_from_home.who_shaped`). The approved check-in is linked to Frappe HR's "On Leave" attendance of
  the day, so the day stays leave (an open point for the owner and HR). Why: legitimate work away from the site,
  while nobody works in the system on a day they are absent. The
  work-from-home SOP is P172's (`docs/sop/work-from-home.md`, in the records pull request).

**The daily attendance closing** (P416; owner, 29 December 2026)
- **The list comes in the morning and the day is closed by noon** (owner, 30 December 2026: "day need to be closed by noon of next day", "its always in the
  morning. because we need to review the operations both in day and night shifts of the previous day"). Both hours are settings. Replaces: the list two hours
  after the last shift, also at night, and the HR Head at 20:00. The morning hour ends at 11 and the HR Head's begins at 12, so the two cannot contradict each other.
- **Every day of the week counts,** also Sundays and holidays: whoever has a day off is not listed, and a site where nobody is missing gets no notice. The day before a day
  off is listed on the day off.
- **A person settles every day; the system marks nobody absent.** Without HR the day stays open and stays on the list.
- **HR enters, the project manager only looks:** an HR Exec at their own sites, the HR Head everywhere. A project manager of any site
  enters nothing, whatever other role they hold (owner, 1 December 2026: who approves never records). Administrators neither see nor enter.
- **HR enters it on the computer** (owner, 1 December 2026: HR records the day in the Attendance screen). The key phone shows the list; entering
  there is behind the owner's own setting, no by default.
- **One's own day is entered by another HR person,** and so is the day of a worker of one's own team, or one marked, checked, or captured with a rejected photo that day.
- **The day of an HR person is entered by an HR Head,** the HR Head's own day by any other HR person. If there is nobody else, the row stays open and says so.
- **Nobody makes, changes or cancels an Attendance for themselves,** in Frappe HR's form, by import or by our calls, before or after payroll
  (`guards._refuse_own`, `own_record`). One's own way is the check-in and the request.
- **What waits is decided first:** HR cannot enter a day whose mark waits for the engineer, the project manager, HR or the face check, or whose
  leave is asked for. A draft that was never sent for approval keeps nobody waiting: the day is missing.
- **Who and why stay on record:** the Attendance carries "Entered by HR" and "Reason of HR", which nobody can set by hand and only HR can read, so payroll and the HR Head
  can list and count such days per HR person.
- **HR may put its own entry right until payroll is done;** the earlier Attendance is cancelled, never deleted. After payroll nothing changes.
  If an attendance request approved later changes that day, the day counts as changed by it, but the Attendance still shows HR's name and reason.
- **One row per person and day,** for the one site where their team belonged when that site's first shift began.
- **On Leave always goes through a leave** (owner, 22 December 2026): balance and approver count as everywhere. An HR person who is the worker's
  only leave approver cannot ask for it.
- **A closed day is looked at again** for 31 days, once a day, and at once after a cancelled leave or attendance: a leave cancelled later, a person or a team
  entered late. Who has nothing then is added, and HR is told. Days already paid are not added, nor the days before
  somebody's first team or place on a member list, or before a promoter's exemption ended. New people (record made since, or joined in the month before) count from their joining date.
  An exception: a worker who never had a team and whose leave is cancelled later is not added.
- **A site that is switched off** still gets the list of its days until then (the day comes from its change history); the HR Head enters them.
- **Who checks themselves in** is listed by the site's member list as it stood when the site's first shift began, read from the site's change history. Taken off later that
  day: still listed. Put on later: from the next day. A person whose employee record was made since is listed by the list as it is now.
- **Days older than 31 days with payroll done** leave the open list, which says how many; they are found with "Missing".
- **A list that is not made** three hours after its time is told to the administrators.
- **From the day it is switched on:** days before are never listed. Switched off, the lists stay readable. A run missed while the server was
  down is made up.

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
  `face_phone.py`, `attendance_exception.py`, `exception_rules.py`, `face_settings.py`, `guards.py`, `age_rules.py`, `age_list.py`). Every call, its
  answer and its codes: `custom_hr/API.md`; the module's settings: `custom_hr/README.md`.
- **Records:** Field Site (and Member), Field Worker Assignment, Field Team Request, Field Assignment Event, Field
  Attendance Entry, Field Face Enrolment, Biometric Consent, Field Face Capture, Field Face Attempt, Field Face Phone,
  Field Face Change, Field Face Reregistration, Blocked Face, Field Attendance Exception, App Request.
- **Calls:** own attendance `self_check_in`, `self_correct`, `self_check_out`, `my_attendance`; team `team`,
  `save_capture`, `submit`, `my_records`, `entry`, `entry_photo`; engineer `verifications`, `verify`; project manager
  `approvals` (P315: a `has_photo` flag per row, never the photo's path), `review`, `review_many` (P315: a decision
  per entry, `[{name, revision, decision}]`, the old form unchanged; with the optional `site`, an entry of another site
  refuses the whole call before any change, `mixed_sites`; an entry decided by someone else first answers `changed`
  with `decided_by_name` from `refusal()`, which only `review_many` uses: the one-entry `review` refusal does not carry
  it; an Approve of an entry with a warning is skipped, P332, so in the app's site list a worker with a warning can
  only be rejected there, and is approved on the single review page; the app keeps a Reject of the list with the
  entry's revision while that page is open: an entry that changed meanwhile is not approved with the rest, it is shown
  as changed, before and after the step, never as one to approve; a rejected worker someone else decided meanwhile is
  named with the same sentence; after the step it names the workers still waiting for their own page. The app locking,
  or leaving Inbox, closes the list and drops the Rejects chosen in it. A photo check of "No clear face" is a warning
  too (P315), and the app also keeps an entry out of the step for any value it does not know); HR `hr_confirmations`, `hr_confirm`; teams `team_request`, `team_requests`,
  `team_request_decide`, `approval_settings`; exceptions `attendance_exceptions`, `attendance_exception_detail`,
  `attendance_exception_review`, `attendance_exception_photo` (a rejected capture's photo for the reviewer, batch
  S-D), `attendance_exception_record_day` (HR records the worked day from the key phone, only while the owner's setting
  `exception_record_day_on_phone` is yes), `attendance_day_cancel` (HR cancels a wrong approved day, P24), `attendance_days_approved` (the approved days of one date HR
  may open for that: worker, site, shift, date and state only), `attendance_day_cancelled` (the worker opens that one day from the notice); faces `face_enrol`, `face_identify`, `face_people`, `face_registrations_pending`,
  `face_registration_decide`, `face_agreement`, `face_capture`, `face_queue_pending`, `face_queue_resolve`,
  `face_queue_reject`, `face_queue_photo`; phones in [the phone app guide](phone-app.md).
- **Face check report (P355):** `custom_hr/report/face_check_results/` (Script Report on Field Face Attempt;
  `execute`, `allowed`, `counts`, `failed`, `how_close`); refusal code `not_allowed`; the view's row in Frappe's
  Access Log.
- **Work from home (P174):** `work_from_home.py` and `wfh_rules.py`, Frappe HR's Leave Application and Attendance
  Request document events (register HRMS-7); refusal codes `wfh_not_for_supervisors`, `wfh_approver_not_on_record`,
  `wfh_own_request`, `wfh_approver_only`, `wfh_dates_invalid`, `attendance_exists` and `wfh_not_approved` (its approval), and at a work-from-home check-in `location_needed`,
  `location_inaccurate`, `photo_needed` and the own-face codes. No settings.
- **Daily attendance closing (P416):** `attendance_closing.py` and `closing_rules.py`; records Field Missing Attendance (person and day) and Field Day Closing
  (site and day, so none is closed twice or left out); the job every 15 minutes; calls `attendance_closing`, `attendance_closing_enter`,
  `attendance_closing_late_seen`; the Desk page `attendance-closing`; the late mark in `service.submit_entry`, `self_capture`, `wfh_check_in` and the two corrections;
  the fields on Attendance in `setup.py`, kept by `guards.before_validate_attendance`. Refusal codes `waits_for_decision`, `already_settled`,
  `computer_only`, `own_record`, `nobody_else`, `status_unknown`, `leave_type_needed`, `leave_type_not_used`, `reason_needed`, `reason_too_long`, `not_active`, `payroll_done`,
  `attendance_exists`, `you_are_their_approver`, `too_old_to_enter`, `nothing_to_do`, `day_invalid`, `state_unknown`, `paging_invalid`.
- **Refusal codes** (the full tables are API.md's "How a call refuses" and "Face refusal codes"): `not_allowed`,
  `own_record`, `own_request`, `no_team`, `other_department`, `already_marked`, `shift_moves_off`, `pm_also_marks`,
  `self_added`, `face_not_registered`, `face_needed`, `mark_by_hand_not_open`, `match_not_confirmed`,
  `phone_sync_too_old`, `own_face_not_matched`, `no_suggestion`, `not_suggested`, `approve_off`, `worker_has_no_site`,
  `no_manual_removal`, `return_off`, `mock_location`, `outside_fence`, `location_inaccurate`, `location_old`,
  `already_checked_in`, `rejected_final`, `changed`, `version_needed`, `request_id_used`, `in_progress`, `engine_off`,
  `limit_reached`.
- **Late saves** (owner, 6 December 2026): `custom_hr/late_save.py` (`made_time`, the rule without Frappe; `when` and
  `stamp` on a site; `capture_time` for a late correction's location), called by `api.self_correct` before
  `request_log.once`, which keeps the corrected time on the `App Request` row (`made_on_phone_at`, beside the row's
  arrival time). Refusal codes `too_old_to_save`, `time_future`, `time_invalid`, `clock_invalid`. A resend whose first
  answer is kept gets that answer, whatever its age now. Leave from the phone (P145) will use the same helper.

**Settings** (each with its default and range, checked on save, changes logged):

| Where | Setting | Default | Range |
|:--|:--|:--|:--|
| Field Site | Attendance needs approval | on | on, off |
| Field Site | Own check-in without a selfie | off | on, off |
| Field Site | A worker marked present needs a photograph | on | on, off |
| Field Site | Live-person step required for faces | off | on, off |
| Field Site | Face check at own check-in | Not required | Not required, Required |
| Field Site | Poor GPS site (`poor_gps_site`) | off | on, off |
| Field Site | Engineer checks attendance before the project manager | off | on, off |
| Field Approval Settings | team setup / team change / away check-in / supervisor review / no-location review approver | Either / Either / HR Head / Either / Either | Project manager, HR Head, Either |
| Phone App Settings | `late_save_max_days` | 5 | 1 to 30 |
| Phone App Settings | `face_approve_on_phone` (the project manager may approve a face capture on the key phone; while no, a capture can only be rejected; admin) | no | yes, no |
| Phone App Settings | `attendance_closing` (the list of people without attendance) | yes | yes, no |
| Phone App Settings | `attendance_closing_hours` (after the site's last shift) | 2 | 0 to 12 |
| Phone App Settings | `attendance_closing_from_hour` (the list, next morning) | 9 | 5 to 11 |
| Phone App Settings | `attendance_closing_head_hour` (the HR Head is told, next day) | 12 | 12 to 23 |
| Phone App Settings | `attendance_closing_on_phone` (owner; HR may enter a missing day on the key phone) | no | yes, no |
| Phone App Settings | `attendance_closing_hr_until` (how long HR may enter a missing day; the default is a proposal) | payroll | payroll, limit |
| Phone App Settings | `closing_next_working_day` (noon waits for the next working day) | no | yes, no |
| Site config | `mobile_age_codes_from_version` (P421: the first app version that knows `under_18` and `birth_date_missing`) | none | `number.number.number`; anything else counts as none |
| Field Attendance Exception Settings | `reminder_days` | 3 | 1 to 14 |
| Field Attendance Exception Settings | `no_location_review_count` | 3 | 1 to 7 |
| Field Face Settings | `match_line` (owner) | 0.45 | 0.38 to 0.70 |
| Field Face Settings | `match_margin` (owner) | 0.05 | 0.02 to 0.20 |
| Field Face Settings | `resembles_floor` (owner) | 0.30 | 0.20 to 0.40, below the line |
| Field Face Settings | `adaptive_templates` (owner) | 3 | 0 to 10 |
| Field Face Settings | `report_close_margin` (owner; the face check report's "Close", not sent to the phone) | 0.05 | 0.01 to 0.20 |
| Phone App Settings | `face_report_roles` (owner; who may open the face check report) | HR Manager | HR Manager |
| Field Face Settings | `reregistration_attempts`, `_days`, `_min_hours` | 3, 7, 1 | 2 to 10, 1 to 30, 0 to 48 |
| Field Face Settings | `attempt_window_minutes` | 10 | 1 to 120 |
| Field Face Settings | `picks_before_block` | 5 | 1 to 20 |
| Field Face Settings | `failed_checks_mark_by_hand` | 5 | 1 to 5 |
| Field Face Settings | `hand_marks_before_reregistration` | 3 | 3 to 5 |
| Field Face Settings | `hand_mark_review_percent` | 10 | 5 to 15 |
| Field Face Settings | `days_without_sync_stop` (owner) | 2 | 1 to 3 |
| Field Face Settings | `days_without_contact_wipe` (owner) | 7 | 1 to 30, not fewer than the above; after these days without contact the phone **hides and locks** its face data (no wipe for days alone; owner, 6 December 2026) |
| Field Face Settings | `attestation_list_max_days` (owner) | 3 | 1 to 14 |
| Field Face Settings | `identify_per_hour`, `capture_per_hour`, `enrol_per_hour` | 120, 120, 40 | 10 to 600, 10 to 600, 5 to 200 |

## 6. SOPs and related guides

- SOPs: [field project setup](../sop/field-project-setup.md), [field roles](../sop/field-roles.md),
  [teams](../sop/field-teams.md), [team capture](../sop/team-capture.md), [own check-in](../sop/own-check-in.md),
  [attendance approval](../sop/attendance-approval.md), [exception review](../sop/attendance-exception-review.md),
  [the daily attendance closing](../sop/daily-attendance-closing.md), [nobody under 18](../sop/nobody-under-18.md),
  [face registration and consent](../sop/field-face-enrolment-and-consent.md) (the developer's, being rewritten on
  #212), [face attendance agreement](../sop/face-attendance-agreement.md),
  [onboarding](../sop/onboarding-identity-and-biometrics.md), [leavers](../sop/leaver-offboarding.md),
  [field phones](../sop/field-phones.md).
- Guide: [the phone app](phone-app.md).
- Work items: P95, P122, P125, P135, P136, P155, P156, P157, P158, P159, P110 (delegation, waiting for the owner's
  matrix).

**The phone is told why it wipes (owner, 6 December 2026, TM-S6):** every answer to a field attendance phone carries
`phone_state.wipe_reason`, `phone_removed` or `role_ended`, so the app shows the right sentence (`face_offline.phone_state`).
