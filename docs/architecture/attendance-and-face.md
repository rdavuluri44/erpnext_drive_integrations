# Attendance and face

Guide: [field attendance](../guides/field-attendance.md). SOPs: [own check-in](../sop/own-check-in.md),
[team capture](../sop/team-capture.md), [attendance approval](../sop/attendance-approval.md),
[exceptions](../sop/attendance-exception-review.md), [face enrolment and consent](../sop/field-face-enrolment-and-consent.md),
[field phones](../sop/field-phones.md), [the face agreement](../sop/face-attendance-agreement.md).

## What it does for a person

They check in and out on their own phone, at their site. A supervisor marks the team by looking at faces, also without
signal. An engineer checks, a project manager approves, and HR gets the attendance. When an approved day was wrong, HR cancels
it or makes it a Half Day, and the worker sees which day it was.

## Entry files

- App, `core`: `Attendance.kt`, `TeamOffline.kt`, `FaceIdentify.kt`, `FaceRegistration.kt`, `FacePhone.kt`,
  `FaceQueue.kt`, `HeldFaces.kt`, `OwnFace.kt`, `Exceptions.kt`, `ApprovedDays.kt` (HR cancels a wrong approved day),
  `TeamRequests.kt`.
- App, Android: `AttendanceScreen.kt`, `TeamScreen.kt`, `ExceptionsScreen.kt`, `ApprovedDaysScreen.kt`, `ServerAttendance.kt`;
  the camera of the own check-in: `FaceCamera.kt`, `CheckInScan.kt` (the ring), `CheckInVoice.kt` (the spoken steps on a phone
  without the face files); the face part: `FaceKit.kt`, `FaceCheck.kt`, `PhoneFaces.kt`, `TeamMarks.kt`, `OwnFaceKeep.kt`.
- Server, `custom_hr`: `service.py` and `domain.py` (attendance), `access.py` (who belongs to which site), `teams.py` and
  `approval_rules.py` (who approves what), `checkout.py`, `attendance_exception.py`, `work_from_home.py`; faces:
  `face_service.py`, `face_auraface.py` (the models), `face_phone.py` and `face_sync.py` (offline phones),
  `face_queue.py`, `face_crypto.py`, `attestation.py`, `own_face.py`.

## Server functions

- Own: `custom_hr.api.self_check_in`, `custom_hr.api.self_check_out`, `custom_hr.api.check_in_cue`,
  `custom_hr.api.self_correct`, `custom_hr.api.my_attendance`.
- Team: `custom_hr.api.team`, `custom_hr.api.save_capture`, `custom_hr.api.submit`, `custom_hr.api.verify`,
  `custom_hr.api.review`, `custom_hr.api.review_many`, `custom_hr.api.hr_confirm`.
- Problems and corrections: `custom_hr.api.attendance_exceptions`, `custom_hr.api.attendance_exception_review`,
  `custom_hr.api.attendance_exception_record_day`; an approved day taken back: `custom_hr.api.attendance_days_approved` (HR's
  list), `custom_hr.api.attendance_day_cancel`, `custom_hr.api.attendance_day_cancelled` (the worker's own day).
- Faces on the phone: `custom_hr/face_api.py`. What each takes and answers: `custom_hr/API.md`.

## Records

`Field Attendance Entry` (one person, one shift), `Field Site`, `Field Site Member`, `Field Worker Assignment`,
`Field Shift Allocation`, `Field Team Request`, `Field Attendance Exception`; faces: `Field Face Enrolment`,
`Biometric Consent`, `Field Face Capture`, `Field Face Attempt`, `Field Face Phone`, `Blocked Face`. The result is the HR
app's own Attendance.

## Kept on the phone

Unsent check-ins (sealed, sent later: [work kept offline](offline-work.md)); on a phone that marks teams, the sealed
faces of its sites (`PhoneFaces.kt`), the unsent marks (`TeamMarks.kt`) and the downloaded face models; the person's own
face for the check-in hint, after their yes (`OwnFaceKeep.kt`). All of it goes with the wipe.

## Roles

Supervisor marks, engineer (Verifier) checks, project manager (Approver) decides, HR Exec works for one project, HR Head
for all. The HR Exec of the site or the HR Head takes a wrong approved day back. The admin sets the settings. The names and rights are in the guide and in `custom_hr/access.py`.

## Rules that must not be broken

- Field attendance is by face at every site; marking by hand is a small, watched allowance (P155).
- The server checks every face again when an offline phone sends its marks (P135).
- Face templates are encrypted on the server and no role can read them (P95).
- A made-up location is refused, for the own check-in and for a team mark (P136).
- A project manager approves and never marks or registers; nobody approves their own work (P155, P159).
- No sending back: a rejection opens an exception (P156).
- An approved day is taken back only by HR's own act on the key phone, never by a project manager, the worker or whoever marked or
  checked the worker that day, and only until payroll. The entry, its approval and its photo stay, the state becomes Cancelled, and the worker is told (P24).
- The list HR picks the day from holds the worker, the site, the date, the shift and the state, no photo and no place (P24).
- The server's clock and rules decide; the phone sends when and where, never the result. The tick at the own check-in comes only
  with the server's answer, and on silent or vibrate the voice speaks the steps, never the result (P381).

## Tests

`tests/test_custom_hr.py`, `tests/test_own_check_in.py`, `tests/test_custom_hr_teams.py`,
`tests/test_custom_hr_exception.py`, `tests/test_attestation.py`, `tests/test_check_in_photo_digest.py`,
`tests/test_checkout_lock_order.py`, `tests/test_team_tasks_inbox.py` (the worker's notice) and the `tests/test_custom_hr_face*.py` files; in the app `AttendanceTest.kt`,
`AttendanceScreensTest.kt`, `FacePhoneTest.kt`, `FaceIdentifyTest.kt`, `TeamOfflineTest.kt`, `ExceptionsTest.kt`,
`ApprovedDaysTest.kt`, `ApprovedDaysScreenTest.kt`, `CheckInScanTest.kt`, `CheckInVoiceTest.kt`.

## What breaks if you change it

- **`Field Attendance Entry`, `Field Face Capture`:** their fields are part of the contract (`custom_hr/contract.py`), and
  approvals, the Inbox, exceptions and HR's attendance read them.
- **A state of an entry, or a kind of exception:** the day's check-in, a second mark of the same shift, the team list and the
  phone's lists all ask for it by name. An older app cannot read a new kind, so the server sends it only to an app that asks.
- **The word of the cancelled day's notice** stands in `notifications/rules.py`: the Inbox lets that notice through by it, and
  the app (`Notices.kt`) opens the day by it.
- **A sentence the check-in's camera shows** needs its sound (`mobile-native/tools/make_check_in_sounds.py`), or it is only shown.
- **`custom_hr/access.py`:** teams, faces, zones, photos and phone sign-up ask it who belongs to a
  site. Chat rooms read the site's members themselves (`chat_rooms/sync.py`), so a change there does not follow by itself.
- **The face model or its match line:** phone and server must use the same model; the faces on every phone are made
  with it, so they are made again.
- **`self_check_in`:** also sent by the locked phone with the send-only token, under a signature over its fields.
- **The own check-in:** decisions are tied to the day's check-in (P173), so a change here can also stop approvals.
