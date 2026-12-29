# Sending a full copy by email

**Status:** partly (the server rule and its record are built, not yet on the test site; the Desk's mail dialog
and the mail clients have no "legal copy" choice yet, so today the steps use the calls; the list of reasons waits
for the lawyer) · **Owner of this SOP:** admin · **Last reviewed:** 5 December 2026

## Purpose

Links are the rule; a full copy is sent only where legally required to assert our rights later (owner,
4 December 2026; P17). The system checks the recipients, the reason and the note, and records the send. A person
still decides that the law requires the document itself, and chooses the reason.

## Who

- **Employee (sender):** a person who may mail the ERP record, or may read the file.
- **Admin:** keeps the list of legal reasons (`legal_reasons`) and our own mail domains (`company_mail_domains`)
  in File Link Settings.
- **Lawyer:** confirms the reasons before the admin lists them.

## When

When a document must travel in full, for example a notice a contract requires to be sent as the document itself.

## Steps

**Once, by the admin**
1. Ask the lawyer for the reasons that justify a full copy. Enter them in File Link Settings, `legal_reasons`,
   one a line. Enter our own mail domains in `company_mail_domains`. While either list is empty, every full copy
   is refused (`legal_copy_not_set_up`).

**Each time, by the sender**
1. Confirm every recipient is outside the company. A full copy to a colleague is refused
   (`legal_copy_inside`): send a link.
2. Mark "legal copy", choose a listed reason and add a note of at least 5 characters saying why the document
   itself is needed (which clause, which notice).
   - From the ERP: the mail call takes `legal_copy`, `legal_reason` and `legal_note`; the document's PDF and every
     file named in the mail are then attached, exactly as recorded. No copy goes to yourself.
   - From a mail client: `mail_full_copy` records the send first; then attach the file.
3. Send.

## Checks

- The reason is on the admin's list, confirmed by the lawyer.
- Every recipient is outside the company.
- The Full Copy Record shows the send (Desk, admin).

## Record

Written by the system and never changed or deleted (Full Copy Record): sender, recipients, the ERP record, each
file with its size and SHA-256, reason, note, time.

## When it goes wrong

- The mail stays in the queue as "The files of this full copy are not the recorded ones.": nothing left. Write the mail again.
- No reason fits: send a link and ask the admin; the admin asks the lawyer whether a reason should be added.
- The call is refused with `legal_copy_not_set_up`: the admin has not listed the reasons or our domains yet.
- A full copy went to the wrong person: tell the admin at once; a copy cannot be withdrawn, unlike a link. The
  admin records it as an incident.

## Private companion

Names, numbers, addresses and lists of people are in the private companion.

AI-assisted by Claude Code.
