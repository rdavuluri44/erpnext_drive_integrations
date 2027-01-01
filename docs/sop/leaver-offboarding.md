# When someone leaves: closing every way in

**Status:** draft for the owner's review. The manual checklist below is what has to be done **today**; the
automatic part decided on 26 November 2026 (P82, P95) is not built yet · **Owner of this SOP:** HR · **Last
reviewed:** 1 December 2026 (the owner's decisions on files, retention and the checklist, P160)

## Purpose

A person who has left must not be able to sign in, read mail or files, or be marked present. Today nothing does
this by itself: each app has its own account, key or membership, and until this SOP no record described the steps.
The owner decided that the **exit procedure in Frappe HR** will trigger the removal of the person's sign-in keys,
devices and sessions and purge their data in the mobile app, with their face templates deleted too; until that is
built, the admin does it by hand from this list on the day HR records the exit.

## Who

- **HR:** records the exit in Frappe HR and tells the admin the last working day.
- **Admin:** closes the accounts and memberships.
- **HR Exec** of the project (or the HR Head or the admin): asks for the leaver's workers to change team, which the
  approver the approval screen names decides (P159: nobody moves workers directly; a project manager never asks).
  **The admin:** changes the site's members (approvals).
- **Owner:** decides the open points below.

## When

On the last working day, at the agreed time. For a dismissal or a suspected misuse: at once, before the person is
told where that is possible; steps 2 and 3 first.

## Steps

1. **HR:** record the separation in Frappe HR (an **Employee Separation** record, made from the separation
   template, which lists every step below as an activity) and set the employee's status to Left with the relieving
   date. Tell the admin and the project manager.
2. **Sign-in service (admin):** **deactivate** the person's account, **never delete it** (owner, 1 December 2026:
   a deleted account's names could later be given to someone else, for example their chat name). Remove their
   passkeys and any recovery invitation; end all their sessions; remove them from every group (approved users,
   exception group, testers, archive readers).
3. **ERP (admin):** disable the person's ERP user; check that no API key or token is left on it.
4. **Attendance (HR Exec, then the admin):** if the person was a supervisor or engineer, the HR Exec asks for their
   workers' team changes to another supervisor of the same department and has them approved first (the system
   refuses to remove a supervisor who still has active workers; [teams](field-teams.md)); the admin then removes them
   from every Field Site. If they were a project manager, the admin adds another project manager first. Decide their
   own waiting attendance entries before the account closes.
5. **Mail (admin):** remove the person from every shared mailbox and send-as right. Mailboxes are shared in the
   present setup (owner, 26 November 2026). **A personal mailbox** (the few moved from the old provider, owner,
   27 November 2026) is not deleted or redirected: once the staff record says Left and the account is
   switched off, it takes no mail and sends none within about a minute (with the release of [content privacy](../guides/content-privacy.md); before that
   nothing does this by itself). A sender hears that the person no longer works here, and the successor's address if the HR Head named one. The program takes the person off
   the mail server's lists, switches off their own rules and cancels mail that waits to be sent. Tell colleagues whose rule still sends there: they get the server's notice. It is kept under the retention rule, and only
   the HR Head decides who may read it, on the key phone, with a reason, once the employee is set to Left (owner, 27 December 2026;
   replaces ~~only the owner~~, 1 December 2026). Company mail is
   kept under the retention rule; do not delete it.
6. **Drive, documents and chat (admin):** end their sessions and app tokens. Hand over shared spaces they managed to
   their manager. **Their personal files are kept for 90 days after the relieving date, then deleted** (owner,
   1 December 2026; this replaces "nothing is deleted" of 26 November 2026):
   - **day 1:** tell the manager the date of deletion; the manager moves any work file they want kept into the
     team's space before then;
   - **legal hold:** if HR or the owner has put the person under a legal hold (ticked on the separation record),
     nothing is deleted until the hold is lifted;
   - **day 90:** the admin deletes the personal files and ticks the activity. Until P160 is built this is done by
     hand; afterwards the system does it, and the 90 days become an admin setting.
