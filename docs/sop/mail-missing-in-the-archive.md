# A mail is missing in the archive

**Status:** draft, applies when built (P17) · **Owner of this SOP:** admin · **Last reviewed:** 29 December 2026

How it works is in the guide [Files in mails](../guides/files-in-mail.md).

## Purpose

The archive keeps every mail with its files. A colleague's copy of a mail has a link in the place of each file. When the
archive lacks such a mail, the file kept in the ERP may be the only copy. It is not deleted meanwhile, also after its time.

## Who

- **Admin:** gets the alert and tells the operator.
- **Operator:** finds the cause on the mail host.

## When

The alert inbox shows "A mail is missing in the archive." with a date and the name of a record, or "The daily check of the mail archive did not
run. Look at the timer mail-archive-check on the mail server."

## Steps

1. **The check did not run:** the operator looks at the timer and the last run of `mail-archive-check` on the mail host, repairs it and
   runs the service once. Its output is three counts. A mail counted as `unread` was too large or too slow to read, or only a
   signed or damaged mail with its Message-ID was found. It is asked about again the next day, and once a week after three such days. The
   notice "Some mails in the archive can't be read." then names it. It isn't urgent; its files stay in the ERP. Look at it like a missing
   mail (steps 2 to 4) when there is time, and close it when nobody needs the files beyond their normal time.
2. **A mail is missing:** the operator looks in the mail server's log at that date for the copy to the archive: was it refused, or did it
   wait and fail?
3. Is the archive's account there, and has it room? Repair what stopped the copy, so that no further mail is missing.
4. Another mail with the same Message-ID and subject may be in the archive: the archive keeps only the first of two. Then nothing is broken.
   In the ERP, the record File Request with the name in the alert shows which one is missing: mailboxes, sender, time and Message-ID.
5. Do not delete the mail in the colleague's mailbox, and do not switch the mailbox off, until it is settled. Nobody opens the mail to
   repair this; looking into a mailbox follows [reading the mail archive](mail-archive-access.md).

## Checks

- The next run says `missing: 0`, or only the mails already known.
- The alert is resolved by itself when the mail is there.

## Record

The alert note: date, name of the record, the cause, and what was repaired. No subject and no file name.

## When it goes wrong

- Many mails are missing at once: tell the owner the same day. Consider switching `mail_take_files` off until the archive takes mails
  again; new mails then keep their files.
- **The mail will never be in the archive:** nothing puts it back, because the mail as it came exists nowhere any more. The ERP keeps its
  files. If the original matters, ask the sender to send the mail again. Then close it, with the record's name and the reason:
  `bench --site <site> execute erpnext_drive_integrations.file_links.mail_archive.close --kwargs "{'name': '<File Request>', 'reason': '<why>'}"`.
  The alert ends, the reason stands in the trail, and the files are kept for their normal time and no longer. Close it only when nobody
  needs the files beyond that.

## Private companion

Host and account names are in the operations records.
