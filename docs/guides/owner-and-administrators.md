# The owner and the administrators (P398)

**State:** the server's part is built (25 December 2026), not released and not on the test site. **The phone app's screens do not exist
yet;** they are the app's side. Until they do, none of the steps below can be done by a person. Tried with unit tests and stand-ins only
(section 7). Development is assisted by AI agents.

## 1. What it is for, and who uses it

One person owns the system, and administrators run it. This guide says who may give and take those two roles, what an administrator can do
to another one, and how the owner comes back after losing their phone.

| Role | Does |
|:--|:--|
| Owner | passes ownership on; adds and removes administrators; lifts a pause; holds the security settings. Does no administration, unless they are an administrator too (they may add themselves) |
| Administrator | runs the system: people, computers, settings. In the business system: a person with the role System Manager |
| Operator | has full access to the server. The last resort, and the one thing these rules cannot bind |

## 2. Setting it up from scratch

1. **Clean up first.** List everyone who holds System Manager, service accounts too. Each one counts as an administrator and in the vote
   (section 3). Take the role from those who should not have it **before** the release: afterwards only the owner can, on the phone.
2. **A new site, in this order:** (a) install the site and the apps; (b) run Frappe's setup wizard as the built-in Administrator: it makes the first administrator; (c) only then
   `operations/bootstrap.py configure`, which turns single sign-on on and makes the administrator of the profile; (d) that person signs in with their key phone and names the owner; (e) `bench migrate` once, which puts the rights on personal records in place; (f) once the owner has confirmed, and not before, the people come in: by the HR Head, or in a window. After (c) the wizard is
   refused in the browser (`server_only`).
   What a new site does by itself (P403): the install sets the formats of the site's locale before a language is chosen; the time from which links of staff records are
   stamped (`hr_link_stamp_since`) is set and recorded as a settings version in one step, so no migrate moves it and no alarm comes by itself. The wizard gives its first user every
   role there is, but not `Phone Report Reader`, nor those that open personal records, payments or bank accounts (`Payroll Manager` and the roles of the payment apps too), nor those
   for daily work with people: they are left out, and only the owner gives them. The rights on reports that the apps write for the first company of a country pass, in the wizard and later, but only word for word as
   the apps ship them (`administrators.COUNTRY_REPORTS`); every other change is refused (`server_only`). **When is it a new site?** While nobody holds System Manager, no owner is
   recorded or configured, and the owner's record can be read. Frappe's own mark "set-up complete" does not count, so clearing it opens nothing. Run on every change by "New site" on GitHub
   (`tools/new_site/trial.py`): install, wizard over the web, the ways around, three migrates.
3. The first administrator exists and has a key phone ([first administrator](../sop/first-administrator-and-emergency-sign-in.md),
   [founding phone keys](../sop/first-admin-phone-key.md)).
4. The owner has an account, a key phone and a registered face.
5. The administrator names the owner; the owner confirms: [the SOP](../sop/owner-setup-and-passing-on.md).
6. **A system that already names its owner in the site config** (`custom_hr_owners`): after the migrate that owner confirms once
   (`owner_confirm`) and accepts their registered face (`owner_face_accept`). With several names in the config nobody can
   confirm (`several_owners`): leave one. Until this is done, getting ownership back is closed.
7. The owner adds a recovery email outside the company's own mail.
8. `decision_signature` is on. Without it the owner's calls answer `signature_needed`.

Check at the end: `owner_state` on the owner's phone says `owner`, `master_password` true, `face_ready` true and a `recovery_mail`; the list of
administrators holds exactly the people you expect.

## 3. The workflow

1. **Naming the owner, once.** An administrator names a person. Within 7 days that person confirms on their own key phone with the
   fingerprint and makes a master password. Without the password ownership is not completed. The naming can be taken back until then:
   the call names the person, so another naming made in the meantime stays (28 December 2026).
2. **Passing on.** Only the owner starts it; the next owner confirms in the same way.
3. **Administrators.** Only the owner adds or removes one, on the phone. Administrators are equal: each may undo what another did, none may change or
   remove another administrator or the owner.
4. **Stepping down.** Each administrator may. When the last one goes and the owner's phone is set up, the owner becomes the administrator by
   itself. Without an owner the last administrator cannot leave. The owner cannot leave either, only pass ownership on.
5. **Emergency pause.** An administrator stops another at once, with a reason. The owner is told at once. Only the owner lifts it, or removes the
   person. The owner cannot be paused ([SOP](../sop/administrator-emergency-pause.md)).
6. **Getting ownership back** ([SOP](../sop/ownership-recovery.md)), for the same person only, in this order:

| Step | What the owner needs | When it counts |
|:--|:--|:--|
| 1 | the old phone with its fingerprint | at once |
| 2 | the master password and a face check | after 24 hours |
| 3 | a code sent to the recovery email and a face check | after 24 hours |
| 4 | the yes of at least 3 of 4 of the other administrators (rounded up; paused ones count in the total) and a face check | after 24 hours |
| 5 | somebody with full access to the server ([SOP](../sop/ownership-last-resort-on-the-server.md)) | at once |

During the 24 hours all administrators, the old phone and the recovery email are told, and the old phone or an administrator can stop it. What the old phone
accepted at once (step 1) only the owner stops. That it was the master password is told only to the old phone and the recovery email; the administrators see a request like any other. The last ten stops are kept with who made them and shown to the owner and the administrators.
**This part is agreed for now only and is to be revisited** (section 4).

**Agreed texts** (owner, 25 December 2026; names are examples):

| Situation | Text |
|:--|:--|
| Making the master password | "Make your master password. You need it only if you lose your phone. Write it down and keep it in a safe place." |
| Too weak | "Use at least 16 characters, with capital and small letters, a number and a sign." |
| Common, or holds a name | "This password is easy to guess. Choose another one." |
| Wrong; locked | "This is not the master password. Nothing was changed."; "Too many tries. Try again in 1 hour." |
| The administrators, after a new owner phone | "The owner now uses a new phone. If you did not expect this, call the owner." The reason goes only to the owner's old phone and recovery email |
| Recovery email; code sent | "Add a recovery email outside this company's mail. It helps you if you lose your phone and your master password."; "We sent a code to your recovery email. Enter it here." |
| The vote | "Ravi lost their phone and asks to be the owner again. Call them first to be sure. Approve?" |
| Waiting | "Your request is accepted. You are the owner again in 24 hours, unless someone stops it." |
| The others; stopped | "Someone asks to become the owner again. If this is not right, stop it now."; "The request was stopped. Nothing was changed." |
| The last administrator left | "You are now the administrator, because the last one left." |
| The owner has no phone yet | "The owner's phone is not set up yet. Set it up first, then you can leave." |

