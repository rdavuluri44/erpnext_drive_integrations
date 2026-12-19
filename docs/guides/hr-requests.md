# HR's requests for other people (day off for holiday work, attendance requests, shifts)

**Decided (owner, 16 December 2026)** (#391, P283, Q6 on #383; built on #383's HR writes). Every text a person
sees is in [the texts, agreed as written](hr-requests-texts.md).

**The owner's decisions (16 December 2026):** (1) who approves a request HR made: **decided (owner, 16 December 2026,
option (a); P283)**: the person's approver on record (section 4a), never its maker; HR only when they have none
(this replaces "another HR person", as first built); (2) the computer-side rules called "the MD's rules" (section 6) are kept for every Compensatory Leave
Request and Attendance Request, on every path.

## 1. What it is for, and who uses it

HR (HR Manager, HR User) asks, on the key phone, for another employee: a **day off for holiday work** (Compensatory
Leave Request), **on-duty or work-from-home days** (Attendance Request) or a **shift** (Shift Assignment). The request
is a draft. The person's approver on record approves or rejects it (another HR person when they have none, and for a
shift). This is [HR acting for someone](hr-writes.md) for three more
kinds of request, with the same rules.

## 2. Setting it up from scratch (checklist)

1. #383's setup is done first (its checklist in [HR acting for someone](hr-writes.md): migrate, HR people with no "own
   Employee only" User Permission, the owners in `custom_hr_owners`).
2. At least two HR people with the key phone and a fingerprint: the one who asks never decides it. Each person's
   approvers on record are set in the company system: the leave approver (for a day off for holiday work) and the
   shift request approver (for an attendance request), on the Employee or their department. The approver needs the
   key phone too.
3. The kinds of leave marked "is compensatory" (for the day off for holiday work) and the shifts exist in the company
   system. If none exist the screen says "None set up in the company system yet."
4. Work-from-home days (for "Work from home") are the approved work-from-home leave of the person (SOP
   [work from home](../sop/work-from-home.md)).
5. Check on the test site with made-up people: ask, approve, reject, withdraw and cancel one request of each kind.

## 3. The workflow

1. HR opens the person ("People in HR"), reads their requests under Leave, Attendance and Contact details.
2. HR taps "Ask for a day off for holiday work", "Ask for on-duty or work-from-home days" or "Give a shift", fills the
   form, writes a reason (5 to 1,000 characters) and signs with the fingerprint.
3. The server checks the rules (section 4) and saves a draft as the HR person: Frappe HR's own rules decide again.
4. The person's approver on record (another HR person when they have none, and for a shift) opens "Requests waiting
   for a decision", reads it and approves or rejects it with a reason, signed. Anyone else is refused.
   Approve is Frappe's Submit. Reject keeps the draft (Frappe's Discard) with the reason; nothing is deleted.
5. The HR person who asked withdraws a request not decided yet; an approved one is cancelled by the one who decides
   it (section 4a). Both are signed and kept with the reason.
6. A rejected, withdrawn or cancelled request says so on its page with HR's reason.

