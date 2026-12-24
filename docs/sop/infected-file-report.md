# A reported or found infected file

**Status:** draft, applies when built (P273) · **Owner of this SOP:** admin · **Last reviewed:** 16 December 2026

How the system treats each app is in the guide [Virus scanning](../guides/virus-scanning.md).

## Purpose

The scanner refuses or removes infected files by itself. A person is needed when someone asks why their file was
refused, when the scanner was down or out of date for a while (files may have come in unscanned or been held), and
when someone reports a file they think is harmful that the scanner let through. Skipped, a harmful file can stay in
Drive, a mailbox or a chat room, or a person keeps resending a file that will never pass.

## Who

- **Employee:** reports a suspicious file or a refused upload, and does not open or forward a suspicious file.
- **Admin:** answers, checks and removes; tells the owner.
- **Operator:** checks the scanner and its logs; never copies an infected file anywhere.

## When

- A person reports a refused upload, a bounced mail or a suspicious file.
- The `virus-scanner` alert was open (scanner down or signatures old), once it resolves.

## Steps

1. **Refused upload or bounced mail:** ask which app, when and the file's name. In the app's log (the operator)
   find the refusal: Drive "File scanned … infected", chat "Upload refused: virus found (<name>)", documents the
   failed task's text, the scanner's log for mail. If it was found infected, tell the person the file is refused for
   their protection, ask them to have the sender check their computer, and do not ask for the file another way.
   If it was refused as "not scanned" (scanner down or file above the size limit), ask them to try again once the
   scanner is back, or to share a large file through Drive.
2. **A suspicious file that passed:** do not open it. Note where it is (space and path, mailbox and message, room).
   The operator scans it again with the current signatures (`clamdscan` inside the scanner, from the stored copy);
   if it is found, remove it in its app (Drive: delete and empty from the space's trash; mail: delete for the
   mailbox, then the retention steps; chat: remove the message, the admin's quarantine of the media). If it is not
   found but still looks harmful, remove it anyway and send a sample to the scanner's maker only on the owner's word.
3. **After the alert resolves:** check what came in while the scanner was down. Drive held its uploads and checks
   them on its own once the scanner answers, but uploads whose retries ran out (or that waited across a Drive
   restart) stay "processing": the operator lists them with `ocis storage-users uploads sessions --processing` and
   restarts them with `ocis storage-users uploads sessions --processing --restart` (inside the oCIS container); mail was deferred (or, with `accept`, taken unscanned: rescan the mailboxes' new attachments of
   that window); chat and documents refused (nothing to do). Signatures were old: rescan what came in during that
   window in Drive and mail.
4. Tell the owner of any infected file that reached a person.

## Checks

- The file is gone from every place it was found, including trash and shared copies.
- The person who reported it has an answer.

## Record

The admin's alert note (what, where, when, what was removed) in the alert inbox; an infected file that reached a
person is also a private incident record. Never a copy of the file.

## When it goes wrong

- Someone opened a harmful file: disconnect that computer from the network, tell the owner at once, follow the
  [secret exposure](secret-exposure-and-rotation.md) steps for anything signed in on it.
- The scanner refuses a file everyone trusts (a false alarm): do not switch scanning off. Note the signature name;
  the operator checks it against ClamAV's false-positive reports and the owner decides.

## Private companion

None needed: no client details in these steps. Incidents go in the private records.
