# Mails with files are waiting

**Status:** draft, applies when built (P17) · **Owner of this SOP:** admin · **Last reviewed:** 29 December 2026

How it works is in the guide [Files in mails](../guides/files-in-mail.md).

## Purpose

The mail server asks a filter about every mail. When the filter or the ERP does not answer, mails wait at the sender's
server. They are not lost, but nobody here sees them. Left alone for days, they go back to their senders.

## Who

- **Admin:** gets the alert, tells the operator, tells colleagues when it takes longer.
- **Operator:** repairs, or lets mails pass whole.

## When

The alert inbox shows "Mails with files are waiting" or "New mails are waiting". "The mail filter for files does not answer"
alone means that every switch is off and no mail waits; repair it before a switch goes on.

"Some mails were not checked" is another matter: no mail waits. Some could not be read, were too slow to read, or came while the filter was too busy or had a
fault, and went on as they were. Or one of our limits was reached: a mail too large, a zip with too much in it. The operator
looks at `left_unread`, `left_slow`, `left_busy`, `left_error`, `left_large` and `left_partly` in `mail_files.py status` and at the log of the container `mail-filter`. A few in a week need
nothing. Many in a day: the server is too busy, or somebody is trying; tell the owner. `left_error` is a fault of the filter: report it with the line in the log. The alert closes by itself after a day without another one.

## How long there is

The internet's mail standard says a sender's server should keep trying for at least 4 to 5 days (RFC 5321, section
4.5.4.1). Some give up earlier, and most tell the sender of the delay sooner. Repair the same day.

## Steps

1. The operator runs `mail_files.py status` on the mail host and reads the log of the container `mail-filter`.
2. Check that the ERP and its virus scanner answer. The filter needs both.
3. Restart what is down. Waiting mails come by themselves; each sender's server chooses when it tries again.
4. If it cannot be repaired within a few hours, run `mail_files.py pass-whole`. Mails then arrive with their files in
   them, as before. A mail of ours that has files as links is refused meanwhile; the sender sends it again later.
5. When it is repaired, run `mail_files.py back`.

## Checks

- `mail_files.py status` shows no problem and the alert is resolved.
- A mail with a file, sent from an outside account, arrives with its link, and the link opens.

## Record

The alert note: when it began and ended, the cause, and whether mails passed whole and from when to when.

## When it goes wrong

- Mails still wait after `pass-whole`: the virus scanner is asked before the filter; follow
  [infected file](infected-file-report.md) for a scanner that is down.
- `back` says that the ERP has not taken a report: the ERP has no key or another one, or it does not answer. Mails pass whole
  until that is repaired.
- The filter must go altogether: switch `mail_put_links` off in the ERP, wait a minute, then run `mail_files.py rollback`. Links in
  delivered mails keep working.

## Private companion

Host and container names are in the operations records.
