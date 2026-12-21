# Test phone reports: telling testers, reading reports

**Status:** draft, applies when built (P331): the server part is built, not deployed; the phone part (the debug
build's collector) is built separately. Test site only · **Owner of this SOP:** admin · **Last reviewed:**
21 December 2026

## Purpose

Test phones send the app's own logs and pictures of the app's own screens to the admins, in the background, so the
developer's agent can see a problem without a USB cable (P331; owner and the MD, 21 December 2026). The phone does not
ask the tester each time. So the tester is told **once, at set-up**, what their test phone sends and who reads it.
Workflow, rules and calls: [guide: test reports from test phones](../guides/test-phone-reports.md).

## Who

- **The admin** (System Manager): sets up a test phone with a tester, tells the tester, reads reports, asks a phone
  for a report.
- **The tester:** uses a test phone with the app's debug build on the test site, as themselves.
- **The owner:** agrees the notice text and the "Test reporting on" line the app shows (texts table pending, P331).

## When

- Once, when a person starts testing on a test phone (or gets a new test phone).
- Whenever a test shows a problem the developer's agent needs to see.

## Steps

### A. Setting up a tester (once)

1. Install the app's **debug build** on the test phone. A release build has no collector and sends nothing.
2. The tester signs in on the **test site** as themselves and opens the app once, so the phone is registered for
   alerts.
3. Tell the tester, before they start, what the phone sends. **Text to be agreed by the owner (texts table pending,
   P331).** Until the owner agrees it, the admin tells it in their own words and covers these points:
   - the test phone sends our app's own log lines and pictures of our app's own screens to the admins, after an
     error or a crash and when an admin asks;
   - nothing from other apps, no photos, messages or files of the phone; tokens, cookies, passwords and invitation
     links are removed from the log; screens that show a face, a key or a password are not captured;
   - only on the test site; kept at most 14 days, at most 5 reports per phone; read only by the admins and the agents
     working for them;
   - the app shows that test reporting is on (its line is also still to be agreed: texts table pending, P331).
4. Record in the private companion that the tester was told: who, which phone, the date, by which admin.

### B. Reading a report

1. Signed in as an admin on the test site, list the reports: `reports` (optionally for one tester, `user`).
2. Read one: `report` (its description and the redacted log) and `report_file` for each picture.
3. Use what you read only for fixing the app. Do not copy a picture or a log out of the test site into a public
   place (a pull request, an issue, a chat): describe the problem instead, or crop out anything personal. Test data
   is a copy of production and may show real people.

### C. Asking a phone for a report now

1. `send_now` with the tester's user. The phone sends one snapshot within a minute or so if it is on and has signal.
2. Nothing arrives: the phone may be off, without signal, or not on the debug build. Ask the tester to open the app.
   `no_phone`: the tester has not signed in on that phone; `push_off`: phone alerts are not set up on the test site;
   `too_soon`: wait a minute.

## What is recorded, and where

- The report itself: on the test site, in `private/test-phone-report/`, deleted after the keep days (default 14).
- That a tester was told: the private companion (who, phone, date, admin).

## When it goes wrong

- **A report holds something it should not** (a token, a password, a person's data the redaction missed): delete
  that report's folder on the test site at once, tell the owner, and open a work item for the phone's or the
  server's redaction. If a secret was in it, rotate that secret ([secret exposure and
  rotation](secret-exposure-and-rotation.md)).
- **A tester withdraws:** remove the debug build from their phone (or sign them out of it) and delete their reports
  (the folders whose `report.json` names them).
- **A report arrives on a site that is not the test site:** it cannot (both locks refuse it); if a folder is found
  there anyway, the daily clean-up deletes it. Tell the owner: it is an incident.
