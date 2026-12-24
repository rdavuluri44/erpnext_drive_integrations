# HR acting for someone (HR's work for other people)

**Decided (owner, 16 December 2026)** (#383, P282; the developer's R29 of 14 December 2026, the owner's
answers Q1-Q14 of 15 December 2026, the owner's agent's review of 16 December 2026). The owner said yes to the second
approver for leave allocations and to the three Desk rules (section 6), and accepted the risk that HR may change a
person's mobile and mail, because the person is mailed at once. Every text a person sees is in
[the texts, agreed as written](hr-writes-texts.md).

## 1. What it is for, and who uses it

HR (HR Manager, HR User) does a person's HR work for them on the key phone when the person cannot: asks for leave
for them and withdraws or cancels it, gives leave days, marks or corrects an office employee's day, and changes
their emergency contact, addresses, mobile and personal mail. HR Managers approve or reject leave days that wait for
a second HR manager. The same rules hold on the computer (the Desk), so nothing is easier there.

## 2. Setting it up from scratch (checklist)

1. The app is installed and **migrated** (`bench --site <site> migrate`): migrate adds the two Leave Allocation
   fields `custom_waits_second_approver` and `custom_second_approver_pending`. Before migrate the phone refuses to
   give leave days (`second_approver_not_ready`).
2. HR people have the role HR Manager or HR User, the key phone and a fingerprint (P217).
3. **HR people carry no "own Employee only" User Permission.** Frappe HR makes one when an Employee is linked to a
   user with "Create User Permission" ticked; with it, HR can read only its own record and every act for someone
   else answers `not_allowed` ("You may not act for this person."). Remove it for HR people (User Permission list,
   Allow = Employee). Found in the test round of 16 December 2026: the seed's HR users had it.