**Refusals** (owner, 26 December 2026). Each ends with "Nothing was changed."; the code stays in the answer and the log.

| Codes | Text |
|:--|:--|
| `owner_only`, `face_owner_only`, `not_allowed` | "Only the owner can do this." |
| `owner_phone_only`, `leave_on_phone_only`, `phone_only` | "Do this in the phone app, with your fingerprint." |
| `phone_not_confirmed`, `signature_needed` | "Your phone is not set up for this yet." |
| `administrator_protected` | "Only the owner can change an administrator." |
| `admin_paused`; `admin_not_confirmed` | "This administrator is paused. Only the owner can lift it."; "The owner has not confirmed this administrator." |
| `already_admin`, `not_admin`, `already_paused`, `not_paused`, `owner_exists` | "This is already done." |
| `two_roles` (27 December 2026) | "One person cannot be administrator and HR Head. Choose another person." |
| `own_request`; `not_found`, `person_inactive` | "Choose another person."; "This person was not found or cannot sign in." |
| `role_profile`; `last_admin` | "This person's roles come from a role profile. Change the profile first."; "This is the last administrator who can sign in." |
| `no_owner`, `not_named`; `owner_named_already` | "There is no owner yet."; "An owner has already been named." |
| `several_owners`, `owner_record_unreadable`, `server_only` | "This needs the person who runs the server." |
| `mail_invalid`, `mail_not_outside`; `mail_not_sent` | "Use a mail address outside this company."; "The code could not be sent. Try again." |
| `code_wrong`, `code_expired`; `code_limit` | "This code is wrong or too old. Ask for a new one."; "Too many codes today. Try again tomorrow." |
| `face_needed`; `face_not_usable` | "Do the face check first."; "Your face check cannot be used here. Try another way." |
| `way_not_available`; `request_running` | "This way is not set up. Try another way."; "A request is already running." |
| `request_too_old`; `nothing_to_stop`; `already_voted` | "This request is too old. Start again."; "There is nothing to stop."; "You have already answered." |
| `password_needed` (without the last sentence) | the text for making the master password, above |

**Messages** (the same day): "You were named as the owner. Confirm it on your phone."; "Ravi is now the owner."; "You are no longer the owner."; "Priya is
now an administrator."; "Priya is no longer an administrator."; "Priya was paused by Ravi."; "Priya is active again."; "You are now an administrator.";
"Someone tried five times to become the owner again and failed. Call the owner."; "Someone tried to change the owner or an administrator outside the
allowed way."; only to the old phone and the recovery email: "Your master password was used to ask for a new phone. If this was not you, stop it now.";
the mail with the code: "Your code is 12345678. It works for 15 minutes. Give it to nobody."

A new refusal or message needs an agreed text first: `NO_TEXT_YET` in `custom_hr/owner_rules.py` is empty, and a test keeps it so.

## 3a. Who installs the heads, the HR Head and the administrators

Decided by the owner on 27 December 2026: "administrator and HR head are two separate roles / owner (or the 1st administrator who implements the system, before he
delegate ownership to the real owner) installs heads of each dept", then "build the table with both safeguards". The phone app has no screen for it yet.

1. **Before the handover** the first administrator installs the heads of the departments, the HR Head and further administrators, on the key phone. The first
   administrator is whoever holds the role without having got it from another person: the setup wizard or the server gave it, or they held it before the update that brought this rule
   (then there may be several). An administrator installed by them installs nobody. The HR Head's role is given and taken by these calls and on the server only (`owner_phone_only`).
2. **At the handover** (the owner confirmed) this ends in the same moment: from then on only the owner installs and takes off.
3. **The new owner sees the list once:** name, role, by whom, when. They confirm it, or take somebody off first. Until then the list is shown again and the weekly report says so. It
   blocks nobody's work. Whoever holds one of the two roles without the record knowing it (written into the database on the server) stands on the list marked `unknown`; such an administrator is
   refused every request until the owner chooses them or takes them off. If somebody came or went, was renamed, switched on or off, or turned out to hold both roles since the owner opened the list, the confirmation is refused (`request_too_old`) and the list read again. The next owner sees it once too; and so does
   an owner from before this rule, after the update.
4. **An administrator is never the HR Head,** with a second account neither. Two accounts count as one person when they share the employee record, a mobile number, a private mail address, a
   passport or PAN number, the same sign-in, or the name together with the day of birth. The same name alone is only marked on the list. An owner who is no administrator may be the HR Head. Both the HR Head and a head of a department need an active employee record.
5. **One person who sets up everything:** before the handover the first administrator may choose themselves as the HR Head too, nobody else (`both_until_handover`; the screen says "Until the handover only."). The
   list says so while it lasts (`until_handover`), and so does the function for the weekly report (`both_roles`). At the handover, and at an update of a site whose owner has confirmed, they stay administrator
   and the HR Head's role comes off; it cannot be given again, on the server neither. If it cannot be taken (a role profile), the handover goes on, the list shows both and it is tried again every hour.
   Two accounts of one person found later stand on the list; nothing is taken by itself.
   **Every head who is an administrator** ends when an owner confirms (owner, 27 December 2026), by whichever account they are one: here, or in the sign-in service as the owner approved it. Else two administrators could make each other heads during set-up. So does a
   department the first administrator chose for themselves (or for a second account of theirs). Only what an owner chose stays, this one or an earlier one: `by` of the entry decides, by that very account. A head from before this rule, or one made on the server, has no known maker and ends too.
   Until then the row says `until_handover` (not for what the person already named as the owner chose); afterwards the owner's list names them under `ended` until they confirm, and the log and the weekly report have the change. The owner may choose them again, and that stays.
   ~~Only what the first administrator chose for themselves ends~~ (*replaced the same day*).
   Whoever chooses reads it beforehand: `installed_choices` marks such a person `head_until_handover`, by the same rule. Only the first administrator gets the mark; it may show that somebody administers the sign-in service, which an administrator may know.
   If the approved list of the sign-in service cannot be read at that moment, whoever is an administrator only there stays a head; it is tried again every hour, and the owner gets the list again when somebody ended by it.
   A first administrator who is paused gets the same answer everywhere, `admin_paused`: no page, no list, no names, no choosing.
