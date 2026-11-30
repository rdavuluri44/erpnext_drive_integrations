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
created on install. Permissions are enforced on the server in `custom_hr/permissions.py`, `custom_hr/access.py` and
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
| Approvers may send attendance back to correct (`return_for_correction`) | off | On: Return beside Approve and Reject |
| Engineer checks attendance before the project manager (`engineer_verification`) | off | On: Pending Verification before the approval |

**P134, the native app (30 November 2026):** `bootstrap`, `team`, `entry` and `my_records` answer GET (and POST,
for older apps; `my_attendance` stays GET only); saves stay POST. A site with only a day or only a night shift (or
none) no longer fails `bootstrap` (it asked for the empty shift and failed the whole sign-in); `shifts[]` lists only
the site's shifts and `shift_now` is null without one. An account with no site of its own, no manager role and no
active employee record gets **403** from `bootstrap` (code `no_access`). Details in `API.md`.

### Approve or reject; the engineer's check and "send back" are site settings (owner, 30 November 2026)

- **A rejection is final.** The project manager approves or **rejects** (`review` / `review_many` with
  `Reject`, a reason required). A rejected entry makes no HR attendance, cannot be captured or corrected again (an
  own check-in too), and the person who recorded it is told that the day is not counted.
- **Send back to correct (`Return`)** is the Field Site setting **"Approvers may send attendance back to correct"**
  (`return_for_correction`), **off by default**. Off, `Return` is refused (code `return_off`); a returned own
  check-in made before can still be corrected.
- **The engineer's check (`Pending Verification`)** is the Field Site setting **"Engineer checks attendance before
  the project manager"** (`engineer_verification`), **off by default**. Off, a sent entry goes straight to the
  project manager; an engineer's own capture is still marked Verified, as before. Entries already waiting for an
  engineer stay there until verified or returned.
- **This changes behaviour on existing sites**: both settings are new and start off, so after the migrate a site
  that used Return or an engineer's check must tick them to keep doing so.
- `entry` answers `can_reject` and `can_return`; the field team page shows Reject, and Return only where allowed.

### Engineer verification (where the site's `engineer_verification` is on)

1. Grant the engineer **Field Attendance Verifier**. On the Field Site, add them as an enabled **Verifier** member.
2. On each applicable **Supervisor** member row, set **Attendance Engineer** to that engineer.
3. Keep **Attendance needs approval** enabled and configure a separate project manager as an **Approver** member
   with **Field Attendance Approver**. Workers use Field Worker Assignments and can remain ERP employees without logins.

A supervisor's submission waits in **Pending Verification** until their assigned engineer verifies it or returns it
with a reason. The engineer can also capture attendance for workers whose effective supervisor for that site,
date and shift is assigned to them. On submit, this capture is marked **Verified** automatically and enters the
project manager's approval queue. Both paths record the verifier, timestamp and method. The project manager's
approval creates the official HR Attendance. The recorder and verifier cannot issue final approval for that entry.

The field team page shows **Verification** for assigned engineers. API consumers use `bootstrap.sites[].verifier`,
the worker-level `team` action flags, `verifications(site)`, and the POST-only `verify(name, decision, remarks)`
with **Verify** or **Return**. `entry` returns `can_verify` and verification audit fields. `approvals` includes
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
- **Changed on 29 November 2026 (P122):** the selfie is a site setting, **"Own check-in without a selfie"** (off by
  default); the **server chooses the shift** from the time (from two hours before a shift starts, that shift;
  `bootstrap` gives `shift_now`); a check-in **without any location** is accepted with the mark `location_missing`
  and always goes to an approver; a location the phone marks as **made up** is refused and the approvers and
  attendance managers get a note; a **returned** own check-in is corrected on the same entry with
  `api.self_correct`; every refusal of the own check-in carries a **`code`**. Details in `API.md`.
- **Offline** (self and team captures): the phone sends `offline`, its own clock reading `device_captured_at` and
  `clock_offset_s` (server minus phone, measured at its last connection, for example from `bootstrap`'s
  `server_now`). The server uses the corrected time, accepts it only within the last day and not in the future, and
  marks the entry **"Captured offline"** for the approver. A later development build will add an exact native clock.