SOP: [HR's requests for other people](../sop/hr-requests-for-someone.md).

## 4. The rules

| Rule | Code |
|:--|:--|
| HR only; the employee must be readable first; one answer for a missing, unreadable or empty one | `not_allowed` |
| Never one's own record under any account, never an owner's | `own_record`, `owner_record` |
| Every write a signed decision with a reason, once per request ID, never over newer data | the signature's, `reason_needed`, `changed` |
| Only the person's approver on record decides (section 4a); HR only when they have none, and for a shift | `not_their_approver`, `not_allowed` |
| The one who asks is not the person's only approver on record | `you_are_their_approver` |
| The one who made or changed a request never approves, rejects or submits it | `raised_by_you` |
| Only the one who asked withdraws, from the very account that asked (an HR Manager too only if they asked) | `not_allowed` |
| An HR user with no Employee record linked to their user neither asks for nor decides a day off for holiday work or an attendance request (phone and Desk, checked at the insert too; only the user Administrator exempt) | `no_employee` |
| Only the one who decides it cancels an approved one; never the one who made or changed it | `not_their_approver`, `raised_by_you`, `self_appointed_approver` |
| Who approves is read from the change history of employees, users and departments; while one is off nobody decides a day off for holiday work or an attendance request | `history_off` |
| The same days for the same kind are not asked twice (shifts follow HR Settings "allow multiple shift assignments") | `duplicate` |
| No attendance request or shift on days a submitted salary slip covers (a day off for holiday work is allowed) | `payroll_done` |
| No attendance request for a field worker | `field_managed` |
| Work from home only on approved work-from-home days | `wfh_not_approved` |
| No day in the future (not a shift) | `day_invalid` |

## 4a. Who decides (decided: owner, 16 December 2026, option (a); P283)

| Request | Who decides on the phone | Frappe HR's field |
|:--|:--|:--|
| Day off for holiday work (Compensatory Leave Request) | the person's leave approver on record | Employee `leave_approver`, else the department's `leave_approvers` |
| On duty or work from home (Attendance Request) | the person's shift request approver on record (HRMS has no attendance approver; this is its nearest) | Employee `shift_request_approver`, else the department's `shift_request_approver` |
| Shift (Shift Assignment) | another HR person | none |

Never the one who made it. When the person has no approver on record (or set it themselves), another HR person (HR
Manager or HR User) decides. When one is on record, another HR person is refused (`not_their_approver`), an HR Manager
too. Someone neither HR nor the approver gets "Only HR does this." whether or not an approver exists. One who
changed who approves for the person (the approver field, set, moved or cleared, or the department; who disabled the
approver; who added, removed or changed the department rows that supply the approvers, traced in Department's history,
which this app switches on; who disabled the person's department or one above it, or moved one under another) does
not count and is refused (`self_appointed_approver`). So does who disabled an approver listed on the department's
rows. ERPNext v16 also disables a person's user by itself when their Employee record leaves Active (for example
marked Left); it saves that change as the one who changed the Employee's status, so it is traced to them.

**Known limit, at deploy:** Department's history starts when this is deployed. For an approver row made before, the
row's creator is counted, but Frappe may record a child row's creator as its department's creator, so existing rows
are not reliably traceable. The owner reviews the existing approver rows (leave approvers and shift request approvers
of every department) once at deploy. A request nobody but its maker
could ever decide (no approver on record and no other HR person, as in a company with one HR person) is refused when
it is made (`no_one_else_decides`): set an approver for the person first. "On record" follows HRMS's own
`get_approvers` (the departments above count too; disabled departments and users do not).

The same rule holds on the computer for every Compensatory Leave Request and Attendance Request, made on the phone or
on the Desk (the owner, 17 December 2026): the Desk's Submit, Cancel and Discard (hooks
`maker_never_submits`, `decider_only_cancels` and `decider_only_discards`, section 6). Discard is allowed to the one
who asked for it (a withdraw) and otherwise only to the one who decides it (a reject); Cancel only to the one who
decides it. An HR Manager has no extra right here (owner's agent's review of c15f519b, 17 December 2026: this replaces
the earlier "or an HR Manager" withdraw; see docs/decisions.md).

**What counts as the person's own hand** (owner's agent's review of c15f519b, 6): an approver the person set in their
own field, a department row they added themselves, or a department they put themselves in is skipped; the rest of
their department's approvers still count, also for an HR person's own request. **A department set when the Employee
was made** (4): its maker counts as having shaped who approves while that department's rows supply the approvers
(when the person's own field decides, or nobody is on record, the department does not matter).

**Made on the phone** is a read-only field on each request, "Made on the phone by" (`custom_made_on_phone_by`): set
by the phone's make only, never changed on any path (not copied: an amended request counts as made where the one
it amends was, through `amended_from`), filled at migrate for older requests from
the Activity Log line, which stays as more evidence.

