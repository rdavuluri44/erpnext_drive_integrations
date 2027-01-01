# SOP: Sending a file by link, and what to do when a recipient cannot open it (P182)

**Status:** partly (server built, not yet on the test site; the screens in the Desk and the phone app are not
built, so today the steps use the calls) · **Owner of this SOP:** admin · **Last reviewed:** 5 December 2026

## Purpose

A file leaves the company as a link on our own page, not as a copy: the link ends, counts its downloads, asks for
a one-time code for a sensitive file, and keeps a record of every opening. The system does that part. A person
still chooses the right file and the right recipient, sends the address, and acts when a link went to the wrong
person or does not open.

## Who

- **Sender:** a person who holds one of the maker roles (File Link Settings, `maker_roles`) and may read the file.
- **Admin:** the settings, switching the feature on, any link's record, withdrawing any link.
- **Owner:** the one-time code's minutes and tries.

## When

Every time a file from Drive is sent to someone; when a recipient says a link does not work; when a link went to
the wrong person; when the lawyer changes the notice or the keeping time.

## Steps

**Sending**
1. Check the file is the right one and the final version: the link proves this exact version, and a later change
   in Drive makes the link refuse (unless you chose "always the latest").
2. Make the link for one recipient. Write who it is for. For a sensitive file (ID proofs, salary, bank
   documents) give the recipient's own mail address: the one-time code goes there and nowhere else.
3. Send the address yourself, with the line "This link is valid for N days, until <date>." under it. Never send
   one link to several people: make one each.
4. Do not send the one-time code yourself and do not ask the recipient to tell it to you. Nobody in the company
   needs it.

**Files in a mail (webmail and phone app; from the day it is switched on)**
1. Attach the file as always. Each recipient gets a link of their own by itself; you see the file's name and size, not the link.
2. "A mail did not reach everybody. Open Mail to finish it.": open Mail and leave it open. Mail finishes it by itself, at the latest after half
   an hour, also from a group's mailbox. Do not write a second one, and do not delete the draft. Until then it says "Read only.". Only the
   person who sent it can finish it; a colleague in the same mailbox cannot.
3. Mail then says who did not get it. Write to that person anew.
4. A mail with a file went to the wrong person: withdraw that link as below. The others keep theirs.

**A link went to the wrong person**
1. Withdraw it at once (revoke). It hands nothing over from that moment.
2. Read its download record: was it opened or downloaded, when, from which network address.
3. If it was downloaded, tell the admin the same day; for a sensitive file the admin tells the owner.

**A recipient says the link does not work**
1. Ask what the page says, then:
   - "has ended", "used as often as it allows", "locked": make a new link. A locked link is not unlocked.
   - "the file was changed": check which version you meant to send, then make a new link.
   - "locked" on one computer while it opens on another: somebody typed wrong codes too often. The first computer still opens it; for the
     others make a new link.
   - it asks for a code though the file is an ordinary one: the file was already downloaded in another browser, by them or
     by somebody they sent the link to. The code goes to their own mail address; a colleague of theirs can have it sent
     to an address at the same company. If neither knows of the first download, read the record and withdraw the link.
   - "does not work": the address was not copied whole. Send it again from your links while it is open.
   - "the code is not right" or no code arrived: check the mail address on the link. A wrong address cannot be
     corrected on a link: withdraw it and make a new one.
2. Never send the file as an attachment instead, except under [legal copy by email](legal-copy-by-email.md).

**Admin: setting up and changing**
1. Switch on and set up as in the guide's "Setting it up from scratch".
2. Change the notice only with the lawyer's wording.
3. Give a maker role only to people who send files as part of their work; review the list every quarter.

## Checks

- One link per recipient; the recipient's own address on a sensitive file's link.
- After a wrong send: the link is revoked and its record was read.
- The record is never corrected by hand: it cannot be.

## Record

The link and its download record are written by the system and kept (who made it, for whom, the file, its
fingerprint, the end date, every opening and download). A wrong send to an outsider is also written in the
admin's incident notes, with the link's name.

## When it goes wrong

- The page says the file cannot be fetched: Drive or the store's Drive account is down. Tell the admin; see
  [photo store account](photo-store-drive-account.md).
- No code mails arrive for anyone: the site's mail is down. Tell the admin.
- A link is opened from places the recipient does not know: withdraw it and tell the admin.

## Somebody sends us a link to a file-sharing service (P397; applies when it is switched on)

