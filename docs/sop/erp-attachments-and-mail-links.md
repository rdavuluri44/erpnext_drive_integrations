# SOP: ERP attachments in Drive and links in ERP mail: switching on, and what to do when a file does not open (P17, P20)

**Status:** partly (server built, not yet on the test site; no new screens: the Desk's own attachment and mail
dialogs are used) · **Owner of this SOP:** admin · **Last reviewed:** 5 December 2026

## Purpose

Files attached to ERP records are kept in Drive, and every mail of the ERP carries links instead of files
(owner, 4 and 29 December 2026). The system does that. A person still decides which record types it applies to,
switches it on in the right order, and acts when a file does not open.

## Who

- **Admin:** the two switches on the server, the list of record types, the other settings.
- **Everyone who works in the ERP:** attaches and mails as before.

## When

When the feature is first switched on; when a record type is added to the list; when a person reports that an
attachment does not open or a mail was refused.

## Steps

**Switching on (admin; first on the test site)**
1. The link page is set up and switched on (`cloud_features.file_links`; SOP
   [file links](file-links.md)).
2. First bring the new version out and let `bench migrate` finish, with the switch still off. Then, as a second step, switch on
   `cloud_features.erp_mail_links` (private profile), render and redeploy the ERP stack. Do this
   **before** step 3: without it, a mail cannot carry a Drive-kept attachment at all.
3. In File Link Settings, list the record types in `erp_record_types`, one a line, starting with one or two (for
   example Purchase Order). From then on, new attachments of those types go to Drive. Earlier attachments stay
   where they are.
4. Try it: attach a file to a record of a listed type; open it from the record; mail the record with the
   attachment and "attach document print" to an outside test address; open both links; delete the attachment.
5. Send one payslip to a test employee with an account and one to a test employee without: the first opens it signed in, the second
   with a code. Nobody else opens either.

**Before the first payslips go (HR, and again for every new employee)**
1. Every employee has a mail address of their own in the employee record ("Preferred Email"), and only one address in each field. Not a family's or a colleague's address, and not a shared
   mailbox: whoever reads the address gets the code that opens the payslip. The system finds an address that another employee, an account or a
   shared mailbox of ours has; one shared at home it cannot find, so ask the employee.
2. A changed address is confirmed with the employee in person or by phone, not by a mail from the new address.

**Do not switch `cloud_features.file_links` off afterwards without need:** files already kept in Drive cannot be
opened from their records while it is off. They are not lost; switching it on again brings them back.

## Checks

- After step 4: the file is in the Drive space "ERP records" under `<record type>/<record>/` (the admin of Drive
  can see the space's size; nobody opens it there), and no new file appeared under the ERP's private files.
- The received mail carries a link for each file and no attachment.
- A salary, bank or ID document asks the recipient for the one-time code.

## Record

The system keeps: the pointer of every file (Drive Attachment: who, when, size, SHA-256), every link and its
download record (File Link, File Link Event). The admin notes in the release record which record types were
listed, and when.

## When it goes wrong

- **"The file in Drive is no longer the one that was attached" (`file_changed`):** someone changed the file in
  Drive directly. Do not hand it over. The admin compares the file's versions in Drive with the SHA-256 on the
  pointer and restores the right version, or the person attaches the file again.
- **"The file cannot be fetched now":** Drive is not reachable; try again, then check Drive and the store's
  account ([Drive and work photos](../guides/drive-and-work-photos.md)).
- **The alert "Mails with files are waiting", or "Payslip mails are waiting.":** open the mail queue and ERP Mail
  ("Why"). Most often Drive or the PDF maker does not answer. Mend that; the mails leave by themselves within the hour. After
  `erp_mail_give_up_days` a mail is given up and its sender told, for a payslip the HR Heads too. Do not send the file another way.
- **"The mail address for this payslip is not the employee's alone."** or **"The employee record has more than one mail address in one field.":** HR corrects the address in the employee record and sends the payslip again.
- **The alert "A mail with a file was not sent":** open the mail queue; the mail's error says why in one sentence (a file is gone, too large, empty,
  a payslip was addressed to somebody else, or the recipient was changed in the queue). Correct it and send a new mail; delete nothing.
- **A mail is refused with "too many requests":** the person reached `erp_mail_links_per_person_day`; the admin
  raises it if the work needs it.
- **A recipient cannot open a link:** SOP [file links](file-links.md).
- **A record type must come off the list:** remove its line. New attachments of that type go to the ERP's disk
  again; the ones already in Drive stay there and keep opening.

## Private companion

Names, numbers, addresses and lists of people are in the private companion.

AI-assisted by Claude Code.
