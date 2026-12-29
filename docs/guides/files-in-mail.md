# Files in mails: the mail server's filter (P17)

**State:** built on 29 December 2026, not on the test site yet; every switch is off. What was tried on a throwaway mail server,
and what was not, is under "Tried".

How a colleague sends a file as a link is in [Files and links](files-and-links.md). This guide is about the part in the
mail server, which every mail passes, whichever app wrote it.

## 1. Workflow

**A mail with files arrives.**

1. The virus scanner looks at the mail as before.
2. The filter hands each attached file to the ERP. The ERP scans it again by itself and keeps it.
3. The mail server sends its unchanged copy to the archive.
4. In the mail that is delivered, each file is replaced by a line with its name, its size and a link.
5. A colleague opens the link after signing in. Each opening is recorded.

**A mail with links to files leaves.** The app asks the ERP for the links and marks the place in the mail. The filter
asks the ERP for the finished lines and puts them in, so every recipient list has its own link. It also takes out our own
headers, among them `X-Cloud-Draft-Files`, the sender's list of the files for the drafts and the sent mail.

**A mail with an attached file leaves.** With the switch on, the mail server refuses it when somebody outside gets it.

**Mails that stay whole on arrival:** signed and encrypted mails, delivery reports, invitations, Outlook's
`winmail.dat`, a mail with another mail attached, a mail with more than 60 parts, and a mail that is not well formed.
Programs, files with macros and locked archives are not taken either; they stay in the mail as before. A picture that
stands in the text stays there.

**One mail never holds up the others.** Each mail is read by a small program of its own, with a limit of memory and time.
Everything about one mail ends within 100 seconds, and a place is waited for at most 20 of them. Sent mails, arriving mails
with files and the other arriving mails have places of their own.

- An arriving mail that is too much, cannot be read, or meets a mistake of ours arrives whole and is counted.
- An arriving mail whose files do not fit into the 100 seconds waits at the sender's server; at the third try it arrives whole.
- A sent mail with files as links never leaves without them, and a sent mail that a switched-on rule must look at never leaves
  unseen: it gets `later` when we are busy, and is refused when it cannot be read or was too slow three times. Every other
  sent mail leaves.

`mail_files.py status` shows the counts since the filter's last start: `left_unread`, `left_slow`, `left_busy`, `left_error`, `left_late`,
`left_limit` and so on are mails that passed without their files being taken.

**With every switch off** the mail server asks the filter nothing. If the hand-over was begun already, the filter tells the mail
server to show it no mail; only a short greeting is exchanged.

## 2. Logic

| Rule | Who and when |
|---|---|
| The files of arriving mails are taken out and the mail has links; the archive keeps the untouched original | owner, 4 December 2026 |
| Files are sent as links from every app; a full copy only where the law asks for it | owner, 4 December 2026 |
| Anyone in the company with the link may open it after signing in | owner, 26 December 2026 |
| A file is kept as long as the last mail that has its link, also after it was sent on. The time is `keep_days` of the site config `cloud_file_requests`, the same as for mails | with the build, 29 December 2026 |
| When the filter or the ERP does not answer, a mail that needs them waits at the sender's server. Nothing is lost and nothing passes half done | with the build |
| Files between colleagues are left alone by the refusing switch | with the build |
| Before the ERP has ever told its switches, arriving mails pass whole. After that the last known switches count, also after a restart | after the review, 29 December 2026 |
| When attached files are refused, every part that is not a text counts, with a name or without. A calendar label or a signature label hides no file | after the review, 29 December 2026 |

**Who may open a file** is asked at every opening. A blocked person, a guest and a customer never can. In force is:
anyone signed in who has the link. Two settings make it stricter:

- `mail_strict_mailboxes`: a list of mailboxes, empty at first. A file that came to one of them opens only for those who
  have the mailbox now, or who were sent it on by somebody who could open it. Whoever forwards a file decides to share
  it. Somebody who has left the mailbox can no longer open the file, and cannot let themselves in by mailing the link.
