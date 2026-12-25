# HR acting for someone: every text, agreed by the owner

**Status:** agreed as written (owner, 16 December 2026; #383, P282), except section 7a (#391, added after 16 December
2026), which waits for the owner's agreement (one table posted on #391, 20 December 2026 (comment 7887734997)) · **Last reviewed:** 19
December 2026

Every sentence a person sees for HR's work for other people: on the phone (`mobile-native`, `core/HrWrites.kt` and the
HR screens in `app/DocListPage.kt`), from the server (`custom_hr/hr_writes.py`, through `custom_hr/api.py`) and the
one mail. The wording is as it is in the code today; nothing here is new wording. Grouped by screen or call. The
workflow and the rules are in the guide [HR acting for someone](hr-writes.md).

How a refusal reaches the person: the server answers a sentence and a `code`. The phone shows its own sentence for
the code (section 9) where it has one; where its column says "server's", it shows the server's sentence. On the Desk
the person sees the server's sentence. `{...}` is filled in at the time.

## 1. The person's page (HR opens an employee)

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| The contact details are being read | Reading. | none |
| The person is HR's own record (any account) | This is your own record. Use My HR for your own. | none (no write offered) |
| The person is one of the owners | This is the owner's record. HR does not change it. | none (no write offered) |
| Anyone else, HR's writes on | none | Ask for leave for them · Give leave days |
| Also, while the owner's switch "HR marks and corrects days on the phone" is yes | Field workers' days come from the site's marking; a wrong one is put right through Attendance exceptions. | Mark a day |
| Section headings | Leave · Attendance · Contact details | none |
| No leave requests | No leave requests. | none |
| No attendance days | No attendance days. | none |
| Contact rows (labels) | Emergency contact: name · Emergency contact: phone · Emergency contact: relation · Address now · Permanent address · Mobile number · Personal mail | none |
| A contact field is empty | Not given | none |
| Under the contact rows, HR's writes on | none | Change contact details |
| A list has more rows | none | Show more |

## 2. Ask for leave for them (`hr_leave_apply`)

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Page title | Leave for {person} | none |
| Kinds of leave | Kind of leave (heading); Reading. while read | one choice per kind |
| Dates (P314) | First day · Last day, each with its weekday and date under it | Today · Tomorrow · Pick a day |
| Half day | Half day: "One of the days is half a day." | switch |
| Which half day (P314) | Which day? | one choice per leave day, up to 14 days; longer leave: Pick a day, with "The half day must be one of the leave days." under the calendar |
| The leave's own reason | The leave's reason (optional) | text field |
| Note under the form | Their leave approver decides it, as any leave request. | none |
| HR's reason | Your reason (5 to 1,000 characters) | text field |
| Sending | none | Ask with your fingerprint |
| Confirmation line in the queue | Ask for {kind} for {person}, {dates}. Reason: {reason}. With a half day, after the dates: ", half day {date}", or ", half day" for leave of one day. | none |
| Checked on the phone first | Choose the kind of leave. · Choose the first and the last day. · The last day is before the first day. · Choose which day is the half day. It must be one of the leave days. · The leave's reason is too long: at most {n} characters. | none |
| Done | Leave request made. It waits for their leave approver. | none |

## 3. Withdraw or cancel a leave (`hr_leave_cancel`)

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| An Open request | Withdraw this request: {person} (title) | Withdraw this request with your fingerprint |
| A submitted (decided) leave | Cancel this leave: {person} (title); warning "This leave was decided. Cancelling it undoes it in the company system." | Cancel this leave with your fingerprint |
| Neither (decided, not submitted) | Nothing can be changed on this request here. | none |
| Confirmation line | {Withdraw this request / Cancel this leave}: {leave} of {person}, {dates}. Reason: {reason} | none |
| Done, withdrawn | Leave request withdrawn. | none |
| Done, cancelled | Leave cancelled. | none |
| Done already (a resend) | It was cancelled already. Nothing changed. | none |
| The answer cannot be read | The answer could not be read. Read the person again to see where it stands. | none |