6. **The owner never holds both either.** An owner who is the HR Head takes that role off before they add themselves as an administrator. When the last administrator goes, the owner still becomes one by itself, which
   never fails, and an HR Head's role of theirs comes off in the same step; a second account of theirs is only shown. ~~The owner's own account may hold both~~ (*replaced the same day,* 27 December 2026).
7. **A head of a department** sees the department's tasks and chat rooms in every project. Who was one before the update by designation or `Team Task Scope` stays one; afterwards neither makes one.

**No HR Head left** (taken off, the account switched off or deleted, their leaving date passed or the staff record says Left, the handover): the administrators and the owner hear it at once, "There is no HR Head. Choose one.", once for each case (told again at the next hourly look while nobody could be told, by mail at most once in 24 hours); the list goes on saying
it. A role taken in the database is seen within the hour, and so is a last day that is over. Whoever has left stays on the list, to be taken off, and cannot be chosen (`person_inactive`); their row is marked `left` while the account is on (the words for it are not agreed yet, so nothing is shown). The same look (`access.works_here`) decides which administrators can act:
who has left is not counted as the last one and does not vote. They go on hearing every warning while their account is on (`administrators.told`), and may stop a request for the owner's new phone: others write the staff records. No staff record does this to the owner,
and only the owner or the server changes the state or the leaving date in the owner's own (`owner_only`).
**When an administrator or HR Head no longer counts by the staff record,** the owner and the person hear at once: "By the staff record, Ravi has left and no longer counts as administrator. If this is wrong, ask HR.", or "... no longer counts as HR Head. ..." (owner, 27 December 2026).
Once for each change, on the day it begins to count: a last day in the future counts from the day after it. A change by a script or in the database is seen within the hour. With the account off only the owner is told. Not before the handover, nor later what happened
before it; a window for moving data does not silence it (`installed.look_for_leavers`). The weekly report has no line for it: no agreed sentence fits.
It counts as told only once the owner got it: else it is sent again at the next hourly look, which is a job of its own. The bell comes at every change, a mail at most once in 24 hours for each person and role. Names in it are
put on one line, with single quotes, and cut at 60 characters (`ownership.tell_once`, `ownership.short`: for every notice about something that goes on).

**While the site is being set up** (until the first owner has confirmed), and in a window the owner opened, nobody is told any of this: no message that somebody was chosen or taken off, none about a missing HR Head, none about a browser
pass. The owner, 27 December 2026: "exempt all this ethic stuff from implementation and migration phase. otherwise everybody gets too many messages". It is all written down and stands on the owner's list; at the
handover the message about a missing HR Head goes out once, if it is true. Alarms go on (a role changed around the system, a pause, the browser rule switched off). Asked in one place: `installed.quiet`, which asks `personal_window.quiet`.
Set-up lasts as long as no owner is named and confirmed, and there is no time limit yet: an administrator could put it off. So the list says that the handover has not happened (`handover_done`).
The first owner's list carries one line without names until they confirm it (agreed with the MD's agent, 27 December 2026): "During set-up, 3 mailboxes were opened in an emergency and 5 personal records were read." It is
left out when both are 0. The numbers come from `during_setup()` of `mailbox_access.py` and `personal_window.py`; if one cannot be read the line says instead that it could not be counted completely (`setup_uncounted` names it), never a 0.
A second line (proposed) names the departments without a head and the projects without a project manager: "Nobody can let people in here yet: project A, Stores." (`areas.without_top()` of Team Tasks, which answers `projects` and `departments`). It blocks nothing.

**The person hears of it** after that: the phone app's own alert "Your access in the app has changed." (`access_changed`), its kind only, for all three roles; an administrator also gets the messages agreed before.

