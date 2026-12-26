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
   `operations/bootstrap.py configure`, which turns single sign-on on and makes the administrator of the profile; (d) that person signs in with their key phone and names the owner. After (c) the wizard is
   refused in the browser (`server_only`).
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
   fingerprint and makes a master password. Without the password ownership is not completed. The naming can be taken back until then.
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

## 4. The rules (logic)

All by the owner on 25 December 2026, unless a line says otherwise.

| Rule | Why |
|:--|:--|
| The first administrator names the owner once; after that only the owner passes it on | Whoever sets the system up must not keep the last word over it |
| Only the owner adds or removes administrators | Otherwise one administrator could remove the others |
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
  network address do. Every re-key waits at least 48 hours, whatever `request_expiry_hours` says.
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

## 5. In the code

| Where | What |
|:--|:--|
| `erpnext_drive_integrations/custom_hr/ownership.py` | the sealed record **Owner Record** (encrypted, no role has a right on it) with a copy in the sign-in registry; naming, confirming, passing on, the server commands |
| `custom_hr/administrators.py` | who is an administrator; adding, removing, leaving, pausing, lifting; the hourly check |
| `custom_hr/owner_recovery.py` | getting ownership back |
| `custom_hr/owner_rules.py` | the numbers and the texts |
| `custom_hr/owner_hooks.py` | every way round that is refused (below) |
| `custom_hr/owner_api.py` | the calls; [API.md](../../erpnext_drive_integrations/custom_hr/API.md), "The owner and the administrators" |
| `tests/test_owner_and_administrators.py`, `tests/test_owner_recovery.py` | the tests |

**Ways round that are refused on the server:** saving a user, a role, a role profile, a user's permissions, the rights of a record type, a share, or the
sign-in accounts of an administrator; the import of a package; server scripts, and the System Console except reading SQL; the sign-in and directory
settings; OAuth clients except a new one that asks the person; reports and Insights queries that read sign-in tables; the download of a database backup; the setup wizard on a site in use; the download of the site's configuration; the built-in Administrator. Each names a refusal code:
`owner_phone_only`, `leave_on_phone_only`, `administrator_protected` or `server_only`. What they rely on in Frappe is in the
[register](../upstream-customizations.md), FRAPPE-43.

**A role given around the owner** (for example by SQL) does not count: the person gets `admin_not_confirmed` (403). A paused administrator gets
`admin_paused` (401) at every request.

**The times of the record** (the 24 hours, the lock after wrong passwords, a code, the hour of a face check, a naming) are kept in UTC and compared with the server's real time, never
with the site's time zone: an administrator can change that zone, and nothing gets shorter or longer by it (security review, 27 December 2026). The phone is still shown the site's own
time. Times stored before are converted at the migrate. A changed zone is written in the Activity Log (`owner: the time zone of the site was changed ...`).

**A record that cannot be read** is never taken as "no record yet". Administrators' calls answer `owner_record_unreadable`, nobody is the owner, everybody
else works on, and only the server repairs it.

**Refusal codes:** `owner_only`, `not_allowed`, `phone_only`, `signature_needed`, `phone_not_confirmed`, `owner_exists`, `owner_named_already`,
`not_named`, `no_owner`, `several_owners`, `own_request`, `not_found`, `person_inactive`, `already_admin`, `not_admin`, `last_admin`, `role_profile`,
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