## 4. Give leave days (`hr_leave_allocate`)

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Page title | Leave days for {person} | none |
| Kind of leave | Kind of leave (heading) | one choice per kind |
| Period (P314) | Period from · Period to, each with its weekday and date under it | Pick a day |
| Days | Days to give (whole or half days) | text field |
| Note | The company system checks the kind's own limits and any days already given for this period. | none |
| Sending | none | Give with your fingerprint |
| Confirmation line | Give {days} days of {kind} to {person}, {dates}. Reason: {reason} | none |
| Checked on the phone first | Choose the kind of leave. · Choose the first and the last day of the period. · The last day is before the first day. · Give between half a day and 366 days, in whole or half days. | none |
| Done, within the setting | Leave days given: {days} days of {kind}. | none |
| Done, above the setting | Leave days asked: {days} days of {kind}. Another HR manager approves them before they count. | none |

## 5. Leave days to approve (`hr_leave_allocation_decide`, HR Managers only)

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| List heading | Leave days waiting for a second HR manager | Show more |
| A row | {person}: {days} days of {kind} / {dates} · asked by {HR person} | opens the page |
| Page title | Leave days to approve | none |
| Note | The one who asked for them cannot approve them. | none |
| HR's reason | Your reason (5 to 1,000 characters) | text field |
| Deciding | none | Approve with your fingerprint · Reject with your fingerprint |
| Confirmation line | {Approve / Reject} {row}. Reason: {reason} | none |
| Done, approved | Leave days approved. They count now. | none |
| Done, rejected | Rejected: {reason}. Nothing was given; the request stays on record. (without a reason: Leave days rejected. Nothing was given.) | none |
| The maker tries | You asked for these leave days, so another HR manager approves them. | none |
| The answer cannot be read | The answer could not be read. Read the list again to see where it stands. | none |
| Comment left on a rejected allocation (Desk) | Rejected: {reason} | none |

## 6. Mark a day and correct a day (`hr_attendance_mark`, `hr_attendance_correct`)

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Page title | Mark a day for {person} | none |
| Day (P314) | Day, with its weekday and date under it. Under the calendar: A day in the future cannot be marked. | Today · Yesterday · Pick a day |
| Status | Status (heading) | Present · Absent · Half Day · Work From Home |
| Note | Field workers' days come from the site's marking; a wrong one is put right through Attendance exceptions. | none |
| Sending | none | Mark with your fingerprint |
| Confirmation line | Mark {day} as {status} for {person}. Reason: {reason} | none |
| Checked on the phone first | A day in the future cannot be marked. · Choose Present, Absent, Half Day or Work From Home. | none |
| Done | Day marked: {status}. | none |
| Correct: page title | Correct this day: {person} | none |
| Correct: status | The right status (heading) | the other statuses |
| Correct: no status chosen | Choose the right status. | none |
| Correct: sending | none | Correct with your fingerprint |
| Correct: confirmation line | Correct {day} of {person} to {status}. Reason: {reason} | none |
| Correct: done | Day corrected to {status}. | none |

## 7. Change contact details (`hr_employee_contact`, `hr_employee_contact_save`)

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Page title | Contact details of {person} | the seven fields of section 1 |
| Note | Bank and pay are not changed here. A new mobile number must be verified again by the person. | none |
| Sending | none | Save with your fingerprint |
| Confirmation line | Change the contact details of {person}. Reason: {reason} | none |
| Checked on the phone first | One of the values is too long. · Nothing was changed. · The mobile number needs 10 to 15 digits. · This mail address cannot be used. Check it. | none |
| Done | Contact details saved. | none |
| Done, the mobile changed | Contact details saved. The new mobile number is not verified yet: ask them to open More, Verify my number, on their phone. | none |