- **Approval:** every entry, team or self, is approved by the site's approvers (the project manager); nobody approves
  their own attendance or their own submission. `api.review_many` approves or returns up to 200 entries, each under
  all the rules, and reports per entry what happened. Approval creates the HR Attendance, as before.
- **Sites without approval** (for example head office): each Field Site has the box **"Attendance needs
  approval"**, ticked by default and for every existing site. Where an administrator unticks it, an online entry
  (self or team) becomes HR attendance as soon as it is submitted. Offline entries still go to the site's
  approvers, and so does a clash with HR attendance created elsewhere; so such a site also keeps an approver.
- **Project manager's own check-in** (owner, 25 November 2026): when an **Approver** member of a site checks in
  themselves at that site, online and with no clash, the entry becomes HR attendance at once (remark "Own check-in
  of the site approver"). Selfie and fence rules are unchanged. Offline check-ins and clashes still go to another
  approver or a Field Attendance Manager. Team entries the approver records still need another approver.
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
    `custom_hr/api.py` and `drive_store/api.py`, and the fields of Field Attendance Entry, Field Face Capture and
    Drive Photo. It is recorded in `contract.py`; a test fails when the code changes and the record does not. An
    app keeps the value it was built against and can tell from a different one that the server has moved on.
  - `minimum_app_version` is the oldest app version the site accepts, from the site setting
    `mobile_minimum_app_version` (`number.number.number`). An app below it shows "update needed". Without the
    setting, or with a mistyped one, it is `0.0.0` and no app is turned away. The app applies it; the server does
    not refuse calls by version.
  - Whoever changes a mobile-facing function renews the fingerprint in the same change and says in the pull
    request whether older apps still work. If they do not, the release raises `mobile_minimum_app_version`.
- **Request IDs and revisions (P103):** every save answers with the request ID the app sent. `submit`,
  `self_check_out`, `verify`, `review` and `review_many` are carried out once per ID (`request_log.py`, the read-only
  record `App Request`, kept 90 days); `request_status` tells a person what happened to their own ID. `verify`,
  `review` and `review_many` take the revision the person saw and refuse a decision on an entry that changed
  since. All of it is optional for the caller: the web page and older apps work as before. Details: `API.md`.
  A site gets the new record with `bench migrate`.

**Upgrading a site from the former name:** `bench migrate` runs `custom_hr/patches/rename_module.py` before the
DocTypes are synced; it renames "Cloud Field" to "Custom HR". When Frappe has already registered
the new module for this app, the patch merges the old module's links into that record. Records and
tables are not touched. The scheduled checkout job moves to its new name during the same migrate.

### Face attendance for field teams (P95, in progress)

The supervisor photographs each worker without choosing them first; the server recognises the face among the
workers deployed on the site's project (owner and MD, 29 November 2026; until then the workers that supervisor may
record on that site and shift), and shows the supervisor only workers they may record. Decided by the owner on 26
November 2026 (P95).

- **Switched off unless the site says so** (owner, 27 November 2026): face attendance runs only where the site config
  has `custom_hr_face` -> `enabled: true`. Without it, enrolment, identification, the capture queue (sending a
  photograph, both lists and deciding a capture) refuse with "Face attendance is switched off on this site." before
  anything is read or stored. Naming an engine does not switch it on. **Withdrawal, the deletion of a leaver's or
  deleted employee's face data and the daily removal of rejected photographs always work.** Production stays off
  until the legal opinion and the owner's decision (P95); the test site has it on.