4. The owners are named in the site config `custom_hr_owners` (their records are never changed by HR).
5. Every employee's leave approver is set (the Employee's own, or the department's leave approvers).
   **Changed by #391 (17 December 2026): one's own record under another account** (`work_from_home.same_human`,
   used by #383's own-record and owner's-record checks and P174's work from home) is matched only through what HR
   keeps or the sign-in proves: the Employee's linked user; the user's login (its verified mail) written as a mail on
   the Employee record; or another Employee record linked to the user with the same mail or mobile. Never the User's
   own editable `email` or `mobile_no`: a user who copies someone's mobile into their own account is not that person
   (no `own_record` refusal, no block). An HR person with no Employee record is matched only by their login.
   An HR person needs an Employee record (with their mail and mobile) for their own record to be recognised under a
   second account; HR's own mobile written on another person's record is refused only through that Employee record.
   The same holds for the maker of a leave allocation held for a second HR manager (`hr_writes._same_person`): two
   sign-ins are one maker only through Employee records or the login, never because their own User mail or mobile
   match (a copied number would let the maker's twin be refused, or two people be one).
   **Changed by #391 (P283, 17 December 2026; the owner's rule that the approver on record decides):** who is a
   person's leave approver on record is now read as Frappe HR's `get_approvers` reads it, and only the person's own
   hand is skipped. (1) A leave approver the person set themselves in their own field is skipped, and their
   department's leave approver rows then count (before: nobody, so HR decided). (2) An HR person's own leave goes to
   their department's leave approver rows (before: HR write on Departments made it nobody, so HR decided). (3) The rows
   are dropped (HR decides) only when the person had a hand in them: added, changed or removed a row, disabled or
   moved their department or one above it, disabled a listed approver, or put themselves in the department. (4)
   Departments above count, disabled departments and users do not. One who shaped who approves never decides
   (`work_from_home.who_shaped`).
6. The owner decides two settings (owner-only, the admin settings page; SOP
   [phone app settings](../sop/phone-app-settings.md)):
   - `hr_attendance_on_phone` (no by default): yes lets HR mark and correct an office employee's day on the phone.
   - `leave_allocation_second_approver_days` (0, off, by default; 0 to 366): above this many days, counted as the
     employee's total, leave days wait for a second HR manager. SOP
     [second approver for allocations](../sop/hr-allocation-second-approver.md).
7. Check on the test site with made-up people (section 7), the setting at 0 and on.

## 3. The workflow

1. HR opens the person (HR's people list), reads their leave, days and contact details.
2. HR picks an act, fills the form, writes a reason (5 to 1,000 characters) and signs with the fingerprint.
3. The server checks the rules (section 4) and saves as the HR person: Frappe HR's own rules decide again.
4. The answer comes back in words. Without signal the act waits on the phone and is sent by itself for 24 hours; a
   late one says "Made offline at {time}".
5. A leave HR asked for waits for the person's leave approver, as any leave request. Leave days above the setting
   wait on the "Leave days waiting for a second HR manager" list for another HR Manager.

SOP: [HR acting for someone](../sop/hr-acting-for-someone.md).

## 4. The rules

| Rule | Code | Decided |
|:--|:--|:--|
| HR only; the employee must be readable by Frappe first; one answer for missing, unreadable or empty | `not_allowed` | owner's agent's review, 16 Dec |
| Never one's own record, under any account (linked user, mail or mobile) | `own_record` | R29, 14 Dec |
| Never the owners' records | `owner_record` | Q10 |
| Every write a signed decision with a reason, once per request ID | the signature's, `reason_needed` | Q1, Q8, Q12 |
| Never over newer data (the `modified` shown is sent back) | `changed` | R29 |
| Field workers' days only from the site's marking | `field_managed` | owner, 1 Dec |
| Days a submitted salary slip covers are not changed (a draft slip does not block) | `payroll_done` | Q9, Q14 |
| Marking days on the phone only while the owner's switch is yes; Work From Home only on an approved day | `hr_attendance_off`, `wfh_not_approved` | Q4 |
| A day saved with another status than asked is undone | `status_changed` | R29 |
| Only the seven contact fields; never bank, pay, salary, role, user or status | `field_not_allowed` | Q3 |
| One mobile, one person; one mail, one person | `mobile_taken`, `mail_taken` | Q13, M2 |
| A new mobile is not verified until the person verifies it | `number_check_needed` | Q3 |
| The maker of a leave for someone never approves it | `raised_by_you` | Q11 |
| Nobody makes a leave for someone whose leave approver they are | `you_are_their_approver` | M1 |
| Leave days above the setting wait for a second, different HR Manager; the total counts every positive ledger entry of every kind in the 12 months touching the period | `raised_by_you`, `not_pending` | Q5, Opus rechecks 1-8 |

All decided (owner, 16 December 2026; decision log, "HR's writes for other people"). Accepted risk (owner, 16 December
2026): HR may change a person's mobile and mail, so a dishonest HR person could redirect a sign-up; the mail to the
old addresses at once is the mitigation.

## 5. In the code

| What | Where |
|:--|:--|
| Calls | `custom_hr/api.py`: `hr_leave_apply`, `hr_leave_cancel`, `hr_leave_allocate`, `hr_leave_allocation_decide`, `hr_attendance_mark`, `hr_attendance_correct`, `hr_employee_contact`, `hr_employee_contact_save`; described in `custom_hr/API.md` "HR's work for other people" |
| The rules | `custom_hr/hr_writes.py` (`may_read`, `other_employee`, `not_own`, `leave_apply`, `leave_allocate`, `allocation_decide`, ...) |
| Settings | `custom_hr/app_settings.py`: `hr_attendance_on_phone`, `leave_allocation_second_approver_days` |
| Hooks | `custom_hr/hooks.py` (section 6) |
| The phone | `mobile-native/core/.../HrWrites.kt`, the HR screens in `mobile-native/app/.../DocListPage.kt` |
| Tests | `tests/test_custom_hr_hr_writes.py`, `tests/test_app_approvals.py`; phone: `HrWritesTest.kt`, `HrWritesScreenTest.kt` |
| Upstream register | HRMS-9 in `docs/upstream-customizations.md` |

## 6. On the computer: the hooks

These hold on the Desk, an import and the phone alike (installs, migrations, patches and the Administrator excepted
where noted in the code). Decided (owner, 16 December 2026): yes to the three Desk rules (one mobile or mail per
person, the contact-change mail, a leave approver never makes leave for their own approvees) and to the second
approver for allocations:

| Doctype, event | Hook | Does |
|:--|:--|:--|
| Employee, validate | `one_number_one_person` | refuses a mobile (last ten digits) another active Employee has, and a personal mail another active employee or another user has, on any save where it changes or the record becomes Active |
| Employee, validate | `tell_contact_changed` | a changed mobile or personal mail sends the mail "Your contact details were changed" to the person's old addresses (no new value, no name, no reason); not when the person changes their own |
| Leave Application, validate | `not_their_approver` | nobody makes a leave for someone whose leave approver they are |
| Leave Application, validate and before submit | `maker_never_approves` | the person who made a leave for someone never approves it |
| Leave Allocation, before submit | `second_approver_only` | above the setting, only a second HR Manager submits |
| Leave Allocation, validate / before insert | `keep_second_mark`, `carry_second_mark`, `assignment_links` | the mark stays; a waiting draft is changed only by its owner; links to a policy only through its assignment |
| Leave Policy Assignment, validate / before submit | `assignment_draft`, `assignment_rule` | judged as a whole; above the setting saved by one HR Manager, submitted by another |
| Leave Ledger Entry, before insert | `ledger_rule` | every other way of adding days above the setting is refused |

## 7. Tried on the private test ERPNext (16 December 2026)

Made-up people only, everything rolled back; 44 checks with the setting at 0 and 50 with it at 10, all passing
(table in the pull request). The fingerprint itself is checked by `tests/test_presence_gates.py` (it does not apply
outside a web request).

## 8. SOPs and related guides

SOPs [HR acting for someone](../sop/hr-acting-for-someone.md), [second approver for
allocations](../sop/hr-allocation-second-approver.md), [work from home](../sop/work-from-home.md),
[phone app settings](../sop/phone-app-settings.md). Guides [phone app](phone-app.md),
[texts](hr-writes-texts.md).