### 7a. Link to this user again (`hr_employee_relink`, the HR Head only; #391)

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| On the person's page (only when the server answers `may_relink`: an account the owner named, a linked user, not their own or an owner's record; any status) | none | Link to this user again |
| Page title | Link {person} to their user again | none |
| Note | A staff record counts for HR's requests only when the HR Head or the admin linked it to its user. Check that this is {person}'s own user, then link it again. | none |
| The link shown | Linked user: {account id} · ✓ Counts now: yes / ! Counts now: no · Linked by: {account id} (or Not known) · ✓ Account: enabled / ! Account: disabled · Other staff records of this account: {ids} (or None) | none |
| Sending | none | Link again with your fingerprint |
| Confirmation line | Link {person}'s staff record to their user again. Reason: {reason} | none |
| Done | Link set again. Their staff record now counts for HR's requests. | none |
| No user on the record (`no_user_linked`) | This staff record has no user linked. Ask the admin to set this person's user first. | none |
| The account changed since the page was read (`changed`) | This changed meanwhile. Read it again, then decide. | none |
| Not the HR Head (`not_allowed`) | Only the HR Head or the admin links a staff record to its user. | none |
| A named account without an HR role (`not_allowed`; it links on the computer instead) | Only HR does this. | none |
| On the computer: an account on the owner's list is renamed, merged, or deleted, or another is renamed onto it (`not_allowed`, anyone, the Administrator too) | This account is on the owner's list of accounts that link staff records, so it is not renamed or deleted. Ask the owner to take it off the list first. | Frappe's OK |

## 8. Every write: the reason, the fingerprint, no signal

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| HR's reason too short (phone) | Give a reason of at least five characters, not counting spaces. | none |
| Kept on the phone (no signal, lost answer) | Saved on this phone, made at {time}. It will send by itself. | none |
| Sent later from the queue | Sent: {what}, made at {time}. | none |
| The server already had it | Sent: {what}. The company system already had it. | none |
| The server says it was made offline | {done text} Made offline at {time}. | none |
| Activity Log line (server) | {what} (phone says made offline at {time}) | none |

## 9. Refusals, by code