**The screen** (agreed by the owner on 27 December 2026; "Until the handover only." with the MD's agent the same day). "Priya", "Accounts" and "Meena" are examples:

| Situation | Text | Choices |
|:--|:--|:--|
| Name of the screen | Heads and administrators | Choose a person |
| What the person becomes | What should Priya be? | Head of a department, HR Head, Administrator |
| Which department | Which department does Priya head? | the departments |
| Before the fingerprint | Priya will be the head of Accounts. | Choose, Cancel |
| The same, HR Head | Meena will be the HR Head. This person sees everybody's pay and personal records. | Choose, Cancel |
| The same, the first administrator themselves, or before the handover a head who ends there (`head_until_handover`) | the same, with "Until the handover only." | Choose, Cancel |
| Done | Priya is now the head of Accounts. | Back |
| Taking off | Take Priya off as head of Accounts? | Take off, Cancel |
| Both roles in one person | One person cannot be administrator and HR Head. Choose another person. Nothing was changed. | choose another |
| The new owner's list, once | These people were chosen before you became the owner. Do you know them all? | Yes, confirm the list; Take off (beside each name); Later |
| The same, after Later | The list waits for you. Everybody can work. | Yes, confirm the list; Later |
| Before the handover, at the top of the list | The handover has not happened yet. The owner has not confirmed. | |
| No HR Head | There is no HR Head. Choose one. | Choose a person |
| An administrator and the HR Head with one name | The administrator and the HR Head have the same name. Make sure these are two people. | |
| A department became part of another | Stores is now part of Accounts. Its head was taken off. Please look at the list again. | Yes, confirm the list; Later |
| A head who ended at the handover | It ended at the handover. | |
| Set-up could not be counted | What was done during set-up could not be counted completely. Call the person who runs the server. | |
| The list changed while it was open | The list has changed. Please look again. Nothing was changed. | the list again |
| The weekly report, on Monday | You have not confirmed the list of heads and administrators yet. Open it on your phone. | |

The last nine were agreed by the owner on 27 December 2026 ("yes, these texts are fine, send them").

When two departments are merged, the heads of the one that goes are taken off and the owner gets the list again, with one sentence for each (`merged_lines`).

Once the owner switches `areas_by_top_person` on, the level "Top management" opens nothing by itself: the head or the project manager lets people in ([team tasks](team-tasks-and-inbox.md), 3a). Not closed: administrators and HR
still write the rows that make a project manager. Somebody with two accounts that share nothing of
the above is not recognised: the owner knows the people on the list. After a refresh of the test site, or a record started afresh on the server, the heads are again those of the designations and rows.

## 4. The rules (logic)

All by the owner on 25 December 2026, unless a line says otherwise.

| Rule | Why |
|:--|:--|
| The first administrator names the owner once; after that only the owner passes it on | Whoever sets the system up must not keep the last word over it |
| Only the owner adds or removes administrators. Before the handover the first administrator may add them (27 December 2026; until then: the owner only) | Otherwise one administrator could remove the others |
| Heads, HR Head and administrators are installed by the owner, before the handover by the first administrator; the new owner confirms the list once (27 December 2026) | Whoever sets the system up must not leave people in it whom the owner does not know |
| A head who is an administrator ends when an owner confirms, unless an owner chose them (27 December 2026) | Two administrators could make each other heads during set-up |
| Administrator and HR Head are two people, the owner included (27 December 2026) | Who runs the technology has no business in personal records |
| Administrators are equal and cannot touch each other's role | The same |
| The last administrator may leave only when the owner can take over | Somebody must be able to run the system |
| The emergency pause; only the owner lifts it | An administrator whose phone is stolen must be stopped at once, also when the owner is not there |
| The owner cannot be paused or blocked. ~~An administrator may block an owner's account, and every owner is told~~ (14 December 2026, P242) | *Replaced.* A stolen administrator phone could otherwise shut the owner out |
| Today's owner-only settings stay the owner's, also when they do no administration | Security is not an administrator's to loosen |
| A master password is made while becoming the owner, never later, and is asked for only to get ownership back | Nobody types it often enough to lose it to someone watching |
| After it, 24 hours of waiting, as with the code and the vote; the old phone or any administrator stops it. ~~It counts at once~~ (26 December 2026) | *Replaced.* A paper somebody found must not make them the owner before anybody can stop it |
| It is kept only as a slow hash; five wrong tries close it for an hour and the administrators are told | Guessing takes too long and does not stay unseen |
| The owner's saved face is changed or removed by the owner only | It is one of the two proofs for getting ownership back |
| Every way round inside the business system is closed, and the sign-in service's holders are checked | A rule that holds only in the app is none |
| **Getting ownership back is an exception, to be revisited:** it is agreed for now and will be designed again | The owner is not satisfied with it yet. Until then it is kept to the same person: it never changes who the owner is |

**Design choices, not the owner's words:** a naming ends after 7 days; the face check must not be older than 60 minutes; the code has 8 digits,
counts 15 minutes and 5 tries, and goes out at most 5 times a day; the password may have up to 200 characters; the vote counts the
larger number of administrators, of the start and of now, so removing people does not make it easier.

**After the security review of 25 December 2026** (design):
- Nobody else refuses or undoes the owner's new phone, no administrator, project manager or HR, and nobody uses up the owner's tries of the day: the daily numbers per person do not hold for it; those per phone and
  network address do. Every re-key waits at least 48 hours, whatever `request_expiry_hours` says. Once the 24 hours of one of the owner's ways begin, the request lives until a day after
  their end (28 December 2026), also when the last vote came late: the owner has that day for the face check. Nobody can vote for a request that has ended.
- An owner who also administers the sign-in service gets no new phone key by these ways (`signin_admin_account`). That is said at the first step of every way, not after the 24 hours,
  and `owner_state` says it at any time (`signin_administrator`: true, false, or null when that service was not reached). While it does not answer, a way begins all the same and it is asked again at the end.
  An owner without an active account there under their mail address is refused at the first step in the same way (`no_signin_account`),
  but only while that service shows us the account of another administrator: else it may be our own access there that fails, and the way begins.
- The master password, a code and the recovery address are taken out of what Frappe keeps of the request as soon as the call has them, and after every request: its Recorder keeps
  every field as it was sent, and its logs hide a field by its name only. The same goes for `signup_id`, `install_id` and `key_proof`, which name the request of a new phone, in these calls and in all of
  `phone_app/mobile_signup.py`. An error before the call began is covered where Frappe makes the row of its Error Log and the line of its log files (`ownership.quiet_logs`). A check of the password that breaks says only the kind of the error. The check "New site" makes such calls fail
  and then searches the database, Redis, the log files and the console for the password, the code, the address and these names (`tools/new_site/secrets_in_logs.py`).
- Who stopped a request is always shown, so nobody stops the owner unseen.
- The server itself means a command on the server. A request or a background job never counts as that.
- Frappe's setup wizard runs on a new site only.
- The owner's employee record and saved face are not renamed, merged or given to another record, also not by the owner (`server_only`). After a rename on the server the owner accepts their face again
  (`owner_face_accept`).
- An OAuth client that asks nobody, and any change to one, is made on the server only. Every person, an administrator too, sees only their own tokens, and no System Console query, report or Insights query reads the tables of sessions, tokens and
  passwords. No record type may be called `Sessions`, because it would list that table.
- Account names count the same in capital and small letters, as in the database.

- No database backup, no copy of the site configuration and no archive of the files (all private files at once; owner, 26 December 2026) leaves the business system through a request, for anybody, also not by a mailed link (`server_only`). The server's own backup job and
  Frappe's nightly backup go on as before.

**Known:** a copy of such a table that Insights imported into its own store earlier stays there until somebody deletes it.

**A copy made by hand on the server** (moving to another system) needs a written reason and a second administrator: [SOP](../sop/copy-of-company-files.md). People keep this rule; no program can.

**What cannot be closed:** full access to the server. Whoever has it can name another owner. Keep that access with as few people as possible.

### Personal data (owner, 27 December 2026)

It replaces decisions 13 and 26 of 1 December 2026 ("the HR Head and the admin").

- **No administrator sees personal data.** An administrator sees a person's name, department, designation, phone, work mail and account. The HR Head
  (HR Manager) sees everybody's pay, bank details, papers, faces and personnel records; the person their own; the HR Exec what was decided before (no pay).
  The owner sees what the owner saw before, while they are an administrator (the role Owner Records, given and taken by the system only).
- **The tax papers count as pay** (P403): Form 16, TDS Return and TDS Challan of India Payroll, and on the employee the UAN, the name at the provident fund, the ESIC number and how
  the salary is paid. The HR Head reads the papers; making and filing them needs the role Payroll Manager, which the owner gives. The text of a report that somebody made into a
  PDF, which Frappe keeps in its Access Log, is closed to administrators too. A new kind in any app we install stops the check "New site" until somebody has looked at it (`tools/new_site/records.py`).
- **The roles that open personal data are the owner's to give,** on the phone: HR Manager and every role that reads a personal record type. For an
  administrator, and for an account without an employee, so are Accounts Manager, Accounts User, the roles of the payment apps (`personal_rules.PAYING`) and the approver roles, also when they come through a Role Profile. The owner gives the Accounts
  roles to anybody, also an outside accountant or auditor without an employee record. An administrator who holds one from
  before loses it once an owner has confirmed on the phone, and it waits for that owner. Before that nothing is taken, also when an owner stands in
  the site config. HR Manager comes off then too and does not wait: an administrator is not the HR Head. An HR Head who is no administrator keeps the role.
  *Changed 27 December 2026:* ~~the owner may give an administrator the HR Head's role too~~; that is refused (`two_roles`, section 3a).
- **A question about one personal record rings on the phone of who answers it,** like every other approval, with the usual reminders. The alert says only that an
  approval waits: not whose record, who asks or what. It leaves the phone when somebody answered, the question was taken back or is 7 days old, or when this person
  may not answer any more. The page's calls and fields: `custom_hr/API.md`, "One personal record".
  *Known limit:* somebody who answers and has no phone with the app gets the usual mail "Something waits for your decision". Its link opens a record they may not
  read on the computer: they answer in the app only. Before the app has the page nobody can ask (`answers_not_ready`), so no such mail goes out.
- **What the confirmation takes is shown before it and told after it.** The person who is about to confirm sees which administrators lose which roles, and
  whether nobody is HR Head afterwards (`owner_state`: `roles_to_go` with a `line` each, `no_hr_head_then` with `no_hr_head_line`),
  whenever there is no confirmed owner, so also after the record was rebuilt. Heads of departments who end (3a) are not on it: they stand on the owner's list afterwards. Whoever loses a role hears of it; that no HR Head is left, the owner and the administrators hear (`installed.look_for_hr_head`).
- **Set-up has a reminder.** While nobody has confirmed as the owner, the person who is named (or stands in the site config) hears of it every 7 days, and the
  operator in the inbox of alerts, until the owner confirms.
  Agreed words: `personal_texts.TEXTS` (owner, 27 December 2026). Each message goes once for each time a role was really taken off; before the handover nobody
  hears of roles.
- **Attendance, check-ins, leave, shifts, expense claims, appraisals, grievances and the like open by person** (`personal_people.py`), not by the role
  Employee: one's own, those of the people below one, and those one is named to decide. An administrator gets one's own and what they are named for.
- **Drivers (licence, address), Activity Cost and Timesheet (what an hour of a person costs)** are closed to administrators but their own, whatever other role
  they hold. Whoever works with them (fleet, projects, delivery) keeps them, and an administrator still gives those roles to others.
- **Employees' bank accounts and payments** (Bank Account, Bank Transaction, Contract, Subscription) show to the Accounts roles, the HR Head and the person.
  Which roles open these, a booking or a payment (`personal_rules.MONEY_RIGHTS`) changes on the server only. ERPNext's reports about what is owed ("Accounts Payable" and
  seven like it, `personal_rules.OWED`), which it also opens to Purchase User, list suppliers or customers for anybody else, never employees.