- `mail_files_open_for` = 1: the same for every mail.

When nobody can say which mailboxes a person has, only their own address counts.

**Of a sent mail the archive holds the first hand-over only.** When an app hands a mail over once for each recipient, the
archive keeps one copy: the first one, as it left, with the first recipient's link in it. The other recipients' copies are
not in the archive. The ERP's record of the links names every recipient and every link. Our own headers are in no copy.

**Did a mail leave?** When the connection breaks during sending, the app asks the ERP. The ERP looks in two places: the
mail server's report of queued mails and the slip its script writes. It says "not sent" only when both are silent
although both had their time. A report cannot say which of two mails to the same person left; the slip can. So where slips
are read (`file_requests` is on, [file requests](file-requests.md)), the ERP waits for them before it says "sent" or "not
sent", up to three minutes. Switch the slips on before `mail_put_links`.

## 3. Settings

File Link Settings in the ERP; administrators change them.

| Setting | Default | Range | What it does |
|---|---|---|---|
| `mail_take_files` | 0 | 0, 1 | files of arriving mails are kept here and the mail has links |
| `mail_put_links` | 0 | 0, 1 | the mail server puts the links into mails that leave |
| `mail_refuse_files` | 0 | 0, 1 | a mail to outsiders with an attached file is refused |
| `mail_check_inside_links` | 0 | 0, 1 | a link that opens only for our people is refused in a mail to outsiders, unless the app has checked it |
| `mail_refuse_programs` | 0 | 0, 1 | an arriving mail with a program or another kind of file we never take is refused; it works only together with `mail_take_files` |
| `mail_files_gb_hour` | 20 | 1 to 500 | the most the mail server may hand over in one hour; above it mails keep their files until the next hour, so a stolen key cannot fill the disk |
| `mail_picture_max_kb` | 300 | 20 to 2000 | largest picture in the text of a mail that may stay |
| `mail_files_open_for` | 0 | 0, 1 | 0: anyone signed in who has the link; 1: only who got it |
| `mail_strict_mailboxes` | empty | up to 100 addresses | mailboxes whose files open only for who got them |

The two refusing switches do nothing while `company_mail_domains` is empty: nobody could tell who is outside. Switch
`mail_refuse_files` on only when every sender uses links: the webmail, the phone app, and the ERP's notifications,
scheduled reports and payslips.

Site config `cloud_mail_files`: `signature_key_file` (the key the mail server signs with) and `networks` (the addresses
its calls come from). Without it nothing here works and every call is refused.

## 4. Answers of the mail server

`later` comes as 451: the sender's server tries again. The others come as 554 and the mail is not taken.

| Code | Meaning |
|---|---|
| `later` | the filter, the ERP or the virus scanner of the ERP does not answer now |
| `infected` | a file has a virus |
| `program` | a program is attached and `mail_refuse_programs` is on |
| `attached-files` | a file is attached and somebody outside gets the mail |
| `inside-link` | a link that opens only for our people goes to somebody outside, and the app has not checked it |
| `not-available` | the mail asks for links or a full copy, and `mail_put_links` is off |
| `reference-unknown` | the mail's reference to its links is not readable |
| `block-missing` | the place for the links is not in the mail |
| `cannot-change` | a signed, encrypted or badly formed mail asks for links, or a mail that must be looked at could not be read |
| `links-missing` | a mail that asks for links reached the end without them (the filter was passed over) |
| `refused` | the ERP refused without a reason the filter knows |

Other codes come from the ERP's answer for the links, with `-` for `_` ([Files and links](files-and-links.md)).

## 5. Code

- `integrations/mail/filter/`: the filter. `mail_filter.py` talks with the mail server and the ERP; `reader.py` reads one mail
  in a process of its own; `mime_parts.py` knows a mail's parts. It can only change the mail it is asked about. Its log has no
  address, file name, link or subject. Its folder `/state` holds the last known switches.