- **Enrolment** (`api.face_enrol(employee, photos, consent)`, POST): HR, a Field Attendance Manager, an approver of
  the worker's site, or the worker's own team (owner, 27 November 2026: the responsible supervisor on the worker's
  Field Worker Assignment, or the engineer assigned to that supervisor on the site's member list) enrols the worker
  from several angles (at least 3) after checking their identity document. Another team's supervisor or engineer is
  refused; withdrawal (`api.face_withdraw`) follows the same rule. The consent (`accepted`, `agreement_version`,
  `language` the worker read: English by default, or the translation they chose; `identity_checked`) is stored as a
  **Biometric Consent** record, with who recorded it. Only encrypted templates are kept, in **Field Face Enrolment** (site encryption key; the templates field
  is readable by no role and keeps no version history). The photographs are not stored. **A second registration**
  (the worker already has a face enrolled with the current model, or HR uses the look-alike override) is kept apart
  (`pending_templates`, encrypted the same way) and is **not used for matching** until the project manager of the
  worker's site or an HR manager, other than the person who registered it, confirms it
  (`api.face_registrations_pending`, `api.face_registration_decide`; owner, 30 November 2026). Meanwhile the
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
  and the Field Attendance Manager: all), and the workers deployed on a site's project with where each face stands
  (`enrolled`, `enrol again`, `not enrolled`). HR and the manager see everyone; others only the workers they may
  enrol (their own team, or the site's workers for its approvers). The page **`/face-trial`**
  uses them to enrol a face and to show whom the server recognises (it records no attendance), until the mobile
  app has these screens; remove it then.
- **Withdrawal and leavers** (`api.face_withdraw(employee, reason)`, POST; and automatically when an employee is no
  longer Active or is deleted): the templates are deleted permanently (not kept in Deleted Documents); the consent
  record stays as evidence, marked Withdrawn or Ended.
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
- **Since 30 November 2026** (follow-ups to #185): a failed live-face reading (no number) at enrolment is refused like
  a print; the engine's failure in identification leaves its Error Log row (written after the rolled-back request; on a
  site whose deferred inserts stay queued, as on the test site (P66), the row may appear late or not at all);
  `/face-trial` exists only where face attendance is switched on.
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
  - **Genuine look-alikes (twins).** When enrolment finds the face already enrolled as another employee, HR or the
    Field Attendance Manager (who are told whom) may enrol anyway with `override_reason` (10 to 300 characters),
    after checking both identity documents ([SOP](../../docs/sop/field-face-enrolment-and-consent.md), step 5a). The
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
    the project manager picks the worker (the closest matches are offered) or rejects with a reason. The chosen
    worker must be one the capturing supervisor may record on that shift; an approver cannot decide their own
    capture or record themselves. `api.face_queue_mine(site)` shows a supervisor what became of their captures of
    the last three days.
  - **Photographs:** private; only the site's approvers and the capturing supervisor can read a queued capture.
    The queue's copy is deleted as soon as the capture is recorded (the attendance entry keeps its own). A rejected
    capture keeps its photograph for 30 days (owner, 26 November 2026), then only the record and the reason remain.
  - The workers used for matching are those deployed on the site's project at the time of upload; a match the
    capturing person may not record waits as Needs review with the reason.
- **Not yet built:** the capture and enrolment screens in the mobile app (take the photograph, call
  `face_identify` when online or `face_capture` when offline), and the live-person step on the phone (the server
  part is built, P125).

## Tests

- `tests/test_custom_hr.py` (offline)
- `tests/test_custom_hr_face.py` (offline: face matching rules, consent, engine slot, stored records)
- `tests/test_custom_hr_face_queue.py` (offline: who the queue acts for, who decides, photographs, the web screen)
- `tests/test_custom_hr_face_switch.py` (offline: the off switch, where it applies and where it never does)
- `tests/test_custom_hr_face_enrolers.py` (offline: who may enrol or remove a face)
- `tests/test_own_check_in.py` (offline: the person's own check-in)
- `tests/test_native_bootstrap.py` (offline, `bootstrap` run for real on a fake Frappe: one-shift sites, 403 for an
  account without access, `team_photo_required`, GET for the reading calls; P134)
- `tests/test_app_screens.py` (offline: Reject, the two site settings, `chosen_by`, the second registration, the
  agreement, `bootstrap`'s per-site fields)
- `tests/test_mobile_contract.py` (offline: the version handshake; fails when a mobile-facing function or field
  changes without the fingerprint)
- `tests/test_request_ids.py` (offline: a save sent twice is carried out once; an ID shows nobody what someone else
  did; a decision is made on the revision the person saw)
- `erpnext_drive_integrations/custom_hr/face_queue_integration_tests.py` (needs a live test site; rollback only)
- `tests/test_custom_hr_face_engine.py` (model pins and fetch; the live engine part runs in the ERP image)
- `erpnext_drive_integrations/custom_hr/test_checkout.py`
- `erpnext_drive_integrations/custom_hr/integration_tests.py` (needs a live test site)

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
  https://huggingface.co/datasets/HuMInGameLab/ControlFace10K

Upstream licenses are as published by each project; verify them at the pinned version before redistributing (LICENSES.md). This module's own code: open-source license not yet chosen by the owner (P35).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).
