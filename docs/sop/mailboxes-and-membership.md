# Mailboxes: who may use which, and send as whom

**Status:** in use · **Owner of this SOP:** admin · **Last reviewed:** 18 December 2026 (P294)

## Purpose

Being allowed into Mail in the sign-in service does not by itself give anyone a mailbox or the right to send as one.
Both are set deliberately on the mail server, by hand, for each person. A wrong membership lets someone read or send
mail meant for others, so the steps are written here.

## The kinds of mailbox

- **Shared mailboxes** (owner, 26 November 2026): a mailbox for a role or an office, used by its named members.
  This is the normal case: "mailboxes are shared in the present setup".
- **Personal mailboxes:** the owner decided on 27 November 2026 that three mailboxes moving from the old provider
  move as personal mailboxes (P19, paused until sign-up and enrolment are ready). **Both kinds are kept** (owner,
  1 December 2026, "as recommended"): shared mailboxes stay the normal case, and these personal mailboxes are used by
  their one person. When that person leaves, the personal mailbox is **kept under the mail retention rule, nobody
  signs in to it any more, and only the owner opens it** (`leaver-offboarding.md` step 5). The phone app lists every
  mailbox a person reaches, shared or personal.
- **`noreply`:** the shared sender address of the ERP and the sign-in service; only their two service accounts are
  members ([sender accounts](mail-sender-accounts.md)).

## Who

- **Owner:** decides who is a member of each mailbox and who may send as it.
- **Admin:** adds and removes members and send-as rights on the owner's word.

## When

- A person joins, changes role or leaves ([joiner access](joiner-access.md), [leavers](leaver-offboarding.md)
  step 5).
- Once a quarter: compare each mailbox's members with the people who should be there.

## Steps

1. On the owner's word only; note who asked, which mailbox, which right (member, send-as).
2. On the mail server, add the person to the mailbox's group, and give send-as only if the owner said so.
3. **Give the person the mailbox in the sign-in service** (one list, owner, 18 December 2026): in its admin screens,
   Directory, Users, the person, edit, Attributes, add the line `office_mailbox: <their mail login>` (the mail
   server account they sign in as, for example a shared mailbox's address) and save. That one field lets them into
   webmail (the `office_mail` scope mapping reads it) and tells the ERP they have a mailbox: the Desk's Mail opens
   webmail and the phone app offers Mail, within five minutes. **Taking a mailbox away** is removing that line. A
   person without it is refused at webmail and sees "You don't have a mailbox yet. Ask your administrator." in the
   Desk's Mail. Only on a site whose ERP has no sign-in service account (`cloud_signup_authentik`) does the ERP fall
   back to `cloud_mail_logins` and the mail server's list; keep that the same there.
4. **Never give a person a password, an app password or an API key on a mailbox**: people sign in only through the
   sign-in service, in our own clients (owner, 29 November 2026, P18).
5. Check: the person sees the mailbox in the webmail, and the phone app lists every mailbox they reach.

## Checks

- Each mailbox has the members the owner named, and no one else.
- No person holds a password, app password or API key on the mail server.

## Record

The mailbox, its members and send-as rights, who asked and when: in the private companion.

## When it goes wrong

- **Someone reads a mailbox they should not:** remove them at once and tell the owner; the archive reader's log and
  the mail server's sign-in log show what was opened.
- **A person asks for a mail app on another device:** refused; only our webmail and our phone app can sign in.
- **A person with a mailbox sees "You don't have a mailbox yet. Ask your administrator." in the Desk's Mail:** their
  `office_mailbox` is missing or empty on their person in the sign-in service (step 3), or they are a different
  person there (another account with the same address). Set it, then wait up to five minutes (the ERP keeps the
  answer that long).
- **A person without a mailbox reaches the sign-in service's error page from Mail:** the ERP could not ask the sign-in
  service (it was away, or the ERP's account there is missing: the ERP's error log says "The sign-in service did not
  say whether this person has a mailbox"), and then fell back to the mail server's list. The refusal itself is right.

## Decisions behind this SOP

- 26 November 2026 (owner): mailboxes are shared; nothing is redirected for a leaver.
- 27 November 2026 (owner, P19): three existing mailboxes move as personal mailboxes; mail only, contacts and
  calendars stay out of scope.
- 29 November 2026 (owner, P18): mail only in our own clients.
- 1 December 2026 (P141, P149): the phone app lists every mailbox a person reaches, and a new-mail alert, without
  content, goes to everyone who reaches that mailbox.
- 18 December 2026 (owner, P294, option B): one list of who has which mailbox, the person's `office_mailbox` in the
  sign-in service, read by both the webmail sign-in and the ERP. Replaces the hand-written table in the scope mapping
  and, where the ERP can ask the sign-in service, `cloud_mail_logins`.

## Private companion

The mailboxes, their members and the sign-in mapping are in the private operations repository.