- `integrations/mail/mail_files.py`: sets it up (`apply`, `status`, `pass-whole`, `back`, `rollback`).
- `integrations/mail/retention.py`: the archive's script; it puts the lines in the place of the files, after the copy.
- `erpnext_drive_integrations/file_links/`: `mail_arrivals.py` (keeping and opening), `mail_queued.py` (did it leave),
  `mail_calls.py` (the signed calls).
- Records: a mail whose files were taken is a File Request in the state `Arrived`; its files are Kept Mail File.
- Tests: `tests/test_mail_files_filter.py`, `tests/test_mail_files_setup.py`, `tests/test_mail_files_erp.py`.

## 6. Setting it up

1. Deploy the mail stack with the service `mail-filter`; without its configuration it waits and nothing changes.
2. Fill `mail_files` in the mail host's private profile and make the key: run `mail_files.py apply`. It prepares everything; the
   mail server restarts and does not ask the filter yet.
3. Give the ERP a copy of the key file and set `cloud_mail_files`. File Link Settings must hold our mail domains.
4. Run `mail_files.py back`. It begins the hand-over only when the ERP has just taken a report of the filter, and says so if not.
   `mail_files.py status` must then show no problem.
5. Switch on `mail_put_links`, then `mail_take_files`; try each with mails from outside.
6. `mail_check_inside_links` and `mail_refuse_files` last, when every sender uses links.

When the last switch goes off again, run `mail_files.py pass-whole`. `rollback` takes everything out; it refuses while
`mail_put_links` is on, because a mail with files as links would then leave without them.

When mails wait, follow [Mails with files are waiting](../sop/mail-files-waiting.md).

## 7. Known limits

- A file inside an encrypted mail cannot be seen, so it is neither taken out nor refused.
- When the ERP's answer is lost, the sender's server sends the mail again and the file is kept a second time under a
  new link. The first copy goes at the end of its time.
- Somebody who was only taken out of a shared mailbox can still open its files with a link they have, unless the mailbox
  is on the strict list.
- While every switch is off the filter sees no mail. A kept file whose link is sent on in that time is not kept longer for it.
- Another mail to the same person in the same minutes can count as the mail that is asked about, when the site has no
  slips. The answer is then "sent" although this one was not.
- A text file in an unusual character set can stay in the mail, although the ERP keeps a copy: the mail server counts its
  size differently, and a part is replaced only when number and size fit.

## 8. Tried

On a throwaway mail server of the pinned version, with made-up mails and this filter, this set-up tool and the ERP's
code on a small stand-in database (29 December 2026):

- Files of arriving mails become links, up to 60 parts and with a file of 12 MB (4 to 5 seconds); a mail with 61 parts stays
  whole. The opened files are the sent ones. The archive's copy is the original byte for byte.
- Real PGP and S/MIME mails, signed and encrypted, arrive unchanged; both signatures are still good.
- Links are put into a mail that leaves, our server's own signature (DKIM) on it is good. Of three hand-overs of one
  mail the archive has one copy, with the first recipient's link.
- An attached file and an inside link are refused for an outsider and pass to a colleague; the ERP then says "not sent"
  and "sent" rightly.
- With the filter stopped the sender gets 451 after 14 to 23 seconds; `pass-whole` lets the mail through whole, `back` ends it.
- Under load: twelve senders of hostile mails for 60 seconds, the filter with one processor and 1 GB, all switches on, the
  mail server's own limits per sender switched off. The slowest ordinary mail waited 2.2 seconds arriving and 2.1 seconds
  leaving; the slowest arriving mail with a file 20.5 seconds, because it passes whole when no place is free for 20 seconds.
  Without the filter the slowest was about 2.3 seconds. No mail was stuck; the filter used at most 347 MB.
- With every switch off the mail server showed the filter no mail, and an ordinary mail took 0.01 seconds.

Not tried yet: an infected file with the real virus scanner (a stand-in answered in its place), the order of the two
filters with the real one, the real ERP with its database and its Error Log, the limit per hour under
load, and the webmail and phone app as senders.
