# A missed check-in, with the site entry and exit times

**Status:** built (P288), off until the owner switches `fence_times` on · **Owner of this SOP:** HR · **Last
reviewed:** 17 December 2026

## Purpose

A person who checks themselves in was at the site but forgot to check in. They claim the day with a reason; the
approver decides with that day's site entry and exit times as evidence. Guide: [site entry and exit times](../guides/fence-times.md).

## Who

- **The person** (checks themselves in, on their key phone).
- **The approver on record** (the Employee's shift request approver, else the department's) or **HR**: decides.
- **The owner:** the switch and the agreement version.

## Before (once)

1. The owner and the lawyer approve the version 6 paragraph of the [agreement](face-attendance-agreement.md); the owner
   sets the version on the server, then `fence_times` to yes.
2. Each person allows location "Allow all the time" on **More → This phone** (the app explains first). Not allowed:
   nothing is noted; the person can still claim, with the reason alone.

## Steps

1. **The person:** More → HR → My attendance → **I was at the site but missed my check-in**. Choose the day, write why,
   tap **Send** (needs a connection). The app shows "Sent. Your approver decides." and the times of that day.
2. **The approver:** on the computer, open the Attendance Request (On Duty, in draft) for that person and day. Read the
   entry and exit times for that day (`fence_day`; only while the request is open). Compare them with the shift and
   the reason.
3. **Approve** (submit the request: Frappe HR marks the day) or **reject** (cancel it with a comment). The person who
   made the request never decides it.

## Rules

- Nothing is accepted by itself; no time alone makes a day present.
- One claim per day; a day with a check-in (not rejected) is refused.
- At most the last 7 days and within the keep days (45 by default). Older: ask HR.
- The times are deleted after the keep days by a daily job; nobody keeps copies.