| Code | Situation | Phone shows | Server's sentence |
|:--|:--|:--|:--|
| not_allowed | not HR | server's | Only HR does this. |
| not_allowed | the employee is missing, unreadable or empty (review of #383) | server's | You may not act for this person. |
| not_allowed | Frappe refused permission | server's | {Frappe's sentence}, or: You are not allowed to do this. |
| not_allowed | deciding leave days, not an HR Manager | server's | Only an HR manager approves leave days. |
| not_found | an active employee was not found | This is not found any more. Read the person again. | This employee is not found or not active. |
| not_found | leave request / allocation / day not found | same | This leave request is not found. · This leave allocation is not found. · This attendance day is not found. |
| own_record | HR's own record | This is your own record. Use My HR for your own. | This is your own record, or your Employee record shares its mobile or mail. Another HR person can do this. |
| owner_record | an owner's record | This is the owner's record. HR does not change it. | This is the owner's record. HR does not change it. |
| field_managed | a field worker's day | This worker's attendance comes from the site's marking. Use Attendance exceptions. | This worker's attendance comes from the site's marking. Use Attendance exceptions. |
| attendance_exists | the day has a record | This day already has an attendance record. Correct that day instead. | This day already has an attendance record ({record}). Correct that one. |
| not_submitted | correcting a draft day | Only a submitted day can be corrected. | Only a submitted day can be corrected here. |
| nothing_to_do | the same status, no change | Nothing changed: it is already so. | This day already has this status. · Nothing changed. |
| changed | someone changed it meanwhile | This changed meanwhile. Read it again, then decide. | This changed meanwhile. Read it again. |
| leave_decided | decided, not submitted | This request was decided meanwhile. Read the person again. | This leave request was decided but not submitted. Ask its leave approver. |
| leave_type_needed | no kind | Choose the kind of leave. | Choose the kind of leave. |
| leave_dates_needed | no dates | Choose the first and the last day. | Choose the first and the last day. · Choose the first and the last day of the period. |
| leave_dates_invalid | dates wrong | These dates cannot be used. Check the first and the last day and the half day. | The last day is before the first day. · Choose the half day within the leave. |
| leave_approver_invalid | approver not on record | This person's leave approver is not set up rightly. Set their leave approver first. | This leave approver is not the employee's on record. Leave it out to use theirs. |
| you_are_their_approver | HR is their leave approver | You are their leave approver. Ask another approver to be set first, or let the person ask themselves. | same |
| day_invalid | no day, or a future day | Choose today or an earlier day. | Choose the day. · A day in the future cannot be marked. |
| status_unknown | another status | Choose Present, Absent, Half Day or Work From Home. | same |
| hr_attendance_off | the owner's switch is no | Marking days on the phone is switched off by the owner. Mark it on the computer's Attendance screen. | Marking days on the phone is switched off by the owner. Use the Attendance screen on the computer. |
| wfh_not_approved | Work From Home without an approved request | This day has no approved work-from-home request, so it cannot be Work From Home. | This day has no approved work-from-home request, so it cannot be marked Work From Home. |
| payroll_done | a submitted salary slip covers the day | Payroll for these days is done, so they cannot be changed here. Ask the owner. | Payroll for these days is done (a submitted salary slip covers them), so they are not changed here. Ask the owner. |
| status_changed | Frappe HR saved another status | The company system would save this day with another status, so nothing was changed. Read the person again. | The company system saved this day as {saved}, not {asked}, so nothing was changed. Read the person again. |
| field_not_allowed | a field outside the seven | Only the emergency contact, the addresses, the mobile number and the personal mail can be changed here. | Only the emergency contact and the addresses can be changed here. |
| too_long | a value too long | One of the values is too long. | The field {field} is longer than {n} characters. |
| mobile_invalid | not 10 to 15 digits | The mobile number needs 10 to 15 digits. | same |
| email_invalid | not a mail address | This mail address cannot be used. Check it. | The mail address cannot be used. Check it. |
| mobile_taken | another active employee has it | Another employee already has this mobile number. One number belongs to one person. | Another active employee has this mobile number. One number belongs to one person. |
| mail_taken | another employee has it | server's | Another employee or user already has this mail address. One address belongs to one person. |
| mail_taken | an unlinked sign-in has it | server's | This mail belongs to an existing sign-in; link that sign-in to the employee first. |
| days_invalid | not half a day to 366, in halves | Give between half a day and 366 days, in whole or half days. | Give between half a day and 366 days, in halves. |
| raised_by_you | the maker decides a leave | You asked for this leave for them, so someone else decides it. (approvals list: "... Nothing was decided.") | You asked for this leave for them, so someone else approves it. |
| raised_by_you | the maker decides leave days | You asked for these leave days, so another HR manager approves them. | same |
| raised_by_you | one who changed the draft decides | server's | You changed this draft, so another HR manager approves it. |
| not_pending | decided meanwhile, or not above the setting | These leave days were decided meanwhile. Read the list again. | This leave allocation is not waiting for a second HR manager. |
| decision_unknown | neither approve nor reject | The company system could not read this decision. Nothing was changed. Update the app. | Choose approve or reject. Update the app. |
| second_approver_not_ready | the update is not finished | Leave days cannot be given on the phone until the company system is updated. Ask the admin. | same |
| reason_needed | reason under 5 characters | Give a reason of at least five characters, not counting spaces. | Say why, in at least 5 characters. |
| reason_too_long | over 1,000 | Keep the reason under 1,000 characters. | same |
| hr_invalid | the app sent something unreadable | The company system could not read this. Nothing was changed. Update the app. | The request cannot be read. Update the app. · The reason cannot be read. Update the app. · The field {field} cannot be read. Update the app. · The date {field} cannot be read. Update the app. · Nothing to change was sent. Update the app. · The leave's reason is longer than 2000 characters. |
| refused | a rule of Frappe HR's | server's | {Frappe HR's sentence}, or: Frappe HR did not accept this. |
| try_again | two people at the same moment (Desk only) | (the phone resends by itself) | This employee's leave changed at the same moment. Try again. |

## 10. On the computer (the Desk): the rules that hold on every path

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Employee saved with another active employee's mobile | Another active employee has this mobile number. One number belongs to one person. | Frappe's OK |
| Employee saved with another's mail / an unlinked sign-in's mail | (as `mail_taken` above) | Frappe's OK |
| A leave made for someone whose leave approver you are | You are their leave approver. Ask another approver to be set first, or let the person ask themselves. | Frappe's OK |
| The maker approves a leave they made for someone | You asked for this leave for them, so someone else approves it. | Frappe's OK |
| Allocation above the setting, submitted by its maker | You asked for these leave days, so another HR manager approves them. | Frappe's OK |
| ... by one who only changed it | You changed this draft, so another HR manager approves it. | Frappe's OK |
| ... by an HR User | Only an HR manager approves leave days. | Frappe's OK |
| Days added to a given allocation above the setting | Leave days above the limit are not added to a given allocation, by "Allocate leaves" or a Leave Adjustment. Cancel the allocation and amend it with the larger amount, so a second HR manager approves it. | Frappe's OK |
| "Allocate leaves" dated before the allocation | Give these days with a start date inside the allocation. | Frappe's OK |
| Days that belong to no allocation | These leave days belong to no leave allocation. | Frappe's OK |
| Days that do not match their allocation | These leave days do not match their leave allocation (employee, kind of leave or dates). Open the allocation again and retry. | Frappe's OK |
| A waiting draft changed by someone else | Only the HR person who made this draft changes its days, kind of leave, period or employee. Approve or reject it as it is. | Frappe's OK |
| A draft's owner changed | Who made this draft cannot be changed. | Frappe's OK |
| The second-approver mark taken off | This leave allocation is under the second-approver rule. | Frappe's OK |
| An allocation linked to a policy by hand | A leave allocation is linked to a leave policy assignment only by that assignment. Leave the policy, the assignment and the earned-leave schedule empty. | Frappe's OK |
| An amended or topped-up allocation from an assignment | This allocation came from a leave policy assignment. Cancel the assignment and make a new one. | Frappe's OK |
| Leave Policy Assignment above the setting, by its maker | These leave days are above the limit. Save the assignment; another HR manager submits it. | Frappe's OK |
| ... from the Leave Control Panel | These leave days are above the limit. Create this assignment by hand and save it; another HR manager submits it. | Frappe's OK |
| A draft assignment changed by someone else | Only the HR person who made this assignment changes its policy, employee or dates. Submit it as it is, or ask them. | Frappe's OK |
| Two people at the same moment | This employee's leave changed at the same moment. Try again. | Frappe's OK |
| Allocation fields (labels) | Made on the phone under the second-approver rule · Waits for a second HR manager | none (read only) |

## 11. The mail "Your contact details were changed"

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Someone else changed a person's mobile or personal mail (phone, Desk or import); sent to their old personal mail, company mail and sign-in mail | Subject: Your contact details were changed. Body: Your contact details in the company system were changed by HR. If you did not ask for this, tell HR at once. | none |

## 12. The owner's settings

| Setting | Label | Help text |
|:--|:--|:--|
| `hr_attendance_on_phone` (no) | HR may mark and correct an employee's day on the key phone (phone: "HR marks and corrects days on the phone") | while no, hr_attendance_mark and hr_attendance_correct are refused (hr_attendance_off) and the app offers neither; HR marks days in its Attendance screen |
| `leave_allocation_second_approver_days` (0) | Leave days above which a second HR manager approves an allocation | 0 is off; above it, a leave allocation made on the phone stays a draft until another HR Manager approves it with their own signed decision; its maker never approves it |
| `hr_link_trusted_users` (empty) | Accounts whose link of an Employee record to a user counts | empty by default: only the Administrator; name the HR Head's account; a link set by anyone else, or by the person themselves, does not count for HR's requests (link_untrusted) until such an account sets it again; a disabled account never counts |
| `hr_link_stamp_since` (empty, set once at install; owner only after that) | Staff records made before this time keep their old link reading | set once when the link stamp was installed; records made before it are listed in the release report and linked again |

For the owner: two server sentences are older than the decisions and differ from the phone's (`field_not_allowed`
still names only the emergency contact and the addresses; `hr_attendance_off` says "Use the Attendance screen on the
computer"). The phone shows its own. Say if the server's should follow.