**Everyone**
1. Look beside the mail. "We asked the sender to upload the file to us." means: wait, nothing to do.
2. If you click the link and the question "You have not written to this sender before. Ask them to upload the file to
   us?" comes: check the sender's address and that you expect a file. Then **Ask**, else **Cancel**. One of you is
   enough for everybody who got the mail.
3. When the mail "The file you were sent is ready" comes, open the address in it. Put the file where it belongs in Drive
   yourself; nothing goes there by itself.
4. Do not open the outside link on a private phone or computer to get the file faster, and do not ask the sender to
   mail it to a private address.
5. A received file opens for who has a mailbox its first mail arrived in. A colleague who needs it too: send them our mail with the
   link on, by mail. A link pasted in Chat opens nothing for them. Every opening is recorded.

**The sender says it does not work**
- "This link has ended": the days are over, or the code was wrong too often. Ask the sender to send a new mail.
- No code arrives: the code goes only to the address that sent the first mail. The sender looks in their spam folder.
- "We do not accept this kind of file": a program, an office file with macros, an archive with a password, or a zip that
  unpacks to very much. Ask for a PDF, an ordinary office file or a smaller zip. A virus gives the sender the same words; you get a mail that says so.
- "Programs can't be sent to us by email.": the mail had a program or script in it, perhaps inside a zip, and nobody here got it. Ask for the
  mail again without it.
- "This file is too big": the limit is a setting; the admin decides whether to raise it.

- They pressed "I will not send it" by mistake: the request has ended. Ask them to send a new mail with the link.
- They get reminders: at most two, a day apart, until the file came or they press "I will not send it".

**"We could not accept ...", "... had a virus", "The upload link was locked ..."** Write to the sender and ask for a new mail
with another file or link.

**"The sender will not send the file."** Nothing more comes by itself. Write to the sender if you need the file.

**"We are still checking it for viruses."** Wait. You get the mail with the file when the check is done; nobody can open
it before.

**A file had a virus:** nothing was kept. Tell the sender by phone or in a new mail, not by forwarding theirs.

**Admin**
1. Every working day, look at the ERP's error log for titles that begin with "File requests:". "An uploaded file is
   missing" means the file is gone: tell the person named in the request to ask the sender again.
2. When the list of file-sharing services changed in a release, run `file_mail.py apply` on the mail host (it restarts
   the mail server) and `file_mail.py status`.
3. A reported sender who was asked although they sent nothing: open the File Request, read its reason and trail, and
   tell the owner the same day; the switch `cloud_features.file_requests` stops all requests and the page at once.
4. **Switching off for longer than a day:** the switch does not stop the mail server from copying such mails to the ERP's
   mailbox; the ERP then empties it unread every minute. Also run `file_mail.py rollback` on the mail host, then
   `file_mail.py status` says that the script is inactive. Take `cloud_file_requests` out of the site config only after
   that: without it nobody empties the mailbox, and it fills up to its 2 GB.
5. The alert "File requests: the mailbox could not be emptied" (key `file-requests-mailbox`) comes after 30 minutes and
   ends by itself. Look whether the mail server runs and whether the credential file is this site's own. Mails wait
   meanwhile, in the mailbox or at the mail server.
6. The alert "Files from senders are waiting for the virus check. The virus scanner cannot be reached." (key `file-requests-scanner`):
   the scanner's own alert is not open, so look first whether the ERP reaches the scanner over the scanner network
   ([virus scanning](../guides/virus-scanning.md)). Nothing is lost: the files are locked and are checked when it answers.
   The alert ends by itself. "The virus scanner answers but did not check a waiting file" in the error log is another
   fault: look at the scanner's memory and log; if only one file stays, tell the developers its File Request.
7. The alert "There is no more room for files waiting for the virus check. New ones are not accepted." (key `file-requests-waiting-full`):
   bring the scanner back. Until then senders cannot upload and are asked to try again. Raise `file_request_waiting_max_mb`
   only after checking the free disk space.
8. "A mail could not be read or handled; it is dropped" in the error log: nothing to do. The person has the mail.

The system records who was asked, when, by whom, what arrived and who opened it. Nobody corrects these records.
Set-up and rules: [file requests](../guides/file-requests.md).

## Private companion

Names, mail addresses, host names and the list of people who hold a maker role are in the private companion.

AI-assisted by Claude Code.

## Trying the one-time code on the test site

The test site sends no mail, except this code to addresses the admin listed for the test
(`cloud_test_mail_to`; see the guide [the test site](../guides/operations-test-site.md)). The person who tests
gives their own address to the admin, makes the link for that address, and tells the admin when the test is done so
the address is taken off the list. A code asked for any other address answers "the mail could not be sent".

