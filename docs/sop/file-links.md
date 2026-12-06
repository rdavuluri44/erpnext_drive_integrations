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

**A link went to the wrong person**
1. Withdraw it at once (revoke). It hands nothing over from that moment.
2. Read its download record: was it opened or downloaded, when, from which network address.
3. If it was downloaded, tell the admin the same day; for a sensitive file the admin tells the owner.

**A recipient says the link does not work**
1. Ask what the page says, then:
   - "has ended", "used as often as it allows", "locked": make a new link. A locked link is not unlocked.
   - "the file was changed": check which version you meant to send, then make a new link.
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

## Private companion

Names, mail addresses, host names and the list of people who hold a maker role are in the private companion.

AI-assisted by Claude Code.

## Trying the one-time code on the test site

The test site sends no mail, except this code to addresses the admin listed for the test
(`cloud_test_mail_to`; see the guide [the test site](../guides/operations-test-site.md)). The person who tests
gives their own address to the admin, makes the link for that address, and tells the admin when the test is done so
the address is taken off the list. A code asked for any other address answers "the mail could not be sent".

