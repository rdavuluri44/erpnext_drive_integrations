# The launch load test on the test site

**Status:** draft, applies when built (P144; on #218's line, not yet on main) · **Owner of this SOP:** operator ·
**Last reviewed:** 24 December 2026

## Purpose

At the start of a shift, every supervisor's phone syncs at about the same moment. The load test shows, before the
first release, whether the server answers in time with 30 to 50 supervisors at once. The face sync accepts only
phones that pass Google's hardware check, so the test uses a stand-in for that check, which works only on the test
site and only for made-up accounts (owner, 1 December 2026, decision 12). If the stand-in were left on, or reached
production, a phone without the hardware check could receive face data: so it is switched on only for the run and
off straight after.

## Who

The operator (the owner's agent or the admin), on the test server. Never on production.

## When

On a day the owner names, when nobody else uses the test ERP. Before the first production release of the phone app (P144), and again after a change to the face sync or the
server's size.

**Not on a day new people are signed up on the test site.** Frappe refuses new users with "Throttled" while more than
60 were made in the last 60 minutes. The command is let past that limit, everybody else is not: after more than 60 new
accounts, other new users are refused for about an hour.

**To ask before the run** (both unknown here, open under P144):

- Does the monitoring of the test server alert a person when its load is high? If so, the owner says whether it is muted
  for the time of the run or the alert is accepted (P144).
- Does the project of the made-up QA site have made-up sites only? A face check compares the photo with every active worker
  of the site's project, so a site with real workers in that project would put them in the comparison. Check the list of
  the project's sites before `make_accounts`; if there is another one, stop and ask (P144).

## Steps

1. Check that nobody else is using the test ERP (the shared test site; ask the other sessions first).
2. Make sure the made-up QA accounts and site exist (the private seed tool). Their addresses end in
   `@attendance-qa.example.net` (P220); the stand-in ignores every other account, and `make_accounts` makes
   `fake-load-supervisorNN@attendance-qa.example.net`. Accounts left at the old `attendance-qa.example.invalid` domain: `remove_keys`
   closes the load accounts among them (test copy only); remove the seed's old accounts by hand, if any.
   The site's mail must be muted (`mute_emails` in its config, the default of a test copy), and only made-up people may
   be at the seed's QA site: `make_accounts` refuses otherwise. It also refuses, and names them, while a Notification or an
   Assignment Rule of the site is switched on for a kind of record the load test makes; it never switches one off. The
   owner decides whether one may be off for the run, and it is switched on again after step 6. After a refusal the last
   line on the screen is `NameError: name 'erpnext_drive_integrations' is not defined`; the real reason stands above it,
   before "During handling of the above exception".
3. Switch the stand-in on until a time at most 8 hours ahead, in the test site's config:
   `custom_hr_face_test_stand_in_until: "<date> <time>"` (the site's local time). A later time does nothing; the
   stand-in also ends at the next deploy. It has no effect unless the site is a marked test copy (tier `test`,
   `cloud_test_copy`).
4. Make the load accounts, a made-up worker in each one's team, their sites and their keys:
   `bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.make_accounts --kwargs
   '{"count": 40}'`. The accounts are spread evenly over ten made-up sites ("Mobile Attendance QA load 01" to "10";
   `"sites"` from 1 to 20). The keys file is written in the folder the ERP containers share with the host
   (`/var/lib/cloud-integration` inside, `<runtime>/mounts/erp_configurator_1` on the host); it must not exist yet.
   The call answers counts only. The workers, their teams and the sites are written directly, not through a team
   request, its approval and the notices to HR: made-up data on the test site only, never a way to set up a real team
   or site.
   **If the command is killed half-way** (the server restarts, the process is killed), the database keeps nothing, but an
   empty keys file stays and blocks the next try: run step 6, delete the file, and start step 4 again. A made-up map
   file (`site-map-load-test*.pmtiles`) may stay in the site's private files; delete it if no File record names it.

   **Then wait for the background work.** Every new account starts jobs (its contact, the chat rooms, the approver role),
   which would be measured as well. Ask until the answer is "READY for migration: site ... does not have any background
   jobs" (it only reads, and says "NOT READY" while one waits or runs):
   `bench --site <test site> ready-for-migration`. If it stays "NOT READY", `bench --site <test site> show-pending-jobs`
   names the waiting ones. Write down the time, then start the measurement.
5. Run `python3 tools/load_test_field.py --base https://<test site> --keys <runtime>/mounts/erp_configurator_1/p144-load-keys.json`
   from the test server, and at the same time note the server's CPU, memory, web workers and queue length (monitoring
   dashboard). If it says "stopped", nothing was timed: fix the cause (step 3 or 4) and run it again.
6. First wait for the background work as after step 4, so that no job makes a contact afterwards. Then close the run:
   `bench --site <test site> execute erpnext_drive_integrations.custom_hr.load_test.remove_keys`. It
   takes the load accounts' keys away, disables them, sets their workers to Left, ends the teams, switches the made-up
   sites off (no members, no map), deletes the accounts' alerts addresses, notices and contacts, and takes the face part
   from every stand-in phone (they wipe). The keys
   and accounts are closed and kept closed first, so they stay closed even if a later part fails; run it again then. It must
   answer `still_open: 0` and `told_by_the_accounts: 0`; what to do otherwise, and with the other numbers, is under "When
   it goes wrong". The disabled accounts, the workers, the switched-off sites and the request and face-check records stay
   in the test database as records; a later run uses the same ones again.
7. Remove the site config key and delete the keys file, on the host and on every computer it was copied to.

## The morning (up to 200 phones)

`tools/load_test_field.py` above starts at most 60 supervisors at the same moment and times the face sync.
`tools/load_test_morning.py` plays a whole morning of up to 200 phones instead: the start answer with the site list, the
cards, the Inbox, the alerts address, the check-in's step, the own check-in and a team face check with a photo, the site
map and its file, an approval, and quiet reads of the Inbox. Every save goes twice under one request ID.

**Where it runs.** The script takes processor time itself, so on the test server it changes what it measures.

- **First choice: another computer on the private network.** It needs Python 3.9 or later, the one file
  `tools/load_test_morning.py`, the keys file, and an operator who may already sign in to the test server with SSH. The
  operator opens a port forward there: `ssh -N -L 127.0.0.1:8080:127.0.0.1:<the test ERP's web port> <the test server>`
  (the ERP publishes that port on the test server's own loopback address only; its number is in the private
  configuration). The script then uses `--base http://127.0.0.1:8080`. Nothing is opened or changed on the server, the
  line is encrypted, and neither gateway is in the way. The forward itself costs the test server a little processor
  time (its SSH service), much less than the script.
  **The keys file** opens the made-up accounts until step 6. The operator copies it over the same SSH sign-in, straight
  from the server to that computer (`umask 077`, then `scp <the test server>:<keys file on the host> .`), into a folder
  only they can read; never by chat, mail, a shared folder or the repository. It is deleted there as well (step 7).
  If the server's SSH refuses port forwards, that is left as it is and the second choice is taken.
- **Never through the public address.** It reaches the test server through production's gateway, so production would
  carry the load, and that gateway takes no API key. The script therefore accepts this computer's loopback address only.
- **Second choice: on the test server itself**, with `--base http://127.0.0.1:<the web port> --on-the-server`: the
  script puts itself last in the queue for the processor (`nice` 10) and stays on one processor.

In both cases it prints the processor time it used itself and its share of one processor.

**The runs.**

1. Rehearse on your own computer, without any server: `python3 tools/load_test_morning.py --practise --phones 20
   --ramp 20 --pause 0.5 --quiet 20 --quiet-gap 5`.
2. **The first real run is a small one, 10 accounts:** steps 1 to 4 above with `"count": 10`, then `python3
   tools/load_test_morning.py --base http://127.0.0.1:<port> --i-may-load <test site> --keys <keys file> --phones 10
   --ramp 60`, then steps 6 and 7. Look at the table, at the refusals it lists, and at the answer of `remove_keys`.
   The larger runs wait until this one has been looked at.
3. On the owner's day: the same with `"count": 200`; first `--phones 50`, then `--phones 200` with the default ramp of
   15 minutes, each with the server's load noted.
4. After a run that stopped early: the same command with `--clean-up`, then steps 6 and 7.

**It stops by itself** when, of the last 50 answers, more than 5 percent are errors (`--stop-errors`) or 5 percent took
longer than 10 seconds (`--stop-slow`). Nothing new is sent then; the calls on their way end, and the table is still
printed. Ctrl+C does the same. It never has more than 20 calls open at once (`--parallel`).

**How it ends** (exit code): 0, all well. 2, refused at the start or stopped early; the last line says why. 3, it ran to the
end, but a save was done twice, or some phones could not start. "Phones that could not start" got no good start answer or
no site they lead: the numbers are then those of a smaller morning. Look at the start answer's codes in the table (for
example keys that no longer work), repair that, and run again. A double is a fault of the server:
keep the table and open a work item before the release.

**No real person is told.** What is checked, by the server and by the script, and what is not:

- `make_accounts` refuses while mail is not muted, while a person outside the made-up domain is at the QA site the
  made-up sites are copied from, when a made-up account or worker has a phone number or another address, and while a
  Notification or an Assignment Rule is on for a kind of record the load test makes. Frappe sends such a rule's notices
  after the records are kept, so they could be neither counted nor taken back.
- It counts the notices, alerts and mails its own work wrote for anyone outside that domain, before the records are kept,
  and keeps nothing if there is one. **That count does not see what a background job writes later.** The keys file carries
  the result of these checks.
- The script starts only with that result in the keys file and with accounts of the made-up domain. It first asks one
  account of each site for its start answer, one after the other: it must be that account, without a mailbox, a chat
  name, an employee record or an office role, at a site led by made-up people only. Every phone checks its own start
  answer the same way before it saves anything, and one wrong answer stops the whole run.
- The alerts address each phone registers is made up; Google knows no such phone.
- At the clean-up, `remove_keys` counts twice. `told_by_the_accounts` is the notices for real people the accounts' own
  calls wrote. `notices_to_real_people_since_ours_or_others` is every notice, alert or mail for a real person since the
  accounts were made, whoever caused it. It includes other people's ordinary work, because the server cannot tell that
  from a job the load test started. 0 means none was written for a real person; any other number has to be
  looked at.

**The made-up files.** Nobody has to supply one; both are made by the tools and show no person and no place.

| File | What the server takes | What is used, and how to make one |
|:--|:--|:--|
| Face picture | JPEG, PNG or WebP; at most 4,000,000 characters as base64 (about 3 MB); at least 100 pixels on the shorter side, at most 20 megapixels; exactly one clear face, its box at least 80 pixels | A drawn grey face of nobody, PNG, 540 x 720, about 0.4 MB, made at the start. To look at it: `python3 tools/load_test_morning.py --write-face face.png`. Another made-up one: `--photo <file>`, never a real person's |
| Site map | PMTiles version 3, JPEG tiles, details plain or gzip with the text "Contains modified Copernicus Sentinel data", covering the site's point, at most `max_mb` (25 by default) | 5 MB of random bytes with a valid header, open sea at latitude 0, longitude 0; made by `make_accounts` (`"map_mb": 5`), one for all made-up sites. To look at it: `python3 erpnext_drive_integrations/custom_hr/load_test_map.py out.pmtiles 5` |

**What the report says it did not measure**, every time: the gateway, its encryption, the sign-in service and the phone
network; production (the numbers are the test server's); the own check-in's comparison with the person's own face and its
saving, a key phone's step and a decided approval (the accounts are no key phones and have no employee record, so the
rules refuse them: `phone_only`, `no_employee`); alerts arriving, mail, chat, calls, the office pages and weak signal.
Doubles count as proved only on request IDs the server kept, and the report names those saves. On an ERP that can be the
alerts address and the face check only: whether a check-in or an approval sent twice is saved once is not measured.

## Checks

- Every call kind has errors = 0: any answer other than 200 is an error, except the deliberate refusals of
  `save_capture` (the made-up worker has no registered face and the mark carries no photo or location:
  `face_not_registered`, `mark_by_hand_not_open`, `photo_needed` or `location_needed`, listed in the tool). On the
  first run, confirm in the table which of these codes the server answered; if it is another one, find out why
  before counting the run.
- `face_sync` answers within the time the app waits (its p95 well below the app's timeout).
- After step 7, `test_stand_in_state` on the test site answers `switch: false` and `stand_in_phones: 0`, the keys
  file is gone, and the load accounts are disabled with no API key.

## Record

The private handover of the day: the commit tested, the number of accounts, the table the tool printed, the server's
load at the time, and that steps 6 and 7 were done.

## When it goes wrong

- `remove_keys` answers `still_open` above 0: run it once more (a job may have come in between). If it stays, look at what is
  open in the test ERP: a user, worker or site of the names above that is still on, or a team, alerts address or notice
  of a load account. Close it by hand and open a work item. The accounts' keys are dead in any case.
- `told_by_the_accounts` above 0, or `notices_to_real_people_since_ours_or_others` above 0: list them. This only reads, and
  shows no text; `<accounts_made_at>` is in the same answer:
  `bench --site <test site> execute frappe.get_all --args '["Notification Log"]' --kwargs '{"filters": {"creation": [">=",
  "<accounts_made_at>"], "for_user": ["not like", "%@attendance-qa.example.net"]}, "fields": ["owner", "for_user",
  "document_type", "document_name", "creation"]}'`. The same with `Notification Record` and `Mobile Push Send` (`user` in place of
  `for_user`; `reference_doctype` and `reference_name`, or `kind`, in place of the document) and `Email Queue Recipient`
  (`recipient`; `parent`). Ours are the rows that name a load account, a worker or a site of the test: the sites stand in the
  keys file under `sites` (look before deleting it), the workers are the Employees whose number begins with
  `P144-LOAD-`. Tell the owner and the person in that row, do no larger run, and open a work item. The others are somebody else's work.
- `contacts_kept` above 0: Frappe makes a contact for every new account, and the clean-up deletes it only when it is
  certainly ours (that account's address alone, no phone number, no link). Look at the others by hand:
  the contacts whose user begins with `fake-load-supervisor`.
- Chat rooms named "Mobile Attendance QA load ..." are still there (only where chat is set up on the test site): the job that
  empties them does not run while the site's scheduler is off. They hold made-up people only; delete them by hand.
- Errors or slow answers: keep the table, find the slow call in the server's logs, and open a work item before the
  release.
- The stand-in found on anywhere but during a run on the test site, or the drift check reporting it or a stand-in
  phone on production: treat it as an incident. Remove the key at once, run `load_test.remove_keys` on that site
  (it ends every stand-in phone there), tell the owner, and record it.

## Private companion

The test site's address and server paths are in the private operations repository.