- **Nothing is merged that is a person:** Frappe writes the other name into every record by a query and asks no rule. Two employees, accounts, departments, personal
  records or employees' bank accounts become one only by the HR Head, the owner or the server (`owner_only`). Two roles are merged on the server only, and a
  role that opens records of people is not renamed (`server_only`). Two suppliers or customers are merged as before: no pay is booked on them.
- **A transfer to another company takes the account along** (Employee Transfer with "Create New Employee Id"), also when an HR Exec submits it: the same person, the same
  account; the link counts as before, and the same mobile and mail do not stop it.
- **An account stays with its employee:** no administrator renames, merges or deletes a person's account, or names an administrator as approver or manager. Which account belongs to an
  employee (`user_id`, "Create User") is set by the HR Head or the owner only, not by the HR Exec (`owner_only`); the owner does the HR Head's own record and the administrators', and the owner's
  link always counts for HR's requests (`hr_writes.trusted_linker`): whoever holds the account sees the records. Nobody who is an administrator takes off or changes their own User Permissions.
- **Reports that read past the rights** (Salary Register, Employee Birthday and others) run for the HR Head, the owner and, for their part, a window. An administrator runs reports about the
  record types on a list (the business modules and a few more, `personal_rules.OPEN_REPORTS`), and saves no query about others.
- **Text with template code** (print formats, letter heads, notifications, mail templates, web pages, conditions of a workflow) reads no personal data,
  bank account or booking, writes nothing and calls nothing outside. It may look up the record types on a list (`OPEN_MODULES`, `OPEN_TYPES`, `OPEN_TEXT` in
  `personal_rules.py`); all others, also new ones, are closed. One record is read by its name, never by a filter; it prints the record it is given.
  Which calls and arguments pass is a short list too (`personal_calls.py`); whatever is not understood is refused. A bank account is read by its plain name only, never listed, counted or
  searched; of employees and accounts, plain fields that are open. The formats that come with the apps print as before.
- **Nothing is copied out:** no field is filled from a personal record ("Fetch from"), and no notification, web hook or mailed report is made about one, its
  comments, mails and files, a booking or an account. Automation Flow and the AI flows are set up on the server only.
- **An administrator still registers and removes faces.** They see the picture just taken and who is registered, no other picture, score or place; a
  look-alike needs HR; their own phone holds no faces.
