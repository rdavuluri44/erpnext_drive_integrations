# Mail, files, chat and documents: no administrator opens them

**State:** built on 27 December 2026, not released, **not tried with the real sign-in service, mail server, Drive or documents app**; the
phone app's screens for the decisions of the owner and the HR Head do not exist yet. Tried with stand-ins, and the documents part with a real Django.
Development is assisted by AI agents.

## 1. What it is for, and who uses it

An administrator runs the systems and has no business in personal content (owner, 26 December 2026: Drive, mail and chat follow the
same rule as personal records). The sign-in service was the way around it: whoever administers it could act as somebody else, or
write Priya's mailbox on their own account.

| Role | Does |
|:--|:--|
| HR Head | decides on the key phone who opens a shared mailbox, and somebody's personal one after they left or in an emergency; approves each person's own mailbox (owner, 27 December 2026) |
| Owner | decides who is administrator and HR Head, about an HR Head's own mailbox, the rules, and a protection that is switched off; approves who reads the archive and every change of a name; keeps the emergency password of the documents app; alone holds Drive's Admin |
| Administrator | prepares: types a person's own mailbox in the sign-in service. With `mailbox_approval` at `on` it opens nothing until the HR Head approves. Decides about no mailbox, also not as HR Head: those are two people |
| Operator | has access to the server; runs the set-up and the emergency opening |

## 2. Setting it up from scratch

1. The business system reaches the sign-in service (`cloud_signup_authentik`). Its account is a service account and no administrator.
2. On the business system's server: `bench --site <site> execute erpnext_drive_integrations.custom_hr.content_guard.public_key`. Put the
   answer into the profile of [content-guard](../../integrations/authentik/content-guard/README.md); run `plan`, `apply`, `check` with
   `signed_only` false. "Impersonate" is off from here on; mail works as before.
3. `... execute erpnext_drive_integrations.custom_hr.content_guard.start`. It answers who has which mailbox and who is in which group.
   **The owner reads this list:** what is wrong in it now would be approved.
   A name in `without_signature`: run `start` again; it stores only what is missing.
4. `signed_only` true, `apply` and `check` again. The claims' rules changed by that: the owner approves it. Mail still works as before,
   because the owner's setting `mailbox_approval` is `watch`: a mailbox that is not approved opens, and the HR Head is told.
   **It stays at `watch` in production until the phone app has the screens for the decisions.** The owner is told since 27 December 2026; what the HR Head
   should read about a mailbox that waits (`notice_mailbox_waits`) still stands only in the administrators' error log ("Content guard: ...").
   Before the owner sets `on`: `content_guard.changes_on_server` lists the mailboxes that would close.
5. **Second mailboxes.** There must be an HR Head (the role HR Manager) who is no administrator. The rights stand on the mail server, and the
   business system gets none there; a small program on the mail server's host asks it every minute:
   1. Make a token (`openssl rand -hex 32`), in a file only root reads. The business system's site config gets its SHA-256:
      `cloud_mailbox_access`: `{"token_sha256": "..."}`.
   2. `/opt/mailbox-access` gets `mailbox_access.py`, `mailbox_left.py`, `retention.py` and `stalwart_bootstrap.py` from `integrations/mail`;
      `/etc/mailbox-access/config.json` (root, 0600): `erp_url`, `token_file`, `admin_url`, `recovery_credential` (as in the retention
      profile), `state` (`/var/lib/mailbox-access/state.json`).
   3. `python3 mailbox_access.py run --profile ...` once, by hand; then on the business system
      `... execute erpnext_drive_integrations.custom_hr.mailbox_access.adopt` (`--kwargs "{'former': ['<account>']}"` names who was HR Head or owner before). It lists who is a member of which mailbox now, and that stays;
      which groups are on the list of shared mailboxes from now on (`shared`); and which accounts never open (`refused`): the archive, its reader and
      the programs' accounts must stand there. One that is missing goes into the profile as `never` (a list of addresses).
      **The HR Head reads this list** and closes what is wrong.
   4. Install `deployment/mailbox-access.service.example` and `.timer.example`. A shared mailbox is an account of type Group on the mail server,
      with the built-in Group role and no permissions of its own.
   5. Many mailboxes were deleted on purpose, and the program's answer is refused: `... execute ....mailbox_access.accept_smaller`, once.
   6. With `mailbox_approval` at `on`, whoever has left is switched off on the mail server by the same program (section 3, number 3). Look at `mailbox_access.py plan` first: it names
      them. The mail server's RCPT stage must run no other script; the program sets its own there and lets the running server take it over.
   The way back: stop the timer, `mailbox_access.py close`: it takes away what it gave, and every address takes mail again. Accounts of people who have left stay
   switched off, because an old key would work again.
