# HR's requests for other people: every new text, agreed by the owner

**Status:** agreed as written (owner, 16 December 2026; #391, P283), except the texts marked **(w)**: added after
16 December 2026 and waiting for the owner's agreement (one table posted on #391, 20 December 2026 (comment 7887734997)); only `no_employee`
and `link_untrusted` of the later texts are agreed · **Last reviewed:** 19 December 2026

Every sentence a person sees that HR's requests for other people add: on the phone (`mobile-native`,
`core/HrRequests.kt` and `app/HrRequestsScreen.kt`, with the two buttons and the person's page in
`app/DocListPage.kt`), from the server (`custom_hr/hr_requests.py`, through `custom_hr/api.py`) and on the Desk. The
wording is as it is in the code today; nothing here is new wording. Grouped by screen or call. Texts that #383 already
has (the reason field, the signing sentences, "Reading.", "Show more", "You may not act for this person.", "This is your
own record...") are in [HR acting for someone: the texts](hr-writes-texts.md) and are not repeated. The workflow and the
rules are in the guide [HR's requests for other people](hr-requests.md).

How a refusal reaches the person: the server answers a sentence and a `code`. The phone shows its own sentence for
the code (section 8) where it has one; where its column says "server's", it shows the server's sentence. On the Desk
the person sees the server's sentence. `{...}` is filled in at the time.

The rules behind these texts are decided (owner, 16 December 2026): the computer-side rules (section 9) are kept for
every Compensatory Leave Request and Attendance Request. **Who approves a request HR made: decided (owner, 16
December 2026, option (a); P283)**: the person's approver on record (HR when they have none, and for a shift). The
texts marked "(a)" below are new or changed for it.

## 1. HR's home, "People in HR"

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| The server has HR's requests | none | Requests waiting for a decision |

## 2. A person's page (HR opens an employee): their requests

Shown under their leave, attendance and contact details, in this order, only where the server has HR's requests and the
person is not HR's own or an owner's record.

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Section heading, day off for holiday work | Day off for holiday work | Ask for a day off for holiday work |
| Section heading, on duty or work from home | On duty or work from home | Ask for on-duty or work-from-home days |
| Section heading, shift | Shift | Give a shift |
| Nothing of that kind | None. | none |
| A request's row, day off for holiday work | Title: Day off for holiday work: {kind of leave}. Line: {days} · {state} | open the request |
| A request's row, attendance request | Title: On duty, or Work from home. Line: {days} · {state} | open the request |
| A request's row, shift | Title: Shift: {shift}. Line: {days} · {state}; a shift without an end says "from {day}, no end" | open the request |
| The state on a row | Waiting for a decision · Approved · Closed | none |
| The state on a row's mark (never colour alone) | the same words, with an icon | none |

## 3. Ask for a request (`hr_request_make`)

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Page title | {Day off for holiday work, On duty or work from home or Shift}: {person} | none |
| Heading, day off for holiday work | Kind of leave | one choice per kind of leave that is a compensatory kind |
| Heading, attendance request | What kind of days | On duty (working away from the office) · Work from home (approved days only) |
| Heading, shift | Shift | one choice per shift |
| The choices are being read | Reading. | none |
| No kind or shift is set up | None set up in the company system yet. | none |
| Attendance request, a note | Field workers' days come from the site's marking, so they get no on-duty or work-from-home request here. | none |
| Dates (P314) | First day · Last day, each with its weekday and date under it. Under the calendar, not for a shift: Days in the future cannot be asked for here. | Today · Yesterday (a shift: Today · Tomorrow) · Pick a day |
| Shift: a last day is optional | Has a last day: "Off: the shift runs on until it is changed." | switch |
| Half day (not a shift) | Half day: "One of the days is half a day." | switch |
| Which day is the half day (when the days differ) (P314) | Which day? | one choice per day, up to 14 days; more days: Pick a day, with "Choose which day is the half day. It must be one of the days." under the calendar |
| Who decides, a day off for holiday work or an attendance request (a) | Their approver on record approves or rejects it (another HR person if they have none). You cannot decide your own request. | none |
| Who decides, a shift | Another HR person approves or rejects it. You cannot decide your own request. | none |
| The reason | the reason field and its problem line are #383's (5 to 1,000 characters) | none |
| Sign | none | Ask with your fingerprint |
| What the fingerprint is asked for | {Ask for a day off for holiday work, Ask for on-duty or work-from-home days or Give a shift} for {person}: {choice}, {days}. Reason: {reason}. With a half day, after the days: ", half day {date}", or ", half day" when it is one day. | the phone's fingerprint sheet |
| The days in that sentence | one day: its date; several: "{first} to {last}"; a shift without an end: "from {first}" | none |

Problems the phone finds before it sends (shown under the form; nothing is sent):

| Situation | Exact text |
|:--|:--|
| No kind of leave | Choose the kind of leave. |
| No choice of on duty or work from home | Choose On duty or Work from home. |
| No shift | Choose the shift. |
| A day is missing | Choose the first and the last day. |
| Last day before first | The last day is before the first day. |
| A day after today (not a shift) | Days in the future cannot be asked for here. |
| Half day outside the days | Choose which day is the half day. It must be one of the days. |

## 4. A request's page: withdraw or cancel

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Page title and lines | {the row's title} and {the row's line} | none |
| A waiting request | the state mark: Waiting for a decision | Withdraw this request with your fingerprint |
| An approved request | the state mark: Approved; "This request was approved. Cancelling it takes back what it gave in the company system." | Cancel this request with your fingerprint |
| What the fingerprint is asked for | {Withdraw this request or Cancel this request}: {title}, {line}. Reason: {reason} | the phone's fingerprint sheet |
| A closed request (read from the server) | the state mark: Rejected · Withdrawn · Cancelled (or Closed when the server cannot tell) | none |
| A closed request's reason | Reason: {HR's reason} | none |
| A closed request cannot be changed | Nothing can be changed on this request here. | none |

## 5. Requests waiting for a decision (the person's approver on record decides; HR when none, and for a shift)

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| Page title | Requests waiting for a decision | none |
| Note under the title | The one who asked for it cannot decide it. | none |
| Section headings | Day off for holiday work · On duty or work from home · Shift | none |
| Nothing of that kind | Nothing waiting. | none |
| A row | Title: {person}: {the request}. Line: {days} · Waiting for a decision | open the request |
| A request's page | as section 4, with the note "The one who asked for it cannot decide it." | Approve with your fingerprint · Reject with your fingerprint |
| A request's page, while who decides is read (a) | Reading. | none |
| A request's page someone else decides (a) | the phone's sentence for `why_not` (section 8), else "Someone else decides this request." | none (no buttons) |
| What the fingerprint is asked for | {Approve or Reject} {title}, {line}. Reason: {reason} | the phone's fingerprint sheet |

## 6. What the phone says after the signed act

| Situation | Exact text |
|:--|:--|
| A request was made (a) | Request made. It waits for a decision. |
| Approved | Request approved. |
| Rejected | Request rejected. It is kept with your reason. |
| Withdrawn | Request withdrawn. It is kept with your reason. |
| Cancelled | Request cancelled. It is kept with your reason. |
| Cancelled already | It was cancelled already. Nothing changed. |
| An answer the phone cannot read (decide) | The answer could not be read. Read the list again to see where it stands. |
| An answer the phone cannot read (cancel) | The answer could not be read. Read the person again to see where it stands. |
| An answer the phone cannot read (make) | The answer could not be read. |
| Kept on the phone without signal | #383's words ("Kept on this phone...", "Made offline at {time}") |

## 7. From the server: the sentences it answers

| Situation | Exact text | Where |
|:--|:--|:--|
| Not a kind handled here | This kind of request is not handled here. Update the app. | `kind_unknown` |
| A field cannot be read | The field {name} cannot be read. Update the app. · The date {name} cannot be read. Update the app. · The request cannot be read. Update the app. | `hr_invalid` |
| No kind of leave | Choose the kind of leave. | `leave_type_needed` |
| Not On Duty or Work From Home | Choose On duty or Work from home. | `kind_unknown` |
| No shift | Choose the shift. | `shift_type_needed` |
| A day missing | Choose the first and the last day. | `dates_needed` |
| Last day before first | The last day is before the first day. | `dates_invalid` |
| Half day outside the days | Choose the half day within the days. | `dates_invalid` |
| A day in the future | Days in the future cannot be asked for here. | `day_invalid` |
| Work From Home on a day without an approved request | {day} has no approved work-from-home request, so it cannot be asked as Work From Home. | `wfh_not_approved` |
| The same days already asked | This person already has such a request for these days ({request}). | `duplicate` |
| A field worker | This worker's attendance comes from the site's marking. Use Attendance exceptions. | `field_managed` |
| Neither approve nor reject | Choose approve or reject. Update the app. | `decision_unknown` |
| Decided meanwhile | This request was decided meanwhile. | `not_pending` |
| The maker decides (a) | You made this request, so another person decides it. | `raised_by_you` |
| One who only changed it decides (a) | You changed this request, so another person decides it. | `raised_by_you` |
| Another HR person decides when an approver is on record (a) | This person's approver on record decides this request. | `not_their_approver` |
| Nobody but the maker could ever decide it (at the make; on a waiting request's page as `why_not`) (a) (w) | Nobody else can decide this request yet: have an approver set for this person first. | `no_one_else_decides` |
| One who changed who approves for the person decides (the approver field or the department, a team change that moved the person's department, who disabled the approver, or who added or removed the department rows that supply them) (a) (w) | You changed who approves for this person, so another person decides this request. | `self_appointed_approver` |
| A Compensatory Leave Request or Attendance Request is deleted (any path, wherever made) (a) (w) | A request cannot be deleted. Withdraw it instead. | `not_allowed` |
| A Comment on a request discarded on the computer (a) | Withdrawn by HR. Reason: Discarded on the computer; no reason given there. (or "Rejected by HR. ..." when the one who decides discards it) | none |
| Someone neither HR nor the approver decides (a) | Only HR does this. | `not_allowed` |
| The maker is the person's only approver on record (a) | You are this person's only approver on record, so you cannot ask for them. Ask another HR person to ask, or have another approver set first. | `you_are_their_approver` |
| Withdrawn by someone who did not ask | Only the HR person who asked for this can withdraw it. If you decide it, reject it instead. | `not_allowed` |
| An HR user with no Employee record asks for or decides a day off or an attendance request (phone, Desk) | Your user has no employee record. Ask HR. | `no_employee` |
| ... whose Employee record's link was set by someone neither the HR Head nor the admin, or by themselves (a Shift Assignment's decider too) | Your employee record's link must be set by the HR Head or the admin. | `link_untrusted` |
| A change history who approves is read from is off (w) | Who decides this cannot be checked now: the change history of employees, users, departments or requests is switched off. Ask the admin to switch it on again. (phone: "Who decides this cannot be checked now: the change history is switched off. Ask the admin to switch it on again.") | `history_off` |
| "Made on the phone by" set or changed other than by the phone's make (w) | Who made this request is set by the phone and cannot be changed. Nothing was changed. | `not_allowed` |
| Payroll done | Payroll for these days is done (a submitted salary slip covers them), so they are not changed here. Ask the owner. | `payroll_done` |
| Changed meanwhile | This changed meanwhile. Read it again. | `changed` |
| Not readable, or not there | You may not act for this person. (the same sentence for a missing request, an unreadable one and an empty name: #383's) | `not_allowed` |
| Still being carried out | This request is still being carried out. Wait a moment and send it again. (the phone sends it again by itself) | `in_progress` |
| Frappe HR's own rule | {Frappe HR's sentence}, or: Frappe HR did not accept this. | `refused` |

## 8. What the phone says for each refusal code

Where the server's column differs, the phone shows its own.

| Code | When | Phone's sentence |
|:--|:--|:--|
| not_allowed, refused | no permission; a rule of Frappe HR's | server's |
| own_record | HR's own record | This is your own record. Another HR person can do this. |
| owner_record | an owner's record | This is the owner's record. HR does not change it. |
| raised_by_you (a) | the maker or one who changed it decides | You asked for this, so another person decides it. |
| (no code, a waiting request's page) (a) | `you_decide` false with `not_allowed` or a code the phone has no words for | Someone else decides this request. |
| not_their_approver (a) | not the person's approver on record | This person's approver on record decides this request. |
| self_appointed_approver (a) (w) | the caller changed who approves for the person | You changed who approves for this person, so another person decides this request. |
| no_one_else_decides (a) (w) | nobody but the maker could decide it (no approver on record, no other HR person) | Nobody else can decide this request yet: have an approver set for this person first. |
| you_are_their_approver (a) | the maker is the only approver on record | You are this person's only approver on record, so you cannot ask for them. Ask another HR person to ask. |
| not_found | the employee was readable but is no longer active (a request that is missing or unreadable gets `not_allowed`, never this) | This is not found any more. Read the person again. |
| not_pending | decided meanwhile | This request was decided meanwhile. Read the list again. |
| changed | changed meanwhile | This changed meanwhile. Read it again, then decide. |
| duplicate | the same days again | This person already has such a request for these days. Look at their requests first. |
| payroll_done | a salary slip covers the days | Payroll for these days is done, so they cannot be changed here. Ask the owner. |
| field_managed | a field worker | This worker's days come from the site's marking. Use Attendance exceptions. |
| wfh_not_approved | work from home without an approved day | One of these days has no approved work-from-home request, so it cannot be Work from home. |
| kind_unknown, decision_unknown, hr_invalid | the app sent something unreadable | The company system could not read this. Nothing was changed. Update the app. |
| leave_type_needed | no kind of leave | Choose the kind of leave. |
| shift_type_needed | no shift | Choose the shift. |
| dates_needed | a day missing | Choose the first and the last day. |
| dates_invalid | dates wrong | These dates cannot be used. Check the first and the last day and the half day. |
| day_invalid | a future day | Days in the future cannot be asked for here. |
| reason_needed | reason under 5 characters | #383's: Give a reason of at least five characters, not counting spaces. |
| reason_too_long | over 1,000 | Keep the reason under 1,000 characters. |

## 9. On the computer (the Desk): the rules that hold on every path

These rules ("the MD's rules") are decided: kept for every Compensatory Leave Request and Attendance Request, on every
path (owner, 16 December 2026); who decides follows the person's approver on record (option (a), owner, 16 December
2026), on the Desk too for requests made there (owner, 17 December 2026). The person sees the server's sentence from
section 7; Frappe's own dialog shows it with Frappe's OK as the only button. Rows marked (w) wait for the owner's
agreement of their wording.

| Situation | Exact text | Choices (buttons) |
|:--|:--|:--|
| The one who made a day off for holiday work or an attendance request submits it (form, list, import) | You made this request, so another person decides it. (a) | Frappe's OK |
| ... or one who only changed it | You changed this request, so another person decides it. (a) | Frappe's OK |
| The one it is for submits it | This request is for you, so another person submits it. | Frappe's OK |
| A request (made on the phone or the Desk) submitted, cancelled or discarded (a reject) on the Desk by another HR person when an approver is on record (a) | This person's approver on record decides this request. | Frappe's OK |
| ... by someone neither HR nor the approver (a) | Only HR does this. | Frappe's OK |
| ... by one who changed who approves for the person (a) (w) | You changed who approves for this person, so another person decides this request. | Frappe's OK |
| ... by someone with no Employee record linked to their user | Your user has no employee record. Ask HR. | Frappe's OK |
| ... by someone whose record's link does not count (a Shift Assignment too) | Your employee record's link must be set by the HR Head or the admin. | Frappe's OK |
| ... while a change history who approves is read from is off (w) | Who decides this cannot be checked now: the change history of employees, users, departments or requests is switched off. Ask the admin to switch it on again. | Frappe's OK |
| Someone deletes a day off for holiday work or an attendance request (w) | A request cannot be deleted. Withdraw it instead. | Frappe's OK |
| Someone sets or changes "Made on the phone by" (w) | Who made this request is set by the phone and cannot be changed. Nothing was changed. | Frappe's OK |
| Someone else changes what a waiting request asks for | Only the person who made this request changes what it asks for. Approve or reject it as it is. | Frappe's OK |
| An attendance request for a future day | Days in the future cannot be asked for here. | Frappe's OK |
| An attendance request for a field worker | This worker's attendance comes from the site's marking. Use Attendance exceptions. | Frappe's OK |
| Work From Home on a day without an approved request | (as section 7, `wfh_not_approved`) | Frappe's OK |
| An attendance request or shift on days payroll is done | Payroll for these days is done (a submitted salary slip covers them), so they are not changed here. Ask the owner. | Frappe's OK |

## 10. What is written down (read by people on the Desk)

| Where | Exact text |
|:--|:--|
| A Comment on a rejected request | Rejected by HR. Reason: {reason} |
| A Comment on a withdrawn request | Withdrawn by HR. Reason: {reason} |
| A Comment on a cancelled request | Cancelled by HR. Reason: {reason} |
| The Activity Log, a request made | hr-phone: request made {name}; content: request made {kind} {name} by {HR person}: {reason} |
| The Activity Log, approved | hr-phone: request approved {name}; content: request approved {kind} {name} by {HR person}: {reason} |
| The Activity Log, rejected, withdrawn or cancelled | hr-phone: request {rejected, withdrawn or cancelled} {name}; content as above |
| The same lines when the phone sent them late | "(phone says made offline at {time})" follows the action, as in #383 |
