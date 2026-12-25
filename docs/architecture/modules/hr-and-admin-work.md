# HR and admin work on the phone (`custom-hr`)

Attendance, sites and presence have their own pages: [attendance](../attendance-and-face.md),
[sites](../sites-zones-maps.md), [sign-in](../sign-in-and-keys.md). Guides: [HR acting for someone](../../guides/hr-writes.md),
[HR's requests](../../guides/hr-requests.md), [roles and access](../../guides/roles-and-access.md). SOPs:
[phone app settings](../../sop/phone-app-settings.md), [correcting an approved day](../../sop/attendance-exception-review.md),
[admin on a computer](../../sop/admin-on-a-computer.md),
[work from home](../../sop/work-from-home.md).

## What it does for a person

Everyone asks for leave and sees their own pay details. HR does the same work for other people. The admin blocks a person,
gives roles and changes the app's settings, all from the phone. A setting can also be started on the computer's page
`/admin-computer` and is saved only when the same person confirms it on the key phone (P364).

## Entry files

- App: `MyHr.kt`, `HrRead.kt`, `HrWrites.kt`, `HrRequests.kt`, `AdminPhone.kt`, `AdminLists.kt`, `AdminConsole.kt`,
  `ComputerChange.kt` (core);
  `HrScreen.kt`, `HrRequestsScreen.kt`, `ApprovedDaysScreen.kt`, `ServerHr.kt`, `AdminPhoneScreens.kt`, `AdminConsoleScreen.kt`,
  `ComputerChangeScreen.kt` (reads the computer's code with `QrReader.kt`).
- Server, `custom_hr`: `leave.py`, `hr_writes.py`, `hr_requests.py`, `approver_role.py`, `pay_privacy.py`, `admin_phone.py`,
  `admin_tools.py`, `app_settings.py`, `computer_changes.py`, `work_from_home.py`.
- The computer's page: `www/admin-computer.html`, `www/admin_computer.py`, `public/custom_hr/admin-computer.js`.
- After an install or update: `settings_fill.py` asks each settings page what applies now and fills the empty boxes that have a
  default. Left out: a page never saved; Field Face Settings and Thin Client Profile Settings, which have their own step; Desk App
  Access and Mailbox Administration, which have no default; Cockpit Settings, whose one default is "off", as empty is.

## Server functions

`custom_hr.api.leave_apply`, `custom_hr.api.my_leave`, `custom_hr.pay_privacy.my_pay_details`;
`custom_hr.api.hr_leave_apply`, `custom_hr.api.hr_attendance_mark`, `custom_hr.api.hr_employee_contact_save`,
`custom_hr.api.hr_request_make`, `custom_hr.api.hr_request_decide`; `custom_hr.api.admin_users`,
`custom_hr.api.admin_role_set`, `custom_hr.api.admin_setting_set`, `custom_hr.api.person_block`; for the computer
`custom_hr.api.computer_list`, `custom_hr.api.computer_change_start`, `custom_hr.api.computer_change_status`,
`custom_hr.api.computer_change_cancel`; for the phone that confirms it `custom_hr.api.computer_change`,
`custom_hr.api.computer_change_stop`.

## Records

`Phone App Settings`, `Phone App Module Rule`, `Phone App Settings Version`, `Computer Change Request`; the rest are Frappe
HR's own: Employee, Leave Application, Leave Allocation, Attendance Request, Shift Assignment, Salary Slip.

## Kept on the phone

Copies of lists for reading, sealed; an admin change without an answer, until the app knows what became of it
([work kept offline](../offline-work.md)). A change started on the computer is never kept: only the open page asks again.

## Roles

Everyone for themselves; HR Manager and HR User for others; the approver on record decides; System Manager for the admin's part.

## Rules that must not be broken

- Whoever makes a request for someone never approves it (P282, P283).
- Pay records are seen by the person, the HR Head and the few the decision names (1 December 2026, decisions 13 and 26).
- An admin's change in the app needs the key phone, also when it is started on `/admin-computer` (P364). It counts only within its
  first minutes, and the app never says that it will send itself (22 December 2026). The ordinary settings pages of the Desk do not
  ask for the phone until the last part of P364 ([admin on a computer](../../sop/admin-on-a-computer.md), Rules).
- HR changes nothing in days that a submitted salary slip covers. That is asked again once the worker's record is locked (P24).
- Every setting has a default and limits, checked when it is saved (P141). An update fills an empty box that has a default, and it
  writes what applies, not always the default (23 December 2026).

## Tests

`tests/test_custom_hr_leave.py`, `tests/test_custom_hr_hr_writes.py`, `tests/test_custom_hr_hr_requests.py`,
`tests/test_custom_hr_approver_role.py`, `tests/test_custom_hr_app_settings.py`, `tests/test_admin_phone_jobs.py`,
`tests/test_admin_phone_tools.py`, `tests/test_computer_changes.py`, `tests/test_admin_computer_page.py`,
`tests/test_settings_fill.py`, `tests/test_work_from_home.py`; in the app `HrScreensTest.kt`, `AdminPhoneScreensTest.kt`,
`AdminListsScreensTest.kt`, `LateChangesTest.kt`, `ComputerChangeTest.kt`, `ComputerChangeScreenTest.kt`.

## What breaks if you change it

- **A setting's key or limits:** the start answer carries it to every phone, and the app has its own default for it.
- **A setting's default:** a box that was filled once keeps its value, so a new default reaches it only by a patch.
- **A new settings page** is added to `settings_fill.py` or named there.
- **The hooks on Frappe HR's records:** they hold for the Desk and imports too, not only for the phone.
- **`pay_hooks.py`** loads always, also with field attendance switched off.