**Joining only refuses** (owner, 17 December 2026): two accounts joined as one person (through any Employee record,
Left or inactive ones too) are refused more, never granted more. A withdraw (and a Desk discard that counts as one) is
the very account that asked only (`asked_it`: the request's owner or its "Made on the phone by"), so an old record
sharing a mail never lets a stranger withdraw a draft. Who has no Employee record linked to their user cannot be
told apart, so they neither ask for nor decide these two kinds (`no_employee`, "Your user has no employee record.
Ask HR."); only the user Administrator is exempt, never the System Manager role (owner's agent, 17 December 2026: a
second account with that role could otherwise decide its holder's own request).

**Whose link counts (owner, 17 December 2026, option (b); the owner's agent's review of 0b557e1a):** a staff
record's link to its user (the Employee's "User ID") is **stamped by the server** at every save that changes it
(`hr_writes.stamp_link`, Employee validate): two read-only fields, "User link as set" and "User link set by", which only
the server writes. The link counts only when the stamp equals today's User ID **and** the stamper is trusted: the
Administrator, or an account the owner named in `hr_link_trusted_users` (Phone App Settings, owner only; **named
accounts, never roles**: empty by default, the owner adds the HR Head's account; every change is a settings version)
that is **enabled** now. A write that skips the save's rules (history switched off and on, a server `db_set`, SQL)
leaves a stale stamp, so the link does not count (fail closed). A link the person stamped on their own record never
counts. Anyone else's link is refused with `link_untrusted` ("Your employee record's link must be set by the HR Head or
the admin."). An account newly put on the list must exist and be enabled; an account on the list is renamed (or merged
into, or another renamed onto it) only by the Administrator (`hr_writes.trusted_rename`). **Records made before the
stamp** (the owner-only setting `hr_link_stamp_since`, set once by the migrate that installs it and never moved by a
later migrate) keep their history until linked again: the newest change of User ID in their Version history, when
it set today's value, else the record's maker; the release report lists them. Records made after it are never read
from their maker.

**Link again on the phone:** on a person's page, only when the server answers `may_relink` (a trusted account, a
linked user, not their own or an owner's record; any status, a Left record too), the HR Head taps "Link to this user
again". The page shows the account, "Counts now: yes/no", "Linked by", whether the account is enabled and its other
staff records; the HR Head checks it is the person's own, writes a reason and signs (`hr_employee_relink`). The call
sends that account back (refused `changed` if the record holds another) and the server stamps it under the HR Head's
name, with a Comment and the Activity Log line (only the two stamp fields are written, so no other rule of the record
runs again). On the computer, saving the same User ID again changes nothing (the server stamps only a change of it):
link again on the phone, or clear the User ID, save, set it again and save.

**Trust follows the owner's list and the account now:** when an HR Head leaves (disabled) or is taken off the list,
every link they stamped stops counting; the new HR Head links them again (the report lists them). **System Managers
are fully trusted:** they can make API keys for any account (the HR Head's too), rename accounts and change any
record, so keep the System Manager role to the owner and the admin only. Jobs, integrations and anyone working as the
Administrator or with the HR Head's API key stamp trusted links too; only the owner's admin and the HR Head hold
those. **Accepted risk (the owner's):** a trusted HR Head can
link a second account of their own to another staff record; the owner holds that trust when naming the account.

**Before release (the owner's release condition, 17 December 2026):** "before #391 reaches production, we list every
production Employee whose user link was set by an untrusted account, and every admin or HR account with no Employee
record. The HR Head re-links them before the release, so nobody is blocked on day one." The list, by id only:
`bench --site <site> execute erpnext_drive_integrations.custom_hr.hr_requests.release_report` answers
`untrusted_links` (Employee ids whose link does not count), `unstamped_links` (made before the stamp, resting on their
history or maker: link them again on purpose), `without_employee` (enabled admin, HR and trusted accounts with no
Employee record), `approvers_refused` (approvers on record, Employee and Department leave and shift request
approvers, with no record or an untrusted link) and `staff_untrusted_count` (how many untrusted links belong to
ordinary staff, whose own requests will be refused until linked again).

**The same person under two accounts** is matched only through the Employee records HR keeps (the linked user, the
user's login written as a mail on the Employee record, or two Employee records with the same mail or mobile); never
through the User's own mail or mobile, also for one's own record (`work_from_home.same_human`; this changes #383's
and P174's matching too, see [HR acting for someone](hr-writes.md)). Two user accounts are never joined by their own mail or mobile
fields (a user edits their own mobile, and placeholder numbers are shared, so a copied number would make strangers
one person and block an approver; owner's agent's recheck of 8def14db). An HR person with no Employee record and a
second account cannot be told apart from another person: give every HR person an Employee record with their mail
and mobile.

**Merge order:** #391 merges together with, or after, the pull request that gives an approver on record without an
HR role the right to submit and cancel. Before it, a request whose only approver on record has no HR role cannot be
decided by anyone (HR is refused `not_their_approver`, Frappe refuses the approver).

**Leave too:** the reading of who is on record is shared with the Leave Application (P174, #383); see
[field attendance](field-attendance.md) (work from home) and [HR acting for someone](hr-writes.md) for that change.
Within one call the approvers and who shaped them are read once (`hr_requests._traced`).

**Change history:** who approves is traced in the version history of Employee, User and Department, which this app
switches on at every migrate. If someone switches one off, nobody decides a day off for holiday work or an attendance
request (`history_off`) until it is on again. **Known limit:** this is checked at the moment of deciding and only for
these two kinds: changes made while a history was off leave no trace, and a Leave Application's approvers (shared with
#383 and P174) are not refused while it is off (checking there would change who decides leave; not done here).

**An approver on record without an HR role** may approve, reject and cancel in the app and on the computer: the server
asks only that they decide it, and Frappe's own Submit and Cancel permission comes from the role below (P291).

On the phone a waiting request's page first reads who decides it (`hr_request_outcome`'s `you_decide`); HR who does
not decide it sees why, with no buttons, so nobody is asked for a fingerprint the server then refuses.

**The approver's role (P291; the owner's option 1, 17 December 2026; `custom_hr/approver_role.py`).** Frappe HR
v16.60.1 gives Submit and Cancel on these two kinds only to HR Manager and HR User (and System Manager on Attendance
Request). So the app gives a small role, **Request Approver**, by itself to everyone who is somebody's approver on
record (`hr_requests.approvers`: never the person, never one who shaped who approves) and holds neither HR role;
never to Administrator or Guest, never to a disabled user.

- **Rights:** read, write, submit and cancel on Compensatory Leave Request and Attendance Request only; no create,
  delete, amend, import, export, share or print. Write is there only because Frappe asks for it at every Submit and
  Cancel and at the Discard that rejects; only a draft's owner changes what it asks for (section 6), and no request is
  deleted.
- **Their own people only:** User Permission rows on Employee, for these two doctypes only, one per person they
  approve on record and one per Employee record of their own (they see their own requests, never decide them:
  `own_record`). Every such row carries the read-only tick "Given with the role Request Approver"; rows anyone else
  made are never touched. Because Frappe narrows by such rows only where some exist, and adds rows that apply to every
  doctype, the limit itself is our own: for a holder without HR Manager, HR User or System Manager, a list condition and
  a permission check (`approver_role.comp_off_query`, `attendance_request_query`, `has_permission`) allow only the
  employees of their marked rows and their own records, and nothing when there are none. This holds on the list, the
  form, REST, reports and the phone alike. On their people's requests a holder may only read, write, submit and
  cancel, even with the role Employee, whose HRMS rights (create, share, email, print, export, report) would
  otherwise join in; on their own requests Frappe's rules apply as before (`approver_role.ON_PEOPLE`).
- **Given and taken away by itself:** at every migrate, every day, and in the background (one job at a time, after the
  save; a change during a running sync makes it run again) whenever an Employee is saved or a Department (its approver
  rows) or a User is saved or deleted. The approvers of an employee who left keep it for that person's requests. A role
  named "Request Approver" given by hand is taken away at the next sync: the server alone gives it. Someone who stops being an
  approver on record, is given an HR role or is disabled loses the role and the rows at the next sync. One Activity
  Log line per grant or removal (`approver role given: <user>`, `approver role taken away: <user>`).
- **The role decides nothing by itself:** every Submit, Cancel and Discard still asks `may_decide`, so a role or a row
  left for a moment before the background sync is refused (`not_allowed`). HR stays refused while someone is on record.
- **An approved Attendance Request cancelled by a role holder:** Frappe HR's cancel also cancels the attendance it
  made, which needs Attendance's Cancel; the role has none, so `approver_role.cancel_own_attendance` cancels exactly
  those records first (as Frappe HR made them), after the decider check. Attendance linked to field evidence is still
  refused.
- **The phone:** `hr_request_outcome` also answers a role holder, for their own people (Frappe's read permission).
- **Known limits:** a User Permission on Department or Company that a role holder has (apply to all) still narrows
  what they see, as Frappe does; adding the role's permission makes Frappe keep these two doctypes' permissions in
  Custom DocPerm, so a later HRMS change to their standard permissions is not taken over by itself (upgrade check); a role holder's "Requests waiting for a decision" list on the phone's home is not
  built yet (they open a request from its alert or the Desk). Before deploying, merge this together with #391 or
  first (#391 alone leaves such requests undecidable).

## 5. In the code

| What | Where |
|:--|:--|
| Calls | `custom_hr/api.py`: `hr_request_make`, `hr_request_decide`, `hr_request_cancel`, `hr_request_outcome`; described in `custom_hr/API.md` "HR's requests for other people" |
| The rules | `custom_hr/hr_requests.py`; the helpers it shares with #383 (reason, own and owner's record, payroll, field worker, save, Activity Log, read permission) are `custom_hr/hr_writes.py`'s |
| Hooks | `custom_hr/hooks.py` (section 6) |
| The phone | `mobile-native/core/.../HrRequests.kt`, `mobile-native/app/.../HrRequestsScreen.kt`, the people screen in `DocListPage.kt` |
| The approver's role (P291) | `custom_hr/approver_role.py` (`install`, `sync`, `changed`, `cancel_own_attendance`) |
| Tests | `tests/test_custom_hr_hr_requests.py`, `tests/test_custom_hr_approver_role.py`; phone: `HrRequestsTest.kt` |
| Upstream register | HRMS-10 in `docs/upstream-customizations.md` |

## 6. On the computer: the hooks ("the MD's rules", decided by the owner, 16 December 2026)

These hold on the Desk, the list's bulk Submit, a workflow and an import alike. **Decided (owner, 16 December 2026):
kept for every Compensatory Leave Request and Attendance Request, on every path:** the maker never submits, the rules
of making one hold at every submit, and only the maker changes a waiting request; an employee's own Attendance Request
on the Desk is then submitted by another person. Who approves on the phone (the person's approver on record, HR
when none: section 4a; decided by the owner, 16 December 2026, option (a), P283) adds to these; they are unchanged.
Shifts keep the narrower rule (only a shift made on the phone):

| Doctype, event | Hook | Does |
|:--|:--|:--|
| Compensatory Leave Request, Attendance Request, before submit | `maker_never_submits`, `submit_rules` | the maker never submits; the rules of making one hold at every submit (future day, work from home, field worker, payroll); any request of the two kinds is submitted only by the one who decides it (section 4a; Desk-made too, owner, 17 December 2026) |
| Compensatory Leave Request, Attendance Request, on discard | `logged_discard` | a Desk discard (any request of the two kinds) leaves the same Comment and Activity Log line as the phone (withdrawn or rejected) |
| Compensatory Leave Request, Attendance Request, on trash | `never_deleted` | no request of the two kinds is deleted, wherever made (withdraw it instead) |
| Compensatory Leave Request, Attendance Request, before discard | `decider_only_discards` | any request of the two kinds: discarded by the one who asked for it (withdraw), else only by the one who decides it (section 4a) |
| Compensatory Leave Request, Attendance Request, before cancel | `decider_only_cancels` | any request of the two kinds is cancelled only by the one who decides it, never by one who shaped it or the person (section 4a) |
| Compensatory Leave Request, Attendance Request, Shift Assignment, validate | `mark_kept` | "Made on the phone by" is set by the phone only and never changed |
| Compensatory Leave Request, Attendance Request, Shift Assignment, validate | `owner_only_edits` | only the one who made a waiting request changes what it asks for |
| Attendance Request, before validate | `shift_sent` | tells Frappe HR's own fill of the shift from a change |
| Shift Assignment, before submit | `maker_never_submits` | a shift made on the phone is never submitted by its maker |
| Compensatory Leave Request, before submit and on submit | `comp_off_starts`, `comp_off_done` (#383) | marks Frappe HR's own days added on submit, so the leave-days limit of #383 does not stop them |

## 7. Tried on the test site

Not yet: this branch has been rebuilt on #383 and checked by the unit and repository checks only. The test-site round
(ask, approve, reject, withdraw, cancel, one of each kind, with the leave-days setting at 0 and on) is recorded in the
pull request before the owner merges.

## 8. SOPs and related guides

SOP [HR's requests for other people](../sop/hr-requests-for-someone.md); [HR acting for someone](hr-writes.md),
[work from home](../sop/work-from-home.md), [phone app](phone-app.md), [texts](hr-requests-texts.md).
