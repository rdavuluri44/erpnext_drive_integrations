# Files in mails: the mail server's filter (P17)

**State:** built on 29 December 2026, not on the test site yet; every switch is off; the table [File Rule](virus-scanning.md#4-which-files-nobody-can-send-attach-or-keep), which
works once the filter is set up (section 6). What was tried on a throwaway mail server,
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

**A mail with a program or script arrives,** also inside a zip. The mail server does not accept it, and nobody here gets it. The sender's
own server tells them: "Programs can't be sent to us by email." We send no mail about it ourselves, so a forged sender gets none. The
whole mail is refused, also when a PDF or a drawing is in it. It works by itself, whether files are taken out of mails or not: with
`mail_take_files` off each arriving file is only looked at, and every mail that is accepted arrives as it came. The page File Rule can allow them.
**It needs the filter:** steps 1 to 4 of section 6. On a site without it nothing is refused.

**A mail with links to files leaves.** The app asks the ERP for the links and marks the place in the mail. The filter
asks the ERP for the finished lines and puts them in, so every recipient list has its own link. It also takes out our own
headers, among them `X-Cloud-Draft-Files`, the sender's list of the files for the drafts and the sent mail.

**A mail with an attached file leaves.** The mail server refuses it: with `mail_refuse_files` on when somebody outside gets it, with
`mail_refuse_files_inside` on when a colleague gets it. The program that sends it shows the refusal at once. A full copy for a
legal reason still leaves when the ERP has its record. The services in `mail_may_attach` may attach files for colleagues, not
for outsiders.

**Mails that stay whole on arrival:** signed and encrypted mails, delivery reports, invitations, Outlook's
`winmail.dat`, a mail with another mail attached, a mail with more than 60 parts, and a mail that is not well formed.
Their files are still looked at for programs, but not kept. Files with macros are not taken either; they stay in the
mail as before. A picture that stands in the text stays there.

**One mail never holds up the others.** Each mail is read by a small program of its own, with a limit of memory and time.
Everything about one mail ends within 100 seconds, and a place is waited for at most 20 of them. Sent mails, arriving mails
with files and the other arriving mails have places of their own.

- An arriving mail that is too much, cannot be read, or meets a mistake of ours arrives whole and is counted.
- An arriving mail whose files do not fit into the 100 seconds waits at the sender's server; at the third try it arrives whole.
- A sent mail with files as links never leaves without them, and a sent mail that a switched-on rule must look at never leaves
  unseen: it gets `later` when we are busy, and is refused when it cannot be read or was too slow three times. Every other
  sent mail leaves.

`mail_files.py status` shows the counts since the filter's last start: `left_unread`, `left_slow`, `left_busy`, `left_error`, `left_late`,
`left_limit` and so on are mails that passed without their files being taken. `refused_program` counts the mails refused for a program, and
`refused_program_exe` and the like by its kind; `content` means that the first bytes said so. The log has a line `refused program exe`.
The filter tells the ERP these counts every 30 seconds. `left_partly` counts mails in which a zip reached one of our limits (how many names, how much unpacked, how deep), so that
something in it was not looked at. When `left_unread`, `left_slow`, `left_busy`, `left_error`, `left_large` or `left_partly` rises, the administrators get the alert "Some mails were not
checked."; it closes after a day without another one. No sender, name or content stands in it.

**With every switch off** the mail server asks the filter nothing. If the hand-over was begun already, the filter tells the mail
server to show it no mail; only a short greeting is exchanged.

## 2. Logic

| Rule | Who and when |
|---|---|
| The files of arriving mails are taken out and the mail has links; the archive keeps the untouched original | owner, 4 December 2026 |
| Files are sent as links from every app; a full copy only where the law asks for it | owner, 4 December 2026 |
| A received file opens for who has now a mailbox it arrived in, or was sent it on by somebody who could open it; for every mailbox, and no setting loosens it | owner, 29 December 2026 |
| *Replaced on 29 December 2026 by the line above:* anyone in the company with the link may open it after signing in. With it went the settings `mail_files_open_for` and `mail_strict_mailboxes` | owner, 26 December 2026 |
| An address that is given to a new person opens no old file; the files of a removed mailbox are locked, not deleted | owner, 29 December 2026 |
| A file is kept as long as the last mail that has its link, also after it was sent on. The time is `keep_days` of the site config `cloud_file_requests`, the same as for mails | with the build, 29 December 2026 |
| When the filter or the ERP does not answer, a mail that needs them waits at the sender's server. Nothing is lost and nothing passes half done | with the build |
| Every day it is checked that each mail whose files were taken out is in the archive with its files | owner, 29 December 2026 |
| "Sent on" counts the links in the quoted part too: a reply that adds somebody shares the quoted files, if the sender could open them then | builder; an ordinary forward has the link only there |
| When one of ours mails a link without being able to open the file, a reply does not share it through its quote with them, nor with whom their mail had gone to | after the review, 29 December 2026 |
| Files to colleagues go as links too. A mail to colleagues with a file attached is refused by a switch of its own; services on a list may still attach | owner, 29 December 2026; it replaces "files between colleagues are left alone" of the first build |
| A mail with a program or script, also in a zip, is not accepted; the sender gets one sentence. Office files with macros, other archives and encrypted mails stay in the mail | owner, 31 December 2026; it replaces "programs stay in the mail" |
| A mail with a locked file is not accepted, and mails of our own people follow the same table, also to outsiders. A locked PDF passes | owner, 1 January 2027; it replaces "archives with a password stay in the mail" |
| Before the ERP has ever told its switches, arriving mails pass whole. After that the last known switches count, also after a restart | after the review, 29 December 2026 |
| When attached files are refused, every part that is not a text counts, with a name or without. A calendar label or a signature label hides no file | after the review, 29 December 2026 |

**What is a program?** Whatever runs code when it is opened on Windows, macOS, Linux or Android, and the shortcuts that start such a
file. The list is `KINDS` in `programs.py`, a part of the kinds an upload by link refuses.

| Refused | Not refused; stays in the mail |
|---|---|
| programs and installers: `exe`, `msi`, `com`, `scr`, `dll`, `jar`, `msix`, `app`, `pkg`, `deb`, `rpm`, `appimage`, `apk` and the like | disk images: `iso`, `img`, `dmg` |
| scripts, by their ending only: `bat`, `cmd`, `ps1`, `vbs`, `js`, `py`, `sh`, `php` and the like | a text that only begins with `#!`, under another ending |
| starters: `lnk`, `scf`, `desktop`, `hta`, `reg`, `inf`, `msc`, `chm`, `jnlp`; a `url` that leads to a file or another program | a `url` to a web page, `website`, `rdp` |
| Excel add-ins that are programs: `xll`, `wll` | Office files and add-ins with macros |
| any other name when the first bytes are a program's (Windows, Linux, macOS, Android, Java, `lnk`, `msi`, `deb`, `rpm`, `pkg`) | web pages, `svg`, databases, `bin` |
| a zip with one of these, up to three zips deep; a RAR or 7z with such a name in its list; in a zip with a password the names count | a RAR or 7z without a program's name in it; other archives |

- **The filter finds programs by itself,** with the last switch it knows, and on before the ERP has ever answered. So the refusal waits for nobody, and it holds back no other
  mail: with `mail_take_files` off the ERP is not asked about a mail without a program at all.
- **`.com`, `.pl` and `.run` are also the end of web addresses.** Such a name does not count when the first bytes are a PDF's or a picture's. With a space, `www.` or an `@`
  in it (`Site list www.firm.com`, `info@firm.com`) it counts only when the file begins like a program or with `#!`, or stands where nobody can look: in a zip with a password or packed in a way we cannot open (LZMA, bzip2).
- **A zip whose list is damaged or made to be unreadable** is read from the single lines of that list and from what stands before each file. So is one whose list
  names a file otherwise than the zip itself does. Every name found counts; the names inside an Office file that lies unpacked in such a damaged zip count as names of the zip,
  so a LibreOffice document with scripts as macros is refused there.
- **A line of a head that names a file and is longer than 8 KB** makes the mail refused, because no mail program writes one. The same line quoted in a text does not.
- **A virus has an answer of its own.** When the filter finds a program it asks the ERP's scanner. If that finds a virus, the answer is `infected`. If nobody answers within 30
  seconds, the program is refused as a program.
- **From where makes no difference,** as long as the mail comes in without a sign-in: a vendor, a machine, a mail that somebody forwards to us.
  A mail one of us sends after signing in, also to a colleague, is looked at by the same table; the app shows the sentence. One that cannot be read to the end goes, and is counted as `left_partly`.
- **A mail attached to a mail** is looked into, and a program in it refuses the whole mail. The same for signed mails and those with an
  invitation. A delivery report that brings back a mail with a file somebody here sent is let through, because they must learn that it did not arrive. The filter knows
  such a mail by the fingerprint of its Message-ID, for the last 20,000 sent mails and until it restarts; after that the report counts like any mail.
- **Every name of a file counts,** as mail programs could read it: two names in one part, a name in an unknown character set, an encoded one. More than 50 readings
  are refused as `names`. A line of more than 8 KB that names a file, and parts nested hundreds deep, are refused as `unreadable`: no mail program writes them. What does not decode cleanly is looked at as a lenient mail program reads it.
- **`com`, `pl` and `run` are also the end of a web address or a sentence.** With a space or `www.` in the name they do not count ("Site list www.example.com"), unless the first bytes
  are a program's.

**Who may open a received file** is asked at every opening. It opens for a colleague who, at that moment:

- has a mailbox the mail arrived in: their own, a shared one, or one that was opened for them for a time; or
- has a mailbox to which the mail was sent on by somebody who could open the file themselves. Whoever sends a file on decides to
  share it.

Everybody else gets "This link has ended.", also with the right link. Somebody who has left a mailbox can no longer open its
files, and cannot let themselves in by mailing the link. A link pasted in Chat opens nothing for somebody without the mailbox.

- **A mailbox is known by its number and the moment it was made, not by its address.** A new person who gets an old address opens
  nothing old. A mailbox with a new name keeps its files.
- **A removed mailbox** locks its files: nobody opens them through it any more. Whoever has them another way still does. They are
  deleted when their time is over, not before.
- **A mailing list** counts as it was when the mail came: everybody who was on it.
- **An account the mail server names without the moment it was made** cannot be told from an older one with its address. It opens
  nothing: its person, and the members of such a shared mailbox, get "try again" for what nothing else opens for them. Nobody else is
  affected, and the administrators get the alert below.
- **When the mail server or the sign-in service does not say who has which mailbox,** the file stays closed and the page says
  "We can't check your mailbox right now. Try again in a few minutes.". Nobody is let in by their address alone. After five minutes the
  administrators get an alert. The list is asked for again after two minutes at most, a person's login after what
  `custom_hr/mail_reach.py` keeps it for, so a change of mailbox counts within some minutes.
- **The same rule for the other files that travel by mail** (owner, 29 December 2026; replaces "any signed-in colleague with the link" of
  26 December): a file a sender uploaded to us ([file requests](file-requests.md)) opens for who has a mailbox its first mail arrived in; a
  file a colleague sends by mail opens for the sender and for who has a mailbox it was sent to. Links sent before the rule follow it
  too: their mailboxes are those their recipients had at that time. They are looked up once, by a patch that runs with the deploy
  (`patches/old_file_mailboxes.py`), not at each opening; until then such a file says "try again".
- **Changes of a link's mailboxes do not stand in File Link's history.** The job writes only these fields, so that an old link is settled
  too when its contact or project is gone.
- **Sent on** means: the link stands in a mail that somebody who may open the file sends, also in the quoted part. **So a reply that adds
  somebody shares the quoted files with them too,** if the sender could open them at that moment. One case is left out:
  a colleague had mailed the link without being able to open the file. The answer to that mail shares the file neither with them nor with
  those their mail had gone to, only with whom the answer adds. For the others the sender puts the link into their own text, above the
  quote, or forwards the mail. When a customer copied a colleague in, an ordinary answer to all shares the file with that colleague. A reply whose quote the filter cannot tell from the new text counts as quoted as a whole. It is noticed by the mail server's filter; on a site without it nothing is
  shared by sending on.
- **Not asked here:** a file sent in Chat follows the chat's members. A file somebody saved in their own Drive is theirs.

**The link's id stands only in the mail.** The page `/received-file` hands the file over itself. Whoever has to sign in first gets
the id back from a cookie that no script can read and that ends after ten minutes. The web server writes no access log for it.

**Of a sent mail the archive holds the first hand-over only.** When an app hands a mail over once for each recipient, the
archive keeps one copy: the first one, as it left, with the first recipient's link in it. The other recipients' copies are
not in the archive. The ERP's record of the links names every recipient and every link. Our own headers are in no copy.

**The archive is checked every day.** A program on the mail host (`archive_check.py`, timer `mail-archive-check`) asks the ERP which
mails it took files from, and looks for each in the archive, from an hour after it came until it was found once. A mail counts only
when it is there with the same files, compared by size and content. The archive can lack one in two cases: it drops a second mail with
the Message-ID and subject of one it has, and the mail server delivers a mail also when the archive's copy could not be queued.

- The ERP hears only "there", "not there" or "can't be read" for each mail. It gets no login that reads mail.
- When one is not there, the administrators get "A mail is missing in the archive." with the date and the name of the record (File Request) of each, no
  address, no subject and no file name. The alert goes away by itself when the mail is there.
- The mail server's search by Message-ID found nothing in our trial, so the program also looks through the mails of that time: from an hour
  before the mail came to a day after. When all it finds with that Message-ID is a signed or a damaged mail, it says neither "there" nor
  "missing" (`unread`) and looks again the next day. **After three such days** the mail is noted as one that can't be read, with the date
  (File Request, "The mail can't be read in the archive, since"), and is looked for once a week. Its files stay here. The administrators see
  "Some mails in the archive can't be read." with their number; it is a notice, and nobody gets a mail at once.
  Nobody closes such a mail, because nobody can say whether the archive has it. A search or a download that fails doesn't count as a try: when
  nothing could be looked at for more than a day, the alert below says that the check did not run. One mail that fails does not stop the others. A mail that is put back later must keep its original time.
- **While a mail is not known to be in the archive, its files are not deleted here,** also when their time is over: they may be the
  only copy.
- **Which one is missing:** of two mails with one Message-ID the alert means the one whose files were taken and are not in the archive. The
  list File Request in the ERP, filtered by "The mail is missing in the archive", shows its sender, time and Message-ID, and its files.
- **An alert that will never go away by itself** is closed on the server with a reason ([its steps](../sop/mail-missing-in-the-archive.md)).
  From then on the files go at their normal time; when that is already over, at the next clean-up.
- When the check does not run for more than a day, the alert is
  "The daily check of the mail archive did not run. Look at the timer mail-archive-check on the mail server."
- **Nothing puts a missing mail back** (decided 29 December 2026). The mail as it came exists nowhere any more: the colleague's copy has
  links, and the ERP has only the files. A copy put together again would not be the original, and its signature would not fit.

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
| `mail_refuse_files_inside` | 0 | 0, 1 | a mail to colleagues with an attached file is refused |
| `mail_may_attach` | empty | up to 50 logins | mail logins of services, such as a scanner, that may attach files for colleagues |
| `mail_check_inside_links` | 0 | 0, 1 | a link that opens only for our people is refused in a mail to outsiders, unless the app has checked it |
| `mail_files_gb_hour` | 20 | 1 to 500 | the most the mail server may hand over in one hour; above it mails keep their files until the next hour, so a stolen key cannot fill the disk |
| `mail_picture_max_kb` | 300 | 20 to 2000 | largest picture in the text of a mail that may stay |

The refusing switches for sent mails do nothing while `company_mail_domains` is empty: nobody could tell who is outside. Switch
`mail_refuse_files` and `mail_refuse_files_inside` on only when every sender uses links: the webmail, the phone app, and the ERP's notifications,
scheduled reports and payslips.

Site config `cloud_mail_files`: `signature_key_file` (the key the mail server signs with) and `networks` (the addresses
its calls come from). Without it nothing here works and every call is refused.

## 4. Answers of the mail server

`later` comes as 451: the sender's server tries again. The others come as 554 and the mail is not taken.

| Code | Meaning |
|---|---|
| `later` | the filter, the ERP or the virus scanner of the ERP does not answer now |
| `infected` | a file has a virus |
| `Programs can't be sent to us by email.` | a program or script is attached to an arriving mail (`program` in the ERP's answer); no code, because its reader is a stranger |
| `Locked files are not allowed. Unlock it and attach it again.` | the same for a locked file |
| `program-file`, `locked-file`, `macros-file` | one of our own mails has such a file; the sentence for the person follows |
| `attached-files` | a file is attached and somebody outside gets the mail |
| `attached-inside` | a file is attached and only the switch for colleagues refuses it; the sentence "Send the file as a link." follows |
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
  in a process of its own; `mime_parts.py` knows a mail's parts; `programs.py` knows a program and `file_rule.py` a locked file. These two stand
  word for word in `erpnext_drive_integrations/file_links/` too, for the ERP: change one and copy it (`tests/test_programs.py` and `tests/test_file_rule.py` compare them). It can only change the mail it is asked about. Its log has no
  address, file name, link or subject. Its folder `/state` holds the last known switches.
- `integrations/mail/mail_files.py`: sets it up (`apply`, `status`, `pass-whole`, `back`, `rollback`).
- `integrations/mail/archive_check.py`: the daily check of the archive; the ERP's side is `mail_archive.py`.
- `integrations/mail/retention.py`: the archive's script; it puts the lines in the place of the files, after the copy.
- `erpnext_drive_integrations/file_links/`: `mail_arrivals.py` (keeping and opening), `who_opens.py`
  (may this person open this file: one answer for all of them), `mail_boxes.py` (who has which mailbox), `mail_queued.py` (did it leave),
  `mail_calls.py` (the signed calls).
- Records: a mail whose files were taken is a File Request in the state `Arrived`; its files are Kept Mail File.
- Tests: `tests/test_programs.py` (also a megabyte of the worst letters for each pattern, and 1500 made-up mails with odd parts around one program), `tests/test_mail_files_filter.py`, `tests/test_mail_files_setup.py`, `tests/test_mail_files_erp.py`,
  `tests/test_mail_files_boxes.py`, `tests/test_mail_archive_check.py`.

## 6. Setting it up

1. Deploy the mail stack with the service `mail-filter`; without its configuration it waits and nothing changes.
2. Fill `mail_files` in the mail host's private profile and make the key: run `mail_files.py apply`. It prepares everything; the
   mail server restarts and does not ask the filter yet.
3. Give the ERP a copy of the key file and set `cloud_mail_files`. File Link Settings must hold our mail domains.
   Set `cloud_mail_alerts` with `jmap_url` and `account_reader_file` too ([its SOP](../sop/mail-in-the-phone-app.md), part B): the ERP
   asks through it who has which mailbox. That login needs three rights that only read: `sysAccountGet`, `sysMailingListGet` and
   `sysDomainGet`. A login made before 29 December 2026 has only the first: run the mail set-up again and copy `reader_file` to the ERP
   again. While the two new rights are missing, a file that came through a mailing list stays closed with "try again", never open.
   **This login is a must** for `mail_take_files`, `mail_put_links` and [file requests](file-requests.md): without it no such file opens
   for anybody but the sender. When it stops working, the administrators get "Received files do not open for everyone. The mail server
   does not say who has which mailbox." after about five minutes. Accounts without a creation date have a notice of their own, "Received
   files do not open for some people. Their mail accounts have no creation date.", with their number and the command that names them.
   Then check that the mail server names every account with the moment it was made:
   `bench --site <site> execute erpnext_drive_integrations.file_links.mail_boxes.without_a_birth` must answer with an empty list. A new
   mailbox in the place of one it names ends it.
4. Run `mail_files.py back`. From now on arriving mails with a program are refused. It begins the hand-over only when the ERP has just taken a report of the filter, and says so if not.
   `mail_files.py status` must then show no problem.
5. Find out which mailboxes a program reads, for example a mail import. A program cannot sign in and open a link, so it would
   get mails without their files. The refusal of programs takes no file out. Leave `mail_take_files` off while there is one.
6. Install the daily check on the mail host (`deployment/mail-archive-check.*.example`). The ERP must accept calls from the host itself:
   its address belongs in `networks` of `cloud_mail_files` and in the proxy's list `mail-alert-source`. Run it once by hand.
7. Switch on `mail_put_links`, then `mail_take_files`; try each with mails from outside.
8. Files sent before this version: the deploy runs the patch `old_file_mailboxes`, and a job looks the mailboxes up within minutes. By hand:
   `bench --site <site> execute erpnext_drive_integrations.file_links.who_opens.settle_old`.
9. `mail_check_inside_links`, `mail_refuse_files` and `mail_refuse_files_inside` last, when every sender uses links.
10. `inside_mail_on` only when everybody has Chat ([Mail between colleagues](mail-between-colleagues.md)).

When the last switch goes off again, run `mail_files.py pass-whole`. `rollback` takes everything out; it refuses while
`mail_put_links` is on, because a mail with files as links would then leave without them.

When mails wait, follow [Mails with files are waiting](../sop/mail-files-waiting.md).
When a mail is missing in the archive, follow [its steps](../sop/mail-missing-in-the-archive.md).

## 7. Known limits

- A file inside an encrypted mail cannot be seen, so it is neither taken out nor refused.
- Which locked files are not seen stands in [the table's guide](virus-scanning.md#4-which-files-nobody-can-send-attach-or-keep).
- A program is not seen, and arrives in its mail, when it is: under a harmless name in a RAR or 7z; in another archive or a disk
  image; in `winmail.dat` or an S/MIME mail that is one sealed piece; in a mail attached as an ordinary `.eml` file; more than three zips deep, in a
  zip of more than 5000 names, or after the first 20,000 names of all zips of a mail; in a zip in a zip, once the files before it have used up the room for unpacking (64 MB and the size
  of the mail), or when it unpacks to much more than the mail itself; a script called `x.com`, `x.pl` or `x.run` with a space, `www.` or an `@` in its name, when it begins neither with `#!` nor like a Windows or Linux program; a script under a harmless ending. The same holds for every mail
  that passes without a look: over 110 MB, too slow to read or made so that reading it needs more memory than five times its size and 48 MB (such a mail passes at once), no free place to read it for 20 seconds, or while `pass-whole` is on.
- Three more kinds of file are not opened: an Outlook message saved as a file (`.msg`), a OneNote file (`.one`), and a file written into the text itself in the old way (`begin 644 name`).
  Reading the names in a `.msg` would need a reader of its own for that format, in the place that handles strangers' bytes.
- A zip of a website or of source code holds scripts, so its mail is refused.
- When the ERP's answer is lost, the sender's server sends the mail again and the file is kept a second time under a
  new link. The first copy goes at the end of its time.
- A file put into a mailbox without sending a mail is seen by nobody here, neither the filter nor the archive. Everybody who may write
  in that mailbox can do it: its owner, the members of a shared mailbox, and whoever has it opened with the right to write.
- A mail that is written to the archive's own address stays whole, because the archive gets no second copy of it.
- Somebody who was sent a mail by us knows its Message-ID and could write a false delivery report about it. What it brings back is not looked at.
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
- Who opens a received file, with the mail server's real list and the read-only login the set-up makes: a mailing list's member, a
  mailbox's own person, a member of a shared mailbox; not who left it, but who joined later; the same after the mailbox got a new
  name. A new mailbox with the old name, and a new person with a removed one's address, open nothing old. Who was sent the
  link on opens the file, also after the first person's mailbox was removed.
- A file for a colleague is refused with its sentence, and passes for a sender on the list.
- The archive check found six of seven mails and named the seventh, which the archive had dropped: another mail had its Message-ID and
  subject. A mail to the archive and to a colleague at once is in the archive once and whole. The mail server's search by the header
  Message-ID found nothing in any form; the mails were found by their time.

Not tried yet: refusing a program on a real mail server (only with the filter's own tests, 31 December 2026), an infected file with the real virus scanner (a stand-in answered in its place), the order of the two
filters with the real one, the real ERP with its database and its Error Log, the limit per hour under
load, the page `/received-file` in a real Frappe and a browser, and the webmail and phone app as senders.