- **One record** (`personal_window.py`): an administrator asks with a reason; the **HR Head** says yes with a signed answer; one named record can be read
  for one hour. (Owner, 27 December 2026: "build the table with both safeguards". It replaces the owner's yes, decided earlier the same day.)
  - **The owner** alone answers for a record about the owner or an HR Head (owner, 27 December 2026: "only the owner can say yes", "ok"), also one that lists
    them among others (a payroll run) and their hiring papers: Job Applicant, Job Offer, Interview, Interview Feedback, Appointment Letter. An applicant is
    matched by the employee made from them, by mail and by phone (`personal_who.py`); feedback also counts as its interviewer's. A name alone is no match.
  - An owner who is an administrator and asks for such a record gets nothing (`own_request`), also with a second account: nobody else answers it. Their own
    record they open as everybody does.
  - The record changes after an HR Head's yes, and the answer would now be the owner's: the case closes at the next look, for good (`case_closed`).
  - Nobody answers their own question, also not with a second account (`own_request`). Two accounts are one person when an employee record joins them:
    the linked account, a mail or a mobile.
  - An administrator answers none, also with the role HR Head or through another account (`administrator_no_approval`). Who administers only the sign-in
    service counts too, as it says now and as the owner approved it. While it cannot be read, no HR Head's yes counts (`signin_service_error`).
  - No HR Head who can sign in and is no administrator: the question is refused at once (`no_hr_head`), and one that waits stays closed. The owner and the
    administrators do not step in; the owner gives somebody the role HR Head.
  - Who may answer is looked at anew when the question is asked, started on a computer and signed.
  - **Asking and reading work only on the administrator's own computer,** signed in there with the key phone (`computer_only`, `sign_in_again`), as the answer at a
    computer does: a session that somebody else got hold of, an app or a key reads nothing. Ending works from anywhere: it only takes away. A record that is open for
    this administrator already is not asked for again (`case_waits_already`). A try with a record number that does not exist is written in the record of what
    administrators do, because the answer tells which numbers there are.
  - The owner gets no message; each case that was read is a line in the Monday report, under "Normal": what was read, whose record it was, when, and who
    approved it. The read is written with `whose` and `by` (names) for that sentence.
  - **The person is told at once** (owner, 27 December 2026: "tell her at once"; `personal_told.py`), once for each approved case, at the first reading:
    "Ravi read your salary slip on Tuesday at 11:05. Priya approved it. Reason: wrong amount. Questions? Ask HR." In the Desk and on the phone, not by
    mail; the alert on the locked screen names nobody. Not told: somebody who had left when the yes was given, who read their own record, and everybody during
    set-up, also not later. Who the person is, their account, whether they
    had left and whether they are the reader is sealed with the yes: what an administrator changes on the staff record or the account later takes no message away. It
    goes to the account they had, else to the one on the staff record, never to the reader's; while neither is there it waits (after leaving, 90 days). The
    owner's Monday report then has a line: every week while an account is off or was taken away (`line_record_untold`), once for somebody who never had one
    (`line_record_no_account`) or has left since, and once when the person was told although their staff record had changed (`line_record_changed`). What was arranged before the yes shows as
    well: who approves sees that the person has left or counts as who asks (`person_is`), and the owner has a line when nobody was told because of that
    (`line_record_had_left`, `line_record_is_reader`) or when the account told was linked to the person in the 90 days before the yes (`line_record_new_account`).
    The accounts that stood on the staff record in those days are told too, when they are on, not the reader's and on nobody else's record.
    A linking done during set-up does not count, nor a first linking done by the administrator of a window for Employees while it was open. It is the time of
    the linking that counts, not when the staff record was made: every later one gives the line.
    In a record rebuilt on the server after damage nobody knows when set-up ended: then every linking of the last 90 days gives the line, but one done in a window.
    Who made a record, and when, cannot be written by a save (`record_maker.py`, below), so a staff record cannot be dated back. Known limit: a link written past the ERP (SQL on the server) leaves no history. All lines are printed once their sentences are agreed. After the handover a single record that somebody approved is always told at once: an open window, whoever's it is, silences
    only what is done inside it.
  - **A record about several people** (a payroll run, a training list) tells nobody: one look would write to the whole company, and the message says "your
    record". The Monday report still has the line. A record with a field `employee` is about that person, whoever else stands in it.
  - **Only the owner holds the message back,** for an investigation: the HR Head asks with the approval (`hold_back`) or before the first reading
    (`message_hold`), the owner signs (`message_decide`). While the owner has not answered, it waits no longer than the case is open; then the person is told. After the owner's yes
    it waits `mailbox_hold_days` (14; 1 to 90; the owner's setting, the same as for mailboxes); then the owner is asked again every day. Without an answer the person is told
    **7 days** after that first question, because nobody may be left untold for ever (our default, not the owner's words; `owner_rules.NO_ANSWER_DAYS`). The question is on the owner's phone too (state `Hold`).
  - Every step (asked, refused, opened, ended, told, and what the owner decided about the message) is a line with its reason in the owner's log and, sealed, in the record of what administrators do.
  - The job that ends all this runs every ten minutes, each case, account and question by itself: one that fails is a line in the Error Log and is tried again. After an hour
    of failures of the same step (`FAILS_MINUTES`, fixed) one more line says so. An entry in the administrators' inbox of alerts waits for its words.
  - **Who made a record, and when, is never written again** (`custom_hr/record_maker.py`, every record type and its rows). A save that sends another `owner` or `creation` is
    not refused, the two are put back (Frappe alone refuses an ordinary save, but takes them at a cancel and in the rows of a record); so "who made it never approves it", "who linked this account" and "they may read it, they made it" cannot be got round. Only a command on
    the server itself may write them; a data import may not.
  - The phone app shows the entry only where `bootstrap` says `answers_personal_records`: the owner, and an HR Head who is no administrator.
  - **Until the phone app has the page on which an HR Head answers,** nobody gets a single record: the question is refused at once (`answers_not_ready`),
    nothing waits and nobody is told. Once the app has it: `personal_record_answers` = 1 in the site config, on the server. Windows do not depend on it: the
    owner confirms one through "Confirm a change from the computer" (the app shows that entry to administrators only, so until it changes the owner has to
    be one).
- **A window** for setting up or migration: the owner opens it for one administrator, the kinds chosen (employees, leave, pay), 7 days, 14 at most. It
  allows read, write, create, submit and import; no export, print, share or mail. It ends by itself or when the owner or that administrator ends
  it, and is never made longer. The role, the import files and a running import end with it; what came in stays, and the HR Head is asked to check it.
- **No messages to people during set-up and migration** (owner, 27 December 2026: "exempt all this ethic stuff from implementation and migration phase.
  otherwise everybody gets too many messages"). `personal_window.quiet(actor)` answers it for every module that tells a person that their record was read,
  their mailbox opened, their access changed, or that they were chosen, taken off or let into an area. It is yes:
  - for everybody, until the first owner has confirmed on their phone. An owner who only stands in the site config has not confirmed. A site that runs
    already and gets this update without a confirmed owner counts as set-up too. After that it never comes back (`handed` in the sealed record), also not
    after a server repair. A test copy that was just refreshed starts anew;
  - for one administrator, while a window the owner opened for that account is open. `actor` is who did or approved the act, so an HR Head who opens a
    mailbox in an emergency is never made quiet by somebody's window. A single record that was approved asks only for set-up (`set_up()`).

  Everything is still written down and sealed. Never quiet: warnings about tampering; the owner's own account, phone or access; full rights left behind;
  the start and end of a window, to the owner. An administrator cannot start or lengthen a window. Set-up lasts as long as nobody is named and confirmed as
  the owner: name the owner early.
- **The built-in Administrator account is closed** once the site has an owner ("yes, keep it locked for everyone"): no sign-in and no request over the web,
  whatever it comes with. The owner is told at once. Commands and jobs on the server go on. Before an owner exists it runs the setup wizard.
- **A new site:** until the owner has confirmed, no administrator brings personal records in (`owner_needed`); an HR Head can, also one who is an
  administrator, so on a site that runs already HR's work goes on.
- **Insights** asks only a list of tables: those of the business modules, accounts and employees without the personal fields; bookings and bank accounts for
  the Accounts roles. Every other table, also one a new version brings, answers only to the HR Head, in their own request. It stops for charts of
  such data shown to others, alerts by mail and copies in the data store, which are cleared at every migrate.
- **Who gets a message about a window** (owner, 27 December 2026), each once: its administrator when it opens and when it ends; at the end every HR Head who
  still works here, to check ten people. The owner gets none, the weekly report shows it. A new owner gets none either: a window that runs on stands in
  their list of what is open (phone) and on the page "Open a window for data moving", and they can end it. *Replaced:* a new owner was to be told.
- **The owner's page for a window** (`/data-window`, "Open a window for data moving"; owner, 27 December 2026): on the owner's own computer, an entry of
  Admin in the Desk. Who, what (Employees, Leave and attendance, Pay), days and why; then a QR code for the key phone, which opens it. The page and its entry
  exist for the owner alone; the server asks again at every call (`personal_api.window_choices`, `question`, `computer_change_status`,
  `computer_change_cancel`). The page says that a window is open only after the server said so. No internal name reaches the phone: it is sent the page's title
  and the kinds by their agreed names; `heading` and `line` (a sentence for a window) stay null until their texts are agreed.
- **How a question is answered until the app has a screen:** on their own computer the owner, or the HR Head for one record, starts the answer and gets a QR
  code; the app's "Confirm a change from the computer" shows who, what and for how long, and signs it. The app shows that page to administrators only: the
  owner must be one for this way, and an HR Head can answer only once the app shows the page to them. The server is ready for it.
- **What cannot be closed:** the server, the database, backups and other services outside the business system; a file that was made public before (its
  address opens for anybody; a new paper of a personal record is always private); what an administrator copied while a window was open. A hidden field cannot be
  guessed by filtering or sorting a list: Frappe 16.63.1 checks the level of every field in a filter, and the search behind a link field, which did not, is closed.

## 5. In the code

| Where | What |
|:--|:--|
| `erpnext_drive_integrations/custom_hr/ownership.py` | the sealed record **Owner Record** (encrypted, no role has a right on it) with a copy in the sign-in registry; one change at a time (`change`: the row is locked, and compared again before it is written; `in_progress` when somebody else was first); naming, confirming, passing on, the server commands |
| `custom_hr/administrators.py` | who is an administrator; adding, removing, leaving, pausing, lifting; the hourly check |
| `custom_hr/installed.py` | who installed whom, the owner's list, one person one of the two roles, the heads of the departments; `tests/test_installed.py` |
| `custom_hr/owner_recovery.py` | getting ownership back |
| `custom_hr/owner_rules.py` | the numbers and the texts |
| `custom_hr/owner_hooks.py` | every way round that is refused (below) |
| `custom_hr/personal_rules.py`, `personal_data.py`, `personal_roles.py`, `personal_insights.py` | which records and fields are personal; who sees them and their copies; the roles; Insights |
| `custom_hr/personal_people.py`, `personal_templates.py`, `personal_calls.py` | who sees whose record, reports, bank accounts of employees; text with template code, and what it may ask |
| `custom_hr/personal_window.py`, `personal_who.py`, `personal_told.py`, `personal_api.py`, Personal Data Case | one record, the window; the calls; the history (what is open stands in the sealed Owner Record) |
| `custom_hr/owner_api.py` | the calls; [API.md](../../erpnext_drive_integrations/custom_hr/API.md), "The owner and the administrators" |
| `tests/test_personal_data.py`, `tests/test_personal_ways.py`, `tests/test_personal_doors.py`, `tests/test_personal_templates.py`, `tests/test_owner_and_administrators.py`, `tests/test_owner_recovery.py` | the tests |

**Ways round that are refused on the server:** saving a user, a role, a role profile, a user's permissions, the rights of a record type, a share, or the
sign-in accounts of an administrator; the import of a package; server scripts, and the System Console except reading SQL; the sign-in and directory
settings; OAuth clients except a new one that asks the person; reports and Insights queries that read sign-in tables; the download of a database backup; the setup wizard on a site in use; the download of the site's configuration; the built-in Administrator. Each names a refusal code:
`owner_phone_only`, `leave_on_phone_only`, `administrator_protected` or `server_only`. What they rely on in Frappe is in the
[register](../upstream-customizations.md), FRAPPE-43.

**A role given around the owner** (for example by SQL) does not count: the person gets `admin_not_confirmed` (403). A paused administrator gets
`admin_paused` (401) at every request.

**The times of the record** (the 24 hours, the lock after wrong passwords, a code, the hour of a face check, a naming) are kept in UTC and compared with the server's real time, never
with the site's time zone: an administrator can change that zone, and nothing gets shorter or longer by it (security review, 27 December 2026). The phone is still shown the site's own
time. Times stored before are converted at the migrate. A changed zone is written in the Activity Log (`owner: the time zone of the site was changed ...`),
and the alert inbox and the owner read "Ravi changed the time zone from Kolkata to London." (owner, 27 December 2026, P198).

**A record that cannot be read** is never taken as "no record yet". Administrators' calls answer `owner_record_unreadable`, nobody is the owner, everybody
else works on, and only the server repairs it.

**What reaches outside the database waits until the change is stored** (28 December 2026; `request_log.after_stored`, `request_log.then`):

- Messages to the recovery email wait in the sealed record and go by a job (`owner_recovery.send_mails`: at once, then every five minutes; one that fails comes
  again after 5 to 240 minutes, and is given up after 24 hours with a line in the Error Log). After a crash right after sending, a message may come twice.
- A code is sent after it is stored. When it cannot be sent, the person reads `mail_not_sent` as before, and it is as if no code was asked for.
- **Stopping a request always gets through.** The call takes its locks first, in the order of asking, so however often others change the record it waits its turn. A
  sign-in service that is away stops no stop: from the stored stop on, a key that comes of the old invitation signs nothing and is removed (`signup.taken_back`); the
  invitation itself and a key that came of it already are removed right after, or by the sweep every five minutes, with an alert to the operator. Whether a phone
  key may sign is asked at every use, also when the key comes from the cache (`signin_service.phone_public_key`). While this is watched, the owner's next new phone
  proves its key, as after an undone new phone.
- A pause is lifted in two steps: the owner's decision is stored, the key is unlocked, then the pause goes. Until then the person stays paused. When a
  restart or a sign-in service that is away cuts it short, the owner's decision stays stored and a job goes on every five minutes until the key is known to be
  unlocked and the pause is gone (`administrators.finish_lifts`); the owner's call answers `signin_service_error` meanwhile. The key is not locked again instead:
  that needs the same service. An administrator can pause the person anew while a lift waits; that ends the lift. The same job looks at every standing pause
  whether the key is really locked, and locks it where it is not. While HR's suspension for an incident stands (read from the table, not from the cache), a lift
  removes only the pause and the key stays locked; HR's own lift opens it, and of several such incidents the lift of the last one.

**The end of a window holds from the next request on** (28 December 2026): Frappe keeps roles and sessions in a cache, and a request from before the end can write
the old ones back later. So at every request the roles are compared with the sealed record and put right (`ownership.right_cache`), and a session whose row is gone is
refused whatever the cache says (`personal_window._session_stands`). The ten-minute job stores each step by itself, so it never holds the record while it waits.

**Settings (owner):** `personal_case_minutes` 60 (5 to 60), `personal_window_days` 7 (1 to 14), `personal_window_most_days` 14 (1 to 14).

**Full rights in the sign-in service** follow the same way of asking: [their guide](full-rights.md).
**Refusal codes of personal data:** `reason_needed`, `record_type_not_personal`, `record_not_found`, `case_unknown`, `case_waits_already`, `case_closed`,
`administrator_unknown`, `hr_head_only`, `no_hr_head`, `administrator_no_approval`, `kinds_needed`, `days_not_allowed`, `window_open_already`, `window_closed`, `owner_needed`, `answers_not_ready`, `export_not_allowed`,
`role_not_allowed`, `own_request`. Agreed texts (owner, 27 December 2026) are in `personal_texts.py`: `notice_case_asked`, `hr_head_only`, `own_request`,
`no_hr_head`, `window_open_already`, `administrator_unknown`, `days_not_allowed`, `kinds_needed`, the two sentences on the owner's phone and the three
messages about a window, what is said around the owner's confirmation, the two messages to who asked for one record (opened, refused; none during set-up)
and the two to the owner about holding a message back. Nobody reads a code: until its own words are agreed a refusal says the nearest agreed sentence
(`personal_texts.refusal`; the code stays in the answer) and a message to a person is not sent.

**Refusal codes:** `owner_only`, `not_allowed`, `phone_only`, `signature_needed`, `phone_not_confirmed`, `owner_exists`, `owner_named_already`,
`not_named`, `no_owner`, `several_owners`, `own_request`, `two_roles`, `not_found`, `person_inactive`, `already_admin`, `not_admin`, `last_admin`, `role_profile`,
`already_paused`, `not_paused`, `admin_paused`, `admin_not_confirmed`, `password_needed`, `password_weak`, `password_common`, `password_wrong`, `password_locked`,
`owner_phone_needed`, `mail_invalid`, `mail_not_outside`, `mail_not_sent`, `code_wrong`, `code_expired`, `code_limit`, `way_not_available`, `request_running`,
`request_too_old`, `already_voted`, `nothing_to_stop`, `face_needed`, `face_not_usable`, `face_owner_only`, `owner_record_unreadable`.

**Settings:** none. The numbers above are security floors, fixed in the code. `custom_hr_owners` in the site config counts only while no owner is
recorded, and for the last resort on the server. `phone_admin_roles` never offers System Manager: only the owner gives it.

**On the server** (operator; each is in its SOP):

| Command, after `bench --site <site> execute erpnext_drive_integrations.custom_hr.ownership.` | What it does |
|:--|:--|
| `take_from_server` | makes the person named in `custom_hr_owners` the owner |
| `accept_on_server` | takes the administrators as they are, after a restored database or a repair |

A refresh of the test site drops production's record by itself (`after_test_refresh`): the owner is then the one in the test site's own config.

## 6. Differences between what was agreed and what is built

These wait for the owner's decision (P398):

- ~~Five wrong tries of the master password send "Someone asks to become the owner again ..."~~ *Closed 25 December 2026:* they send a notice of their own.
- **A paused administrator cannot stop a request.** Agreed was "any administrator can stop it".
- **What the old phone accepted, only the owner stops.** The agreement speaks of stopping within the 24 hours; this way has none.
- ~~A removed, leaving or paused administrator's phone goes on counting for updates.~~ *Closed 25 December 2026:* on the server such a person approves nothing, and a daily alert asks for the phone to be taken off the list
  ([SOP](../sop/update-approval-phones.md)).
- **The owner gets no notice when the time zone of the site is changed.** No text is agreed for it; it stands in the Activity Log only.
- **"Make one for me"** (a password of 20 characters) is not in the server; it belongs to the app's screen.

## 7. Not tried yet

The migrate and the order of the hooks on a real site; two people at the same moment on a real MariaDB; real mail; the real sign-in service; a real phone and its
screens; a real refresh of the test site. **An older app** does not know the new contract mark: release the app with the server, or check first
what an older one switches off.

## 8. SOPs and related guides

- [Setting up the owner, passing it on, administrators](../sop/owner-setup-and-passing-on.md), [the emergency pause](../sop/administrator-emergency-pause.md),
  [getting ownership back](../sop/ownership-recovery.md), [the last resort on the server](../sop/ownership-last-resort-on-the-server.md),
  [block a person now](../sop/block-a-person-now.md), [first administrator](../sop/first-administrator-and-emergency-sign-in.md).
- [Roles and access](roles-and-access.md), [device and presence](device-and-presence.md), [updates approved on a phone](updates-approved-on-a-phone.md).
- Work items: P398, P242.