6. Documents: the [emergency account](../sop/documents-emergency-account.md).
7. Optional, not tried: Drive's Admin only by the owner's signature (`drive_admin`, and Drive's role driver `oidc`), see the tool's README.

**Before a planned stop of the business system** (an update, a move), because `watch` ends an hour later: run `content_guard.start`, whose `without_signature` must be empty, and
`content_guard.changes_on_server`, whose mailboxes would be closed meanwhile: the HR Head decides about them first. Compare the clocks of the two servers (`date -u` on each, not more than a
minute apart), also after the stop.

**An installation that already runs** takes the same steps, in the same order. **The way back:** `rollback` with the receipt of the tool, then
`content_guard.stop`; for the documents app `emergency.rollback`. Each puts back what it found.

## 3. The workflow

1. **A person gets their own mailbox.** The administrator types it in the sign-in service. Within five minutes the HR Head is told. They
   approve: the business system signs it. They refuse: the old value is put back. A mailbox somebody else has or had, or a shared one, can only be
   refused here: it opens as a second one (2). For an HR Head the owner answers. Before the answer it opens at `watch` and
   `off`, and stays closed at `on`. Our own onboarding gives nobody a mailbox (an invitation fixes only the sign-in name and the mail
   address), so nothing counts as approved by itself.
2. **A person opens a second mailbox.** The HR Head chooses the mailbox and the person on the key phone and signs. Within about a minute it stands
   beside the person's own mailbox, in our webmail and our phone app; their sign-in stays what it is.
   - **A shared one** (a plain group that is on the list of shared mailboxes): the person reads and sends, until the HR Head closes it. The HR Head
     puts a new group on the list.
   - **Somebody's personal one, after they left** (every staff record of theirs says Left and their account is switched off): read only, with a reason,
     for 90 days (the owner's setting `mailbox_left_days`), or until it is closed or the person comes back.
   - **Somebody's personal one, in an emergency:** read only, with a reason, for 24 hours (the owner's setting). It ends by itself, also when the
     business system is away. Nothing makes it longer: afterwards it is a new decision with a new reason.
     **The person hears it,** in the Desk and by mail to their own mailbox: who, from when to when, and the reason. When, an administrator sets
     (`mailbox_opened_message`): at once, which it starts with (owner, 27 December 2026; replaces ~~when it is over~~ of the same day), and again only if it ended earlier than said; or when it is over. There is no "never".
   - **The owner alone holds that message back,** for an investigation. The HR Head asks, when opening (with "at once" later is too late for the first message) or later; the owner signs. Until the owner has
     answered it waits, but no longer than the end of the opening. After 14 days (the owner's setting) the owner is asked again, every day; without an answer the person is told 7 days after that first question (the same number as for a personal record, `NO_ANSWER_DAYS` in `owner_rules.py`).
   - **An HR Head's own mailbox:** the owner decides, under the same rules; also about somebody who was an HR Head or the owner before, when the role is off and after they have left. An HR Head who should read something themselves asks another HR Head, or the owner.
3. **One person follows another** (owner, 27 December 2026: "build"). Priya has left, Meena takes over:
   - The HR Head opens Priya's mailbox for Meena, once. It stands beside Meena's own as "Priya (left)", with the name the mail server has. Nothing is moved, copied or redirected.
   - A week before the 90 days are over the HR Head is reminded, and can extend it with a reason: 90 days from that day. Otherwise it closes by itself.
   - Priya's address takes no mail any more. The sender hears "Priya no longer works here. Please write to meena@example.com." The HR Head names Meena while opening, or
     separately, or nobody; then, or when Meena leaves too, only the first sentence.
   - Nobody sends as Priya: her account signs in no more, by whatever key. The same happens for everybody who has left, also when nobody reads their mailbox.
   - Her mails stay under the retention rule and in the archive. If she comes back, or "Left" was a mistake, the program switches all of it on again within about a minute.
4. **A mailbox is taken away.** The administrator or the HR Head removes it. Nobody is asked, because nothing opens.
5. **Something else changes** (a sign-in name, a mail address, a chat name, a group that opens content, an administrator of the sign-in service, a
   claims' rule): the owner decides in the list. Told at once is only what breaks a protection (section 4); everything else is a line in Monday's
   report. Approved, it is the new state. Refused, it stays in the list until somebody puts it back.
6. **"Impersonate" is switched on again:** told once. It cannot be approved, only switched off.
7. **An administrator does something in the sign-in service** that leaves no difference: changed and put back, a password set, a secret key
   looked at, a sign-in flow, policy, source, provider, access key or passkey changed, somebody signed in by a recovery flow. Read from the
   service's own event log and told; the same administrator at the same thing again only after an hour. It stays in the list until the owner
   has decided; there is nothing to put back.
8. **Once, for something in the documents app that needs full rights:** the operator opens the emergency account for an hour, the owner types the password.

## 4. The rules

- **One person, one signature.** The signature covers the account's own number, so it works for nobody else, also not after a renaming.
  "One mailbox, one account" would be wrong: some people share one today, and that stays; new ones open it as a second one ([SOP](../sop/mailboxes-and-membership.md)).
- **The HR Head decides about mailboxes** (owner, 27 December 2026: "HR head"; "HR head, after resign or incase of some exigency"). This replaces
  ~~the owner approves each mailbox~~ (26 December 2026) and ~~only the owner opens the mailbox of somebody who left~~ (1 December 2026).
- **HR Head and administrator are two people** (owner, the same day: "administrator and HR head are two separate roles"). Somebody with both
  roles, also by a second account, decides nothing, and the owner is told. Without an HR Head nobody decides; no administrator takes their place.
- **Nobody decides for themselves,** neither about their own mailbox nor for their own reading, also not through a second account. One human is recognised
  by the staff record, its mail addresses and mobile number, and the mail address in the sign-in service.
- **Who no longer works here reads nothing.** A second mailbox closes within a minute when its reader is locked in the sign-in service, or their account here is switched off, or
  their staff record says Left or is not Active any more, also when somebody unlinked it from the account. Any one of the three is enough. If they come back, the mailbox stays closed until somebody decides again.
  - **No staff record ends nothing** (an accountant from outside, somebody who is not linked yet, the owner), and neither does one that was never Active: office staff are saved
    Inactive until the HR Head has set the account and Active. The HR Head sees these readers in a list of their own and links a record or closes the mailbox: when such a person leaves, only their
    account or the lock ends it.
  - While `mailbox_approval` is at `watch` nothing closes that people had before the protection. What the HR Head opened here ends as decided.
- **Who was HR Head or owner is remembered,** by account and by person, so taking the role off does not hand their mailbox to somebody else's decision. Those from before the installation
  are named once at `adopt`.
- **Only two kinds open at all:** the own mailbox of exactly one person we know, and a shared one on the list. Everything else is refused, also in an
  emergency and as somebody's own: the archive, whoever reads it, a program's account, an administrator's account on the mail server, a mailbox nobody
  is known for or two people have, a group with another role or with permissions (told to the owner when people use it). The business system refuses it, and the program on the mail host refuses it by itself.
  This replaces ~~when nobody is known, it opens only as an emergency~~ (27 December 2026, the same day: the archive opened that way).
- The owner's own mailbox is not opened here, and no administrator reads a personal one.
- **Names count as they are, as they were approved, and as they were before.** A name or address an administrator changed makes nobody's mailbox
  nobody's. While such a change of the person or the reader waits for the owner, their mailbox does not open, and what is open is held back.
- **Left** means: every staff record we knew as this person's says Left, no other record was linked meanwhile, and their account is switched off. A
  person without a record of their own has never left; only an emergency opens their mailbox.
- **Everything is asked again at every answer,** each minute: whether the reader is there, became an administrator, has both roles, shares their
  mailbox; whether the mailbox is still of the kind that opens.
- **One bad answer of the mail server forgets nobody.** Who shared a mailbox before is forgotten only when both accounts are in the answer and the
  membership is missing five times in a row. An answer that has lost more than a fifth at once is not believed; the owner is told.
- **What has ended is named to the program until it has looked** at the memberships and folders themselves and says it is gone, also when its own file was lost.
- **Only for a person with a mailbox of their own** that nobody else signs in to: otherwise it would open for them too. When somebody else is
  given that mailbox later, the second one is held back.
- **Told at once** (owner, 27 December 2026): a changed rule or sign-in flow, "impersonate", a sign-in by the recovery way, a log that is missing or
  silent, a protection turned down, one person with both roles, a new administrator of the sign-in service or of Drive. **Everything else is a
  line in Monday's report,** every opening of a mailbox too: a new mail address, sign-in name, chat name, mailbox or secret key, a group that makes nobody an administrator,
  the account of somebody who is none, and a part of the sign-in service that is no rule and no sign-in flow. The report must be turned on (`/admin-report`).
- **Each difference once,** as long as it is there, and those with the same sentence as one message; two roles in one person and a shared mailbox with other rights too, and again only after it had ended. What
  is no difference but a fault (nothing could be read, the list is missing, the mail server names too few) is told again every day it lasts.
- **A warning counts as told only when somebody got it.** When the owner's account is switched off or the notice could not be made, it is tried again every five minutes. A
  trouble that lasts has a mark of its own, which goes when it has ended: it never silences another one.
- **How people sign in** is every flow, stage (the second factor, who somebody is), sign-in from outside (a source, and its links to accounts here), policy, prompt, brand and blueprint of the
  sign-in service, known by the ending of its kind, so a new kind counts too; and who may sign in to which app with which key: OAuth and SAML providers, certificates. All of it is
  told at once. A blueprint can write flows and rules anew, and the event log does not have what it wrote: only that the blueprint itself was changed.
- **A warning names people as the business system knows them:** by the full name of the account here with the sign-in name or address their account there was approved with;
  without one, by that sign-in name. **One rule for both: a name is shown only when it belongs to one person,** compared with every full name, sign-in name and address of all others, also of
  people who are gone. Otherwise it is "Somebody", also after the owner agreed to the name, and the account waits in the owner's list with who else has it. Until the owner agrees, it takes no
  name from anybody. A name that only looks alike (another letter, an added initial) is not recognised. Two accounts of one person
  that share an address are "Somebody" too when that address is the sign-in name. **Do not agree to a row that says somebody else has that name:** have that account renamed or deleted first, and look in the sign-in service's own log for who made it. After a yes both people are "Somebody" in warnings.
  The full name is kept sealed as it was when the person was first seen: a later change here gives nobody a colleague's name. For an administrator of the
  sign-in service such a change, or an account here that they did not have, waits in the owner's list and is told like a change of their account; for others the kept name stays. People with
  the same full name are all called by their sign-in names, also after the owner agreed to such a name; the list says who else has it. Never by the name shown in the sign-in service, which everybody can write. An administrator's changed shown name is told like any other change of their account.
- **Nobody writes into a warning about themselves.** Names and values from the sign-in service, the mail server and the accounts stand on one line, without
  invisible characters and double quotes, cut at 60 characters (addresses and lists of names at 120). The whole value stands in the owner's list.
- **One value nobody thought of stops nothing else.** Each event and each check fails by itself; an event that cannot be read is told as a part of the record that is
  missing, and a comparison that fails counts as not made, which the owner hears after an hour. A date in the future hides no event that follows.
- **The first day brings one notice.** On a site where this was silent before, and when set-up ends, what was there already is told one a day, the gravest first; all of it
  stands in the owner's list from the start. What happens from then on is told at once. The beginning is kept sealed, not in the database.
- **A membership typed on the mail server** is a line in the report; with `mailbox_approval` at `on` it is taken away within a minute.
- **Acting as somebody else gives no mail and no chat,** even if "impersonate" is on again. The Desk refuses it too (`portal/same_person.py`).
- **Taking away is free, giving is a decision.** Names people have or had stay theirs: somebody else with one of them is told. A first
  chat name, sign-in name or mail address nobody has or had is not. A first mailbox always is: it may hold mail without having a person.
- **The gravest first, and one of each kind in turn.** Of what is told at once, at most ten notices at one comparison: "impersonate", rules and administrators first, then
  one of each other kind in turn, the oldest accounts first. So no flood of made-up changes holds back a real one. "More changes wait" says so, at most
  once an hour. Of made-up or set-up things 200 of a kind stand in the list, and one line says there were more. Changed sign-in
  flows and rules are counted apart from apps and keys, and their line is told at once too, so 200 harmless changes hide no grave one, and the error log has each that the list leaves out; accounts that exist always stand in it.
- **A lost signature** of an approved mailbox is stored again at the next comparison.
- **A missing, altered or old setting at the sign-in service counts as `on`,** and is put back within five minutes. `off` and `watch` are signed
  for one hour and renewed every half hour, because every site begins at `watch`: without an end, an administrator could keep that signature and put it back for
  good. **When the business system is away for days,** the setting therefore becomes `on` after at most an hour. The signatures of approved mailboxes have no end: they
  stay open. Closed is only a mailbox that nobody has approved, until the business system is back.
  An end more than two hours ahead does not count either, so a wrong clock of the business system makes the setting `on`, never `watch` for a year.
- **Without the event log the comparison goes on:** people, rules and the setting. That the log cannot be read is told after an hour and every day.
  An empty log is no proof: the business system stores the setting every half hour, also at `on`, and the log must show that. When it does not for an hour, it
  counts as not read.
- **Until a text is agreed nobody sees it,** never a bare code; the administrators' error log has it, and it is told as soon as the
  text is there.
- **A sign-in service that does not answer** is no difference. After an hour the owner is told that nothing could be compared, and again every day it lasts.
- **Chat has no administrator** and no address that leads to Synapse's admin interface. **Drive's Admin is only the owner's.**
- **The documents app has one superuser,** the emergency account: off, for at most four hours at a time, at an address that works once.

- **Every opening and closing of a mailbox is a line** with whose act it was (`by`, and `role`: `hr_head` or `owner`). The [record of administrators](admin-record.md) takes the lines
  over every ten minutes, into its chain and the copy on the other server, and keeps them as long as its own. Here they stay sealed for 100 days, and in any case until they were
  taken; there is no cap. If an older state is put back, so that lines may be missing, the owner is told and Monday's page says that it is not complete.
- **During set-up nobody gets a message** about a mailbox opened, given or closed (owner, 27 December 2026: "exempt all this ethic stuff from implementation and migration phase"): until the
  first owner has confirmed the handover. The owner hears only of their own access and of tampering: a changed claims' rule, "impersonate", a log with a part missing, a
  protection turned down, a list that is missing. The rest of what is told at once follows after the handover, if it is still so. Everything is still a line and stands in the lists. What was opened before the handover is not told later either; a migration window for an administrator
  later does not silence the HR Head's openings. Asked when the act happens, in one place, `mailbox_access.quiet`, which asks `personal_window.quiet`.
- **The person is told** (owner, 27 December 2026: "build the message after the 24 hours"; "b or c keep it admin configurable item"). Not for a shared
  mailbox, and not when they have left: that is a line in Monday's report, and who comes back is told then. It is sent when the mail server has taken the
  reading away (at most an hour later), and not while a second emergency on the same mailbox runs (at most `mailbox_hold_days`). A notice or mail that failed
  is made again every hour; after a day it is a line in the report. What the setting was at the start counts; a change of it is a line in the report.
- **The mail server refuses during delivery** (the SMTP command RCPT) and writes no reply. So there is no loop between two automatic systems, and nobody whose address was
  forged gets a mail from us. The *sender's* mail server tells its own sender; a colleague sees it in the webmail at once.
- **The successor's address is told only to** a colleague who is signed in, or when the sender's domain names the sending server as its own (SPF pass). Everybody else gets the first
  sentence only, so somebody who tries addresses under a false name collects no new one. It is always the successor's own approved mailbox on our mail server, never an address somebody
  typed. Of Priya only the first name is told.
- **Who has left** is the same question as for opening: every staff record of theirs says Left and every account is switched off. **Back** is only an account that is switched on, or a known staff
  record that no longer says Left; not a changed name, a newly linked record or a missing answer. Both are lines in Monday's report. The owner's account is never switched off this way.
- **The ways behind the address are closed too.** The program takes the account off the mail server's lists, switches off its own rules (forwarding, automatic replies) and cancels what still waits
  to be sent. Once the address is refused, the mailbox itself takes nothing either: a colleague whose own rule still sends there gets the server's notice, a stranger never does. If she comes back, her
  lists and rules come back within a minute; the cancelled mail stays in her mailbox and does not go out.
- **Switched off** means that the account loses the rights to sign in and to send. App passwords and API keys never have more rights than their account, so they stop too; they are not deleted.
  Her other addresses (aliases) belong to the same account and are refused with it.
- **While somebody reads, nothing of ours tells the person:** an HR Head does not see their own mailbox in the list, and the administrators' records say only
  "a personal mailbox opened". The reader can mark, move and delete nothing, so an unread mail stays unread.

**What the person could notice while somebody reads**

- The webmail's page of whom one shares folders with shows the reader's name, and so would another mail program that shows a folder's rights.
  The person could even take the share away there; within a minute the program gives it again.
- An administrator can look at the mail server or read the sent mails in the business system. The message there holds the reason.

**What stays open**

- **Of a mailbox that takes no mail:** mail of hers that is on its way out in that very minute can still go, and so can one she sent in the name of a shared mailbox and timed for later: it belongs to that
  mailbox. A list outside our server still writes to her address and is refused. A mailing list with nobody else on it refuses its mail. If the domain sends mail to unknown addresses to her mailbox,
  the program says so and changes nothing. A spam sender with a domain of their own can ask for her address and hears the successor's.
- An administrator who says Left and switches the account off also stops that person's mail. Monday's report has the line.
- Whoever holds the mail server's administrator login opens every mailbox there, and can share a folder by hand; the program sees memberships, not such shares.
- **What the reader copied or forwarded stays with them** when the mailbox is closed, also after an emergency.
- An HR Head and an administrator together can say Left and switch the account off while the person still works here. Monday's report shows it.
- The program knows a program's account by its role, permissions and password, and the archive's reader by the shares. An ordinary account that only a
  program uses looks like a person's; it does not open either, because no person is known for it.
- When the program's file is lost and the business system does not answer, an emergency ends only when it answers again.
- A second account that shares neither staff record, address nor mobile number with the first is not recognised.
- While our mail server does not answer, or the program there is stopped, an opening that has ended stays. The owner is told after an hour.
- Whoever administers the sign-in service can still make a recovery link for Priya's account and sign in as Priya. Priya's own passkeys stay, and
  the service's event log shows it. Nothing here stops or tells it.
- Making a recovery link leaves nothing in the event log; only its use is told. The switch "impersonate" is compared, but on and off again
  between two comparisons is seen only when somebody used it.
- They can delete events. One that was read before (the last ten minutes) is missed and told; a change, its undoing and the deletion of both
  events within five minutes is not seen.
- What is changed on the server itself (`ak shell`, blueprints, the database) is not in the event log. What the business system's own account
  does is not told; looking at its key is.
- A signature of the setting `watch` from the last hour can be put back after the owner chose `on`: up to five minutes, and the owner is told.
- They can rewrite the claims' rules. The owner is told within five minutes.
- A mailbox a person had, with approval, and lost can be put back with its old signature. The owner is told within five minutes.
- A changed chat name or sign-in name counts at once in chat and Drive. The owner is told within five minutes; it is not prevented.
- Until Drive's role driver is changed, an Admin of Drive can make another one, and nothing here sees it.
- The person with access to the server can do everything.

## 5. In the code

| Part | Where |
|:--|:--|
| The approved state, the signature, the comparison | `erpnext_drive_integrations/custom_hr/content_guard.py` (kept sealed in the sign-in registry, outside the database) |
| The message to the person, and who holds it back | `erpnext_drive_integrations/custom_hr/mailbox_message.py` |
| Who decides about a mailbox, second mailboxes, the lines for Monday | `erpnext_drive_integrations/custom_hr/mailbox_access.py` (its own sealed row beside it) |
| One person follows another: longer, the reminder, the successor, who has left | `erpnext_drive_integrations/custom_hr/mailbox_left.py` |
| The program on the mail server | `integrations/mail/mailbox_access.py`, for people who have left `integrations/mail/mailbox_left.py` |
| The sign-in service's half | `integrations/authentik/content-guard/content_guard.py` |
| The documents app | `integrations/dms/cloud_session/emergency.py` |
| Tests | `tests/test_content_guard.py`, `tests/test_mailbox_access.py`, `tests/test_mailbox_left.py`, `tests/test_content_privacy_setup.py`, `integrations/dms/test_native.py` (a real Django) |
| Register | AUTHENTIK-24, DMS-7, MAIL-11, MAIL-12, WEBMAIL-7 |

**Calls** (phone app, the owner): `content_guard.content_changes` (GET) and `content_guard.content_change_decide` (POST: `ids`, `approve`, `request_id`; answers
`stays`, what only the sign-in service can put back). Refusals: `phone_only`, `owner_only`, those of every owner decision, `not_found` (the list
changed since it was read), `server_only` (not started, or its state cannot be read), `signin_service_error` (the sign-in service did not answer
or refused), `request_too_old` (a comparison was faster: ask again).

**Calls** (phone app, the HR Head, and the owner for an HR Head): `mailbox_access.mailbox_list` (GET), `mailbox_open` (`mailbox`, `reader`, `reason`,
`emergency`, `hold_back`: why the owner should hold back the message), `mailbox_close` (`id`), `mailbox_share` (`mailbox`: a new group onto the list), `mailbox_change_decide` (`ids`, `approve`), each POST with `request_id` and signed on the key phone (kind `approve`).
Refusals: those of every signed decision, `not_found`, `server_only`, `signin_service_error`, `request_too_old`, and the `mailbox_...` codes of section 8.
**The message:** `mailbox_message.mailbox_message_hold` (`id`, `reason`: the HR Head asks), `mailbox_message.mailbox_message_decide` (`id`, `hold` 1 or 0: the owner
alone), POST, signed, with `request_id`.
**After somebody left:** `mailbox_open` takes `successor` 1 (the reader takes over); `mailbox_left.mailbox_extend` (`id`, `reason`; answers `until`) and `mailbox_left.mailbox_successor` (`mailbox`,
`successor`: a user, or nothing), both POST, signed, with `request_id`.
**The program:** `mailbox_access.openings` (POST, header `X-Mailbox-Access-Token`).

**On the server:** `public_key`, `start`, `changes_on_server`, `decide_on_server` (takes a mailbox back, never gives one), `drive_admin`, `stop`;
`mailbox_access.adopt`, `accept_smaller`.

| Setting | Default | Range | Who |
|:--|:--|:--|:--|
| `cloud_content_guard.groups` (site config) | `Mail Archive Readers`, `authentik Admins` | more names; the two always count, and every administrator of the sign-in service whatever the group | operator |
| `mailbox_approval` (Phone App Settings) | watch | off: nobody is told of a mailbox; watch: it opens, the HR Head is told; on: it stays closed until the HR Head approved it | owner |
| `mailbox_emergency_hours` (Phone App Settings) | 24 | 1 to 72 | owner |
| `mailbox_left_days` (Phone App Settings) | 90 | 14 to 365; counts for what is opened or extended after the change | owner |
| The reminder before that end | 7 days | fixed in code | - |
| `mailbox_opened_message` (Phone App Settings) | at_once | at_once: when it opens; over: when it is over | administrator |
| `mailbox_hold_days` (Phone App Settings) | 14 | 1 to 90 | owner |
| Days without an answer to the question whether to hold back longer, until the person is told | 7 | fixed in code, one number for mailboxes and personal records | - |
| `cloud_mailbox_access.token_sha256` (site config) | none: the program gets no answer, nothing opens | 64 hex digits | operator |
| How often the program asks | every minute | the timer | operator |
| Silence of the program | 15 minutes: no new decision; 1 hour: the owner is told, then daily | fixed in code | - |
| `cloud_content_guard.recovery_flows` (site config) | our own recovery flow and the brand's | more slugs; the two always count | operator |
| How often | every 5 minutes | fixed in code | - |
| How long a signed `off` or `watch` counts | 1 hour, renewed at half | fixed in code | - |
| Silence before the owner is told | 1 hour, then daily | fixed in code | - |
| Emergency account | 60 minutes, 5 tries, only on its own page; a session ends with its opening; it keeps its name and number, and whoever became a superuser meanwhile is none afterwards | 1 to 240 minutes, for each opening | operator |

**What a comparison costs:** four requests up to 100 accounts and 100 events and one more for each further 100, every five minutes; one more
when somebody signed in. The number of accounts has no limit.

## 6. Drive's own log (P398, not built)

Drive has a service that writes down who read, shared and deleted which file. What it needs is with the owner; it is not switched on.

## 7. Not tried yet

The program on a real mail server: membership and folder shares given and taken, and both seen in the webmail and the phone app as a second mailbox;
for somebody who has left the list in MAIL-12 of the [register](../upstream-customizations.md); the tool on a real authentik; a webmail sign-in with a refused and an approved mailbox; a real update of authentik (its own
mappings may change: the owner is then asked once); Drive with the role driver `oidc`; Paperless itself starting with the emergency account.

## 8. Texts

**Agreed by the owner on 27 December 2026.**

To the owner, at once ("yes, these texts are fine, put them in"). `{by}` and `{name}` are "Somebody" where the service does not say who. Which rule or
sign-in flow it was stands in the error log and in the owner's list, not in the sentence.

| Code | Text |
|:--|:--|
| `notice_content_impersonate` | Administrators can sign in as other people again. Have it switched off. |
| `notice_content_drive_admin` | {name} became Drive's administrator without your approval. |
| `notice_content_groups` | {name} is now in: {value}. Do you agree? |
| `notice_content_rules` | The rules for opening mail, files and chat were changed. Did you know about this? |
| `notice_content_setup` | {by} changed how people sign in. Did you know about this? |
| `notice_content_account` | {by} changed {name}'s account in the sign-in service. Did you know about this? |
| `notice_content_recovery` | {name} signed in with a recovery link. Did you know about this? |
| `notice_content_lowered` | The protection of mailboxes was turned down. If this was not you, call the person who runs the server. |
| `notice_content_silent` | We could not check for 1 hour who may open mail and files. Call the person who runs the server. |
| `notice_content_unreadable` | The list of who may open mail and files is missing or was changed. Call the person who runs the server. |
| `notice_content_log` | Part of the sign-in service's record is missing. Call the person who runs the server. |
| `notice_mailbox_two_roles` | {name} is HR Head and administrator. That must be two people. Until then {name} cannot decide about mailboxes. |
| `notice_mailbox_shrunk` | The mail server suddenly names far fewer mailboxes than before. Call the person who runs the server. |
| `notice_mailbox_special` | The shared mailbox {mailbox} gives its members other rights too. It is not opened for anybody. Call the person who runs the server. |
| `notice_mailbox_hold_asked` | {by} asks not to tell {whose} yet that the mailbox was opened. Do you agree? |
| `notice_mailbox_hold_again` | {whose} still does not know that the mailbox was opened. Hold the message back longer? |

In Monday's report, about a message that is held back:

| Code | Text |
|:--|:--|
| `line_mailbox_asked` | {by} asked the owner not to tell {whose} yet that {name} opened the mailbox. Reason: {reason} |
| `line_mailbox_held` | {by} decided that {whose} is not told until {value} that {name} opened the mailbox. Reason: {reason} |
| `line_mailbox_released` | {by} decided that {whose} is told that {name} opened the mailbox. |
| `line_mailbox_untold` | {whose} could not be told yet that {name} opened the mailbox. We keep trying. |
| `line_mailbox_gone` | {whose} has left and was not told that {name} opened the mailbox. |

What the HR Head or the owner is refused with. Every one ends with "Nothing was changed."; the phone app draws them from the codes.
`mailbox_second_only` has the general sentence, because its own was not shown to the owner.

| Code | Text |
|:--|:--|
| `mailbox_hr_head_only` | Only the HR Head decides this. |
| `mailbox_no_hr_head` | There is no HR Head yet. Ask the owner. |
| `mailbox_two_roles` | You are HR Head and administrator. Ask the owner to change one of the two. |
| `mailbox_owner_decides` | Only the owner decides about this mailbox. |
| `mailbox_not_for_yourself` | You cannot decide this for yourself. Ask another HR Head or the owner. |
| `mailbox_reason` | Please write why. |
| `mailbox_still_here` | This person still works here. It opens only in an emergency. |
| `mailbox_open_already` | This mailbox is already open for this person. |
| `mailbox_own_already` | This is already the person's own mailbox. |
| `mailbox_reader_own` | This person needs a mailbox of their own first. |
| `mailbox_reader_admin` | An administrator cannot open somebody's personal mailbox. |
| `mailbox_second_only` | This could not be done. |
| `mailbox_of_the_owner` | This mailbox cannot be opened. |
| `mailbox_not_one_person` | This mailbox cannot be opened. |
| `mailbox_not_ready` | This does not work at the moment. Try again in a few minutes. |
| `mailbox_name_waits` | A name or mail address was changed and the owner has not answered yet. Try again after that. |
| `mailbox_not_longer` | Only the mailbox of somebody who has left can stay open longer. |

For a person who follows another. The first goes to the HR Head; the others are lines of Monday's page.

| Code | Text |
|:--|:--|
| `notice_mailbox_left_ends` | {name} can read the mailbox of {whose}, who has left, until {until}. Extend it if {name} still needs it. |
| `line_mailbox_extended` | {by} let {name} read the mailbox of {whose}, who has left, longer, until {until}. Reason: {reason} |
| `line_mailbox_successor` | {by} decided that people who write to {whose}, who has left, are told to write to {name}. |
| `line_mailbox_nobody` | {by} decided that people who write to {whose}, who has left, are told no other address. |
| `line_mailbox_off` | {whose} has left. {mailbox} takes no mail and sends none. |
| `line_mailbox_back` | {whose} is back. {mailbox} takes mail and sends again. |
| `line_mailbox_left` | {by} let {name} read the mailbox of {whose}, who has left, until {until}. Reason: {reason} |

To the person:

| Code | Text |
|:--|:--|
| `notice_mailbox_opened` | Your mailbox was opened for {name} from {start} to {end}. Reason: {reason}. Questions? Ask HR. |
| `notice_mailbox_open_now` | Your mailbox is open for {name} until {end}. Reason: {reason}. Questions? Ask HR. |

**These still wait for the owner.** The first two reach nobody until then: they stand in the administrators' error log. The next three are already drawn in Monday's report
with the sentences of `admin_record/rules.py`, which the owner has not seen.

| Code | Proposal, or what Monday shows |
|:--|:--|
| `notice_content_more` | {count} more changes wait in the list. |
| `notice_mailbox_waits` | HR Head: {name} was given the mailbox {value} as their own. Do you agree? |
| `line_mailbox_listed` | {by} put {mailbox} on the list of shared mailboxes. |
| `line_mailbox_when` | {by} changed when people hear that their mailbox was opened in an emergency: {value}. |
| `line_mailbox_again` | {whose} still does not know that {name} opened the mailbox. The time is over, and the owner was asked again. |
| `line_mailbox_no_answer` | {whose} is told now that {name} opened the mailbox: the owner did not answer for {value} days. (Proposal; until it is agreed there is no line, only the error log.) |
| `line_mailbox_title` | Not used: the page has its agreed title, "Who was let in, ...". |

**Lines of Monday's report that the owner agreed with the page** on 27 December 2026 ("yes, the page is fine as it is"):

| Code | Text |
|:--|:--|
| `notice_content_username` | {by} gave {name} the sign-in name {value}.{used} |
| `notice_content_email` | {by} gave {name} the mail address {value}.{used} |
| `notice_content_mailbox` | {by} gave {name} the mailbox {value} as their own.{used} |
| `notice_content_chat` | {by} gave {name} the chat name {value}.{used} |
| `notice_content_secret` | {by} looked at or renewed a secret key of the sign-in service. |
| `line_mailbox_shared` | {by} let {name} open the shared mailbox {mailbox}.{why} |
| `line_mailbox_emergency` | {by} let {name} read {box}, as an emergency, until {until}.{why} |
| `line_mailbox_ended` | {name} can no longer open {box}. It ended by itself. |
| `line_mailbox_closed` | {by} closed the mailbox {mailbox} for {name}. |
| `line_mailbox_own` | {by} approved {mailbox} as the own mailbox of {name}. |
| `line_mailbox_unknown` | {name} was given the mailbox {mailbox} on the mail server. The HR Head did not decide this. |
| `notice_content_groups`, on Monday | {by} changed the groups of {name}. They are now: {value}. |
| `notice_content_account`, on Monday | {by} changed the account of {name}, or its password. |
| `notice_content_setup`, on Monday | {by} changed the sign-in service: {name}. |

The emergency page of the documents app: "Emergency sign-in", "Password", "Sign in", "This password is not right. Try again."

## 9. SOPs and related guides

- SOPs: [acting as somebody else is off](../sop/admin-impersonation.md), [mailboxes](../sop/mailboxes-and-membership.md),
  [mail archive](../sop/mail-archive-access.md), [the documents app's emergency account](../sop/documents-emergency-account.md),
  [Drive's Admin](../sop/drive-spaces-and-access.md).
- Guides: [the owner and the administrators](owner-and-administrators.md), [mail](mail.md), [documents](documents-dms.md), [chat](chat.md).