7. **Phone and computers:** ask the person to remove UNformat ERP; when P82 is built, removing the key in the sign-in
   service makes the app purge itself. **If they were an administrator** of the sign-in service, another administrator switches
   the account off there by hand and ends its sessions: the business system can't suspend an administrator's key
   ([the phone's key](phone-key.md)). Remove their computers from the allowed list when computer binding exists.
   Where phones join the private network (P241, once switched on): open **Devices** and check that no phone node
   names the person (the server removes them when the user is disabled; remove any that is left).
   **Windows clients (P198, when in use):** remove each of the person's devices (`wc-...`, from the approval record) as in
   [the private network's devices](private-network-devices.md). Disabling the user does not do it, and neither does
   removing the program from the PC. Without a sign-in nothing renews it any more, but it stays for the rest of its 30 days.
8. **Face data (P95, when in use):** it is deleted **automatically when the employee's status is set to Left**
   (resignation or termination), and only then: nobody removes a face by hand, HR and the admin included (owner,
   1 December 2026: "there's no removing a face. It happens only upon resignation or termination"; P159). Inactive
   or Suspended keep the face. For a field worker, only the **HR Exec of the project, the HR Head or the admin**
   sets the status to Left (P159). Set it on the last working day: the worker's team ends and their waiting team
   requests close, and the project manager and the HR Head are told. Then the **HR Head** (who reads Field Face
   Enrolment) checks that the worker no longer appears there; the phones delete the face at their next face
   download, and the supervisors see it as removed in their people list for 30 days. An employee record with a
   registered face cannot be deleted before it is set to Left. **A rehire is a new onboarding:** a new first team
   asked for and approved, and a new face registered (with HR's identity check in person) and confirmed.
9. **Check from outside:** try the person's sign-in the next day (it must be refused), and look at the sign-in
   service's device and session list for anything left.

## After the person has left: who may open what

Owner, 1 December 2026. Nobody else opens a leaver's things, and every opening is recorded (who, when, what) on the
separation record:

| What | Who may open it |
|:--|:--|
| Work files | The person's manager |
| HR records | HR |
| Mail | Whom the HR Head names, read only, with a reason (owner, 27 December 2026; ~~the owner~~, 1 December 2026) |

The same rule applies when a single item is restored for someone other than its owner (`restore-one-item.md`).

## Checks

- Sign-in refused; no session, passkey or group left on the account; the account is deactivated, not deleted.
- ERP user disabled; no site membership; no workers or approvals still pointing at them.
- No shared mailbox or send-as right. A mail to their own address is refused, with the right sentence.
- Where phones join the private network (P241): no phone node in Devices names the person.
- Windows clients (P198): every device on the person's approval record is gone from Devices.
- The manager knows the deletion date of the personal files; the legal hold is ticked if there is one.
- On day 90: the personal files are deleted (unless held).

## Record

**The Employee Separation record in Frappe HR** (owner, 1 December 2026). Its activities, from the separation
template, are the steps of this SOP:

1. sign-in account deactivated (never deleted);
2. ERP user disabled;
3. team and site memberships ended;
4. shared mailboxes and send-as rights removed;
5. Drive, documents and chat sessions ended, and shared spaces handed over;
6. phone and computers;
7. face data removed (automatic on Left; checked);
8. personal files: manager told, then deleted on day 90, or held.

Each activity is ticked with who did it and when. Every later opening of the person's files, HR records or mail is
added there too.

## When it goes wrong

- **The person still has company data on a private phone or computer:** tell the owner; ending the sessions and
  keys stops new access, it does not remove what was already downloaded.
- **A step cannot be done (for example the only approver of a site is leaving):** the project manager and admin
  fix the assignment first; do not leave the account open "for a few days".
- **The person returns:** a new invitation or onboarding, with fresh checks; do not re-enable old keys. Their mailbox
  takes mail again as soon as the staff record or the account is on again; look first that no old app password or API key is left on it.

## Decisions behind this SOP

- 26 November 2026: mailboxes are shared, so nothing is redirected. ~~Personal files stay; nothing is deleted.~~
  Replaced on 1 December 2026 by the 90-day rule above.
- 1 December 2026 (owner, "as recommended"):
  - who may open a leaver's work files, HR records and mail (the table above), each opening recorded;
  - personal files kept 90 days, then deleted; the manager moves work files first; a legal hold keeps everything;
  - the checklist lives on the Employee Separation record;
  - sign-in accounts are deactivated, never deleted.

No open points.

## Private companion

The admin screens and names of the groups, mailboxes and spaces, and each app's own steps, are in the private
operations repository.
